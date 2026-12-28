"""One way to call any model.

`--model bonsai` reads BONSAI_BASE_URL, BONSAI_API_KEY and BONSAI_MODEL. The name is only
a prefix, so a new model is three lines in .env and no code. Every model must offer the
common /chat/completions format with tool calling.
"""
from __future__ import annotations

import os
import time

import requests
from dotenv import load_dotenv


class ModelError(RuntimeError):
    pass


class Model:
    def __init__(self, name: str, base_url: str, api_key: str, model: str):
        self.name, self.base_url = name, base_url.rstrip("/")
        self.model, self._key = model, api_key
        self.tokens = 0

    @classmethod
    def named(cls, name: str) -> Model:
        load_dotenv()
        prefix = name.upper().replace("-", "_").replace(".", "_")
        keys = [f"{prefix}_{part}" for part in ("BASE_URL", "API_KEY", "MODEL")]
        missing = [k for k in keys if not os.getenv(k)]
        if missing:
            raise ModelError(f"Add {', '.join(missing)} to .env to use {name}.")
        return cls(name, *(os.environ[k] for k in keys))

    def chat(self, messages: list, tools: list | None = None) -> dict:
        """Send the conversation and return the assistant message."""
        body = {"model": self.model, "messages": messages, "temperature": 0}
        if tools:
            body["tools"] = tools
        for wait in (2, 6, 15, None):
            try:
                r = requests.post(
                    f"{self.base_url}/chat/completions", json=body, timeout=180,
                    headers={"Authorization": f"Bearer {self._key}"},
                )
            except requests.RequestException as exc:
                status, detail = 0, type(exc).__name__
            else:
                if r.ok:
                    try:
                        data = r.json()
                        self.tokens += (data.get("usage") or {}).get("total_tokens", 0)
                        return data["choices"][0]["message"]
                    except (ValueError, KeyError, IndexError, TypeError) as exc:
                        raise ModelError(f"{self.name} sent a reply in an unknown format.") from exc
                status, detail = r.status_code, r.text[:200]
            if wait is None or (status and status != 429 and status < 500):
                raise ModelError(f"{self.name} failed ({status or 'no connection'}): {detail}")
            time.sleep(wait)
        raise ModelError(f"{self.name} failed.")
