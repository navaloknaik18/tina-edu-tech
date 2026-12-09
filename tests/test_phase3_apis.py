import json
import pytest

import app as tina_app
from db.migrations import init_db
from services.api_connector import RateLimitExceeded, SafeAPIConnector
from services import edu_apis


@pytest.fixture()
def client(tmp_path, monkeypatch):
    test_db = tmp_path / "test_phase3.db"
    init_db(test_db)
    tina_app.app.config["TESTING"] = True
    tina_app.app.config["DB_PATH"] = test_db
    monkeypatch.setattr(tina_app, "DB_PATH", test_db)

    with tina_app.app.test_client() as test_client:
        auth_res = test_client.get("/api/auth/me")
        test_client.environ_base["HTTP_X_CSRF_TOKEN"] = auth_res.get_json()["csrf_token"]
        yield test_client


def test_integrations_registry_endpoint(client):
    res = client.get("/api/integrations")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["count"] >= 5
    ids = {item["id"] for item in data["apis"]}
    assert {
        "wikipedia",
        "openlibrary",
        "arxiv",
        "pubchem",
        "open_meteo",
        "dictionary",
        "github_repos",
        "spaceflight_news",
    }.issubset(ids)

    chem_res = client.get("/api/integrations?category=chemistry")
    assert chem_res.status_code == 200
    assert chem_res.get_json()["apis"][0]["id"] == "pubchem"


def test_integrations_search_validation(client):
    assert client.get("/api/integrations/search").status_code == 400
    assert client.get("/api/integrations/search?q=python&source=invalid").status_code == 400


def test_connector_blocks_ssrf_and_caches(monkeypatch):
    conn = SafeAPIConnector(cache_ttl=60, max_retries=0)
    with pytest.raises(ValueError):
        conn.fetch_json("evil", "http://127.0.0.1:8080/secret")
    with pytest.raises(ValueError):
        conn.fetch_json("evil", "https://169.254.169.254/latest/meta-data/")

    calls = {"n": 0}

    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"ok": True}

    def fake_get(url, params=None, timeout=None):
        calls["n"] += 1
        return FakeResp()

    monkeypatch.setattr(conn._session, "get", fake_get)
    r1 = conn.fetch_json("wikipedia", "https://en.wikipedia.org/api/rest_v1/page/summary/Python")
    r2 = conn.fetch_json("wikipedia", "https://en.wikipedia.org/api/rest_v1/page/summary/Python")
    assert r1 == {"ok": True} and r2 == {"ok": True}
    assert calls["n"] == 1  # Served from TTL cache

    with pytest.raises(RateLimitExceeded):
        conn.fetch_json("wikipedia", "https://en.wikipedia.org/api/rest_v1/page/summary/Flask", max_per_minute=1, use_cache=False)
        conn.fetch_json("wikipedia", "https://en.wikipedia.org/api/rest_v1/page/summary/SQLite", max_per_minute=1, use_cache=False)


def test_edu_apis_parsers_and_graceful_fallback(monkeypatch):
    def fake_fetch_json(api_id, url, params=None, **kwargs):
        if api_id == "wikipedia" and "w/api.php" in url:
            return {"query": {"search": [{"title": "Photosynthesis"}]}}
        if api_id == "wikipedia":
            return {
                "title": "Photosynthesis",
                "extract": "Process used by plants to convert light energy.",
                "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Photosynthesis"}},
            }
        if api_id == "pubchem":
            return {
                "PropertyTable": {
                    "Properties": [{
                        "CID": 962,
                        "MolecularFormula": "H2O",
                        "MolecularWeight": "18.015",
                        "IUPACName": "oxidane",
                    }]
                }
            }
        raise RuntimeError("Simulated outage")

    monkeypatch.setattr(edu_apis.connector, "fetch_json", fake_fetch_json)
    monkeypatch.setattr(
        edu_apis.connector,
        "fetch_text",
        lambda *a, **kw: (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            '<entry><id>https://arxiv.org/abs/1706.03762</id>'
            '<title>Attention Is All You Need</title>'
            '<summary>Transformer architecture paper.</summary></entry></feed>'
        ),
    )

    wiki = edu_apis.retrieve_educational_context("What is photosynthesis?")
    assert len(wiki) == 1 and wiki[0]["provider"] == "Wikipedia"

    chem = edu_apis.retrieve_educational_context("What is the formula of water?")
    assert len(chem) == 1 and "H2O" in chem[0]["summary"]

    papers = edu_apis.retrieve_educational_context("Find a research paper on transformer")
    assert len(papers) == 1 and papers[0]["provider"] == "arXiv"

    # Graceful fallback when Open-Meteo raises an error
    fallback = edu_apis.retrieve_educational_context("weather in Hyderabad")
    assert fallback == []


def test_personalized_system_prompt_uses_user_settings(client):
    upd = client.put(
        "/api/auth/settings",
        data=json.dumps({
            "name": "Navya",
            "theme": "dark",
            "education_level": "B.Tech / Undergraduate",
            "branch": "Agriculture Engineering",
            "preferred_language": "Telugu",
            "learning_goals": "Smart irrigation IoT",
        }),
        content_type="application/json",
    )
    assert upd.status_code == 200

    with tina_app.app.app_context():
        prompt = tina_app.get_personalized_system_prompt(1)
        assert "Agriculture Engineering" in prompt
        assert "Telugu" in prompt
        assert "Smart irrigation IoT" in prompt


def test_integrations_health_endpoint(client, monkeypatch):
    monkeypatch.setattr(edu_apis, "search_wikipedia", lambda *a, **k: [{"title": "Python"}])
    monkeypatch.setattr(edu_apis, "search_openlibrary", lambda *a, **k: [{"title": "Book"}])
    monkeypatch.setattr(edu_apis, "search_arxiv", lambda *a, **k: [{"title": "Paper"}])
    monkeypatch.setattr(edu_apis, "lookup_pubchem", lambda *a, **k: [{"title": "Water"}])
    monkeypatch.setattr(edu_apis, "lookup_weather", lambda *a, **k: [{"title": "Weather"}])
    monkeypatch.setattr(edu_apis, "lookup_dictionary", lambda *a, **k: [{"title": "Word"}])
    monkeypatch.setattr(edu_apis, "search_github_repos", lambda *a, **k: [{"title": "Repo"}])
    monkeypatch.setattr(edu_apis, "search_space_news", lambda *a, **k: [{"title": "News"}])

    res = client.get("/api/integrations/health")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert "groq_ai" in data["services"]
    assert "google_oauth" in data["services"]
    assert data["public_apis"]["wikipedia"] in ("working", "temporarily_unavailable")
