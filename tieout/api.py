"""The web API. It keeps nothing: files come in, results go out, and both are forgotten.

The check itself also runs in the browser, so the hosted app only needs this for the
parts that use a model. Those cost money, so they need a token.

/ping and /invocations are the two routes Amazon Bedrock AgentCore Runtime calls. The
same container also runs on App Runner, ECS or a laptop.
"""
from __future__ import annotations

import hmac
import logging
import os
import time
from collections import deque
from typing import Any, Callable, Deque, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import __version__, agent
from .ingest import NAMES, DataRoomError, load
from .memo import founder_email
from .report import analyse

log = logging.getLogger("tieout")
MAX_BODY = 25_000_000
CALLS_PER_MINUTE = int(os.getenv("TIEOUT_CALLS_PER_MINUTE", "12"))

app = FastAPI(title="Tieout", version=__version__, docs_url="/docs", redoc_url=None)
origins = [o.strip() for o in os.getenv("TIEOUT_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"],
                   allow_headers=["authorization", "content-type"])


@app.middleware("http")
async def limit_size(request: Request, call_next: Callable):
    size = request.headers.get("content-length")
    if request.method == "POST" and (size is None or not size.isdigit() or int(size) > MAX_BODY):
        return JSONResponse({"detail": "Send at most 25 MB, with a Content-Length."}, status_code=413)
    return await call_next(request)


class Room(BaseModel):
    files: Dict[str, str] = Field(description=f"File name to text. Names: {', '.join(NAMES)}")


class Question(Room):
    question: str = Field(min_length=3, max_length=2000)


class Deck(BaseModel):
    pages: List[str] = Field(min_length=1, max_length=80)


def report_for(files: Dict[str, str]) -> Dict[str, Any]:
    unknown = [n for n in files if n.lower() not in NAMES]
    if unknown:
        raise HTTPException(422, f"Unknown file {unknown[0]!r}. Expected {', '.join(NAMES)}.")
    try:
        return analyse(load(files))
    except (DataRoomError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from None


_recent: Deque[float] = deque()


def spend(authorization: Optional[str] = Header(None)) -> None:
    """Gate for routes that call a model."""
    token = os.getenv("TIEOUT_TOKEN")
    if not token:
        raise HTTPException(503, "Model features are off. Set TIEOUT_TOKEN on the server to turn them on.")
    given = (authorization or "").removeprefix("Bearer ") if hasattr(str, "removeprefix") else (authorization or "")[7:]
    if not hmac.compare_digest(given.encode(), token.encode()):
        raise HTTPException(401, "That access code isn't right.")
    throttle()


def throttle() -> None:
    now = time.monotonic()
    while _recent and now - _recent[0] > 60:
        _recent.popleft()
    if len(_recent) >= CALLS_PER_MINUTE:
        raise HTTPException(429, "Too many requests in the last minute. Try again shortly.")
    _recent.append(now)


def use_model(work: Callable[[agent.Model], Any]) -> Any:
    try:
        model = agent.connect()
        result = work(model)
    except agent.ModelError as exc:
        raise HTTPException(503, str(exc)) from None
    except HTTPException:
        raise
    except Exception as exc:
        log.exception("model call failed")           # no request content is logged
        raise HTTPException(502, f"The model call failed ({type(exc).__name__}).") from None
    return {**result, "usage": vars(model.usage)}


@app.get("/ping")
def ping():
    return {"status": "Healthy", "time_of_last_update": int(time.time())}


@app.get("/api/status")
def status():
    return {"version": __version__, "model_features": bool(os.getenv("TIEOUT_TOKEN"))}


@app.post("/api/check")
def check(room: Room):
    r = report_for(room.files)
    return {**r, "founder_questions": founder_email(r)}


@app.post("/api/memo", dependencies=[Depends(spend)])
def memo(room: Room):
    r = report_for(room.files)
    return use_model(lambda m: agent.write_memo(r, m))


@app.post("/api/ask", dependencies=[Depends(spend)])
def ask(q: Question):
    r = report_for(q.files)
    return use_model(lambda m: agent.answer(r, q.question, m))


def _claims(pages: List[str]):
    def work(m: agent.Model):
        got = agent.extract_claims(pages, m)
        return {"claims": got.claims, "left_out": got.rejected}
    return use_model(work)


@app.post("/api/claims", dependencies=[Depends(spend)])
def claims(deck: Deck):
    return _claims(deck.pages)


@app.post("/invocations")
def invocations(body: Dict[str, Any], authorization: Optional[str] = Header(None)):
    """One door for AgentCore: {"action": "check" | "memo" | "ask" | "claims", ...}.
    AgentCore authenticates callers before they reach the container, so set
    TIEOUT_BEHIND_AGENTCORE=1 there. Anywhere else this needs the token."""
    if os.getenv("TIEOUT_BEHIND_AGENTCORE") == "1":
        throttle()
    else:
        spend(authorization)
    action = body.get("action")
    try:
        if action == "check":
            return check(Room(**body))
        if action == "memo":
            return memo(Room(**body))
        if action == "ask":
            return ask(Question(**body))
        if action == "claims":
            return claims(Deck(**body))
    except ValueError as exc:
        raise HTTPException(422, str(exc)[:500]) from None
    raise HTTPException(422, "action must be check, memo, ask or claims")
