import io
import json

from virgo.capabilities.tools.knowledge_lookup import search_web_in_chat, wikipedia_lookup
from virgo.capabilities.research.web import WebResearchService


def test_in_chat_web_results_keep_sources():
    class Service:
        def search(self, query, *, limit):
            assert query == "makhana nutrition" and limit == 5
            return [type("Result", (), {"title": "Makhana", "url": "https://example.org/makhana",
                                         "excerpt": "A food article."})()]

    result = search_web_in_chat(" makhana nutrition ", service=Service())
    assert result["ok"] and result["results"][0]["url"] == "https://example.org/makhana"


def test_wikipedia_results_are_bounded_and_plain_text():
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.close()

    def opener(request, timeout):
        assert timeout == 15 and "hi.wikipedia.org" in request.full_url
        return Response(json.dumps({"pages": [{"title": "मखाना", "key": "मखाना",
                                              "excerpt": "<span>खाद्य</span> पदार्थ"}]}).encode())

    result = wikipedia_lookup("मखाना", language="hi", opener=opener)
    assert result["ok"] and result["results"][0]["excerpt"] == "खाद्य पदार्थ"
    assert result["results"][0]["url"].startswith("https://hi.wikipedia.org/wiki/")
    assert not wikipedia_lookup("x", language="invalid", opener=opener)["ok"]


def test_public_search_falls_back_when_ddg_has_no_results(monkeypatch):
    service = WebResearchService()

    def fetch(url, _signal):
        if "bing.com" in url:
            return "<rss><channel><item><title>Example</title><link>https://example.org/a</link><description>Useful summary</description></item></channel></rss>"
        return "<html><body>No search results</body></html>"

    monkeypatch.setattr(service, "_fetch", fetch)
    monkeypatch.setattr(service, "fetch_text", lambda *_: "")
    results = service.search("example")
    assert len(results) == 1 and results[0].excerpt == "Useful summary"


def test_wikipedia_cache_returns_prior_results_offline(tmp_path):
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.close()

    payload = json.dumps({"pages": [{"title": "Makhana", "key": "Makhana",
                                    "excerpt": "Edible seeds"}]}).encode()
    cache = tmp_path / "wikipedia.sqlite3"
    first = wikipedia_lookup("Makhana", cache_path=cache,
                             opener=lambda *_args, **_kwargs: Response(payload))
    assert first["ok"] and not first["cached"] and cache.is_file()

    def offline(*_args, **_kwargs):
        raise OSError("offline")

    second = wikipedia_lookup("Makhana", cache_path=cache, opener=offline)
    assert second["ok"] and second["cached"]
    assert second["results"] == first["results"]
