"""MCP server over stdio, so Claude or any other agent can use Eye Contact.

Agents can draft and read. There is deliberately no tool to approve, answer or decide:
those only exist on the command line, where a person is.
"""
from __future__ import annotations

import json
import sys

from eye_contact import agent, study
from eye_contact.store import DealError, Deals


def _tool(name, description, **properties):
    return {"name": name, "description": description, "inputSchema": {
        "type": "object", "properties": properties, "required": list(properties)}}


TOOLS = [
    _tool("draft_brief", "Research a company and save a draft brief for a person to review.",
          company={"type": "string"}),
    _tool("read_brief", "Read one brief and its review status.", id={"type": "integer"}),
    _tool("deal_log", "List every deal, the decision and whether the call changed the view."),
    _tool("why_vcs_invest", "Reasons a firm gave for investing, and which were public.",
          firm={"type": "string"}),
]


def call(name: str, args: dict, deals: Deals, model, search):
    if name == "draft_brief":
        brief = agent.run(str(args["company"]), model(), search())
        return {"id": deals.draft(brief), "status": "draft", **brief.to_dict()}
    if name == "read_brief":
        return deals.brief(int(args["id"]))
    if name == "deal_log":
        return deals.log()
    if name == "why_vcs_invest":
        rows = [r for r in study.table("reasons") if r["firm"].lower() == args["firm"].lower()]
        if not rows:
            raise DealError("No notes from that firm.")
        return {"split": study.split(rows), "reasons": rows}
    raise DealError(f"There is no tool called {name}.")


def respond(message: dict, deals: Deals, model, search) -> dict | None:
    method, params = message.get("method"), message.get("params") or {}
    if "id" not in message:
        return None
    if method == "initialize":
        result = {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "eye-contact", "version": "0.1.0"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        try:
            out, failed = call(params.get("name"), params.get("arguments") or {},
                               deals, model, search), False
        except Exception as exc:  # the caller gets the reason, the server stays up
            out, failed = f"{type(exc).__name__}: {exc}", True
        text = out if isinstance(out, str) else json.dumps(out)
        result = {"content": [{"type": "text", "text": text}], "isError": failed}
    else:
        return {"jsonrpc": "2.0", "id": message["id"],
                "error": {"code": -32601, "message": f"Unknown method {method}"}}
    return {"jsonrpc": "2.0", "id": message["id"], "result": result}


def serve(deals: Deals, model, search, lines=sys.stdin, out=sys.stdout) -> None:
    for line in lines:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
            reply = respond(message, deals, model, search) if isinstance(message, dict) else None
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None,
                     "error": {"code": -32700, "message": "Not valid JSON"}}
        if reply:
            print(json.dumps(reply), file=out, flush=True)
