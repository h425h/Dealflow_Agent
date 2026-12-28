"""Web search for the agent, with a mode that hides the investor's own note.

The blind test is worthless if the agent can read the answer, so HiddenNote blocks every
site the notes come from, stops at the day before the note was published, and drops any
page that repeats a note.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import urlparse

from connectors.tavily_connector import TavilyConnector

NOTE_SITES = [
    "blackbird.vc", "airtree.vc", "squarepeg.vc", "evp.com.au",
    "afterwork.vc", "tidalvc.com", "investible.com",
]
REPEATS_A_NOTE = re.compile(r"investment notes?\b|why we invested|our investment in", re.I)


def host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


class HiddenNote:
    def __init__(self, published: str, connector=None):
        self.cutoff = (date.fromisoformat(published) - timedelta(days=1)).isoformat()
        self.connector = connector or TavilyConnector(
            exclude_domains=NOTE_SITES, end_date=self.cutoff
        )
        self.blocked = 0

    def search(self, query: str, max_results: int = 5):
        result = self.connector.search(query, max_results)
        kept = [i for i in result.items if not self._leaks(i)]
        self.blocked += len(result.items) - len(kept)
        result.items = kept
        return result

    def _leaks(self, item: dict) -> bool:
        h = host(item.get("url", ""))
        if any(h == s or h.endswith("." + s) for s in NOTE_SITES):
            return True
        if (item.get("published_date") or "")[:10] > self.cutoff:
            return True
        return bool(REPEATS_A_NOTE.search(f"{item.get('title', '')} {item.get('content', '')}"))
