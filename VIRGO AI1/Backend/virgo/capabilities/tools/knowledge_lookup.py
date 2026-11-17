"""Bounded public knowledge lookup that returns cited results in Virgo chat."""

import json
import re
import sqlite3
from html import unescape
from pathlib import Path
from time import time
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from virgo.capabilities.research.web import WebResearchService

MAX_CACHE_ROWS = 500
CACHE_MAX_AGE_SECONDS = 30 * 24 * 60 * 60


def _cached(cache_path: Path, language: str, query: str) -> dict | None:
    if not cache_path.is_file():
        return None
    with sqlite3.connect(cache_path) as db:
        row = db.execute(
            "SELECT result_json, updated_at FROM wikipedia_queries WHERE language=? AND query=?",
            (language, query.casefold()),
        ).fetchone()
    if not row:
        return None
    result = json.loads(row[0])
    result["cached"] = True
    result["cache_age_days"] = round((time() - row[1]) / 86400, 1)
    return result


def _remember(cache_path: Path, language: str, query: str, result: dict) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(cache_path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS wikipedia_queries (language TEXT NOT NULL, query TEXT NOT NULL, result_json TEXT NOT NULL, updated_at REAL NOT NULL, PRIMARY KEY(language, query))")
        db.execute("INSERT OR REPLACE INTO wikipedia_queries VALUES (?, ?, ?, ?)",
                   (language, query.casefold(), json.dumps(result, ensure_ascii=False), time()))
        db.execute("DELETE FROM wikipedia_queries WHERE rowid IN (SELECT rowid FROM wikipedia_queries ORDER BY updated_at DESC LIMIT -1 OFFSET ?)",
                   (MAX_CACHE_ROWS,))


def search_web_in_chat(query: str, *, service=None) -> dict:
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 300:
        return {"ok": False, "message": "Enter a search query up to 300 characters."}
    try:
        results = (service or WebResearchService()).search(query.strip(), limit=5)
        return {"ok": bool(results), "query": query.strip(), "results": [
            {"title": item.title, "url": item.url, "excerpt": item.excerpt}
            for item in results
        ], "message": ("Search results retrieved; cite URLs when answering."
                       if results else "No public search results were found.")}
    except Exception as error:
        return {"ok": False, "message": "Web search unavailable: " + type(error).__name__}


def wikipedia_lookup(query: str, *, language="en", opener=urlopen, cache_path: Path | None = None) -> dict:
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 300:
        return {"ok": False, "message": "Enter a Wikipedia query up to 300 characters."}
    if language not in {"en", "hi"}:
        return {"ok": False, "message": "Choose English or Hindi Wikipedia."}
    query = query.strip()
    cached = None
    if cache_path is not None:
        try:
            cached = _cached(Path(cache_path), language, query)
        except (OSError, sqlite3.DatabaseError, ValueError):
            cached = None
    if cached and cached["cache_age_days"] * 86400 <= CACHE_MAX_AGE_SECONDS:
        cached["message"] = "Cached Wikipedia results retrieved; cite article URLs when answering."
        return cached
    endpoint = f"https://{language}.wikipedia.org/w/rest.php/v1/search/page?" + urlencode(
        {"q": query.strip(), "limit": 5}
    )
    request = Request(endpoint, headers={
        "User-Agent": "VirgoAI/1.0 (local knowledge lookup)",
        "Accept": "application/json",
    })
    try:
        with opener(request, timeout=15) as response:
            payload = json.loads(response.read(256_000))
        results = []
        for page in payload.get("pages", [])[:5]:
            title = str(page.get("title", ""))[:200]
            key = str(page.get("key") or title)
            excerpt = unescape(re.sub(r"<[^>]+>", "", str(page.get("excerpt", ""))))[:600]
            if title and key:
                results.append({"title": title,
                                "url": f"https://{language}.wikipedia.org/wiki/{quote(key.replace(' ', '_'))}",
                                "excerpt": excerpt})
        result = {"ok": bool(results), "query": query, "language": language,
                  "results": results, "cached": False,
                  "message": "Wikipedia results retrieved; cite article URLs when answering."}
        if results and cache_path is not None:
            try:
                _remember(Path(cache_path), language, query, result)
            except (OSError, sqlite3.DatabaseError):
                pass
        return result
    except (OSError, ValueError, TypeError) as error:
        if cached:
            cached["message"] = "Wikipedia is offline; returning previously retrieved results with original links."
            return cached
        return {"ok": False, "message": "Wikipedia lookup unavailable: " + type(error).__name__}
