import json
import requests
import pytest

import app as tina_app
from config.api_config import APIConfig
from services.api_manager import APIManager
from services.http_client import clear_api_cache


class DummyResponse:
    def __init__(self, status_code=200, json_data=None, text_data="", headers=None):
        self.status_code = status_code
        self._json_data = json_data
        self.text = text_data or (json.dumps(json_data) if json_data is not None else "")
        self.headers = headers or {}

    def json(self):
        if isinstance(self._json_data, Exception):
            raise self._json_data
        return self._json_data


@pytest.fixture(autouse=True)
def reset_cache():
    clear_api_cache()
    yield
    clear_api_cache()


def test_integrations_status_exposes_no_secrets(client, monkeypatch):
    monkeypatch.setattr(APIConfig, "ADZUNA_APP_ID", "secret-app-id")
    monkeypatch.setattr(APIConfig, "ADZUNA_APP_KEY", "secret-app-key")
    monkeypatch.setattr(APIConfig, "GNEWS_API_KEY", "secret-gnews-key")
    res = client.get("/api/integrations/status")
    assert res.status_code == 200
    raw = res.get_data(as_text=True)
    assert "secret-app-id" not in raw
    assert "secret-app-key" not in raw
    assert "secret-gnews-key" not in raw
    data = res.get_json()
    assert data["services"]["academic"]["configured"] is True
    assert data["services"]["careers"]["optional_keys"]["adzuna_india"] is True
    assert data["services"]["media"]["retrieval_only"] is True


def test_validation_errors_across_integration_endpoints(client):
    assert client.get("/api/integrations/academic").status_code == 400
    assert client.get("/api/integrations/math").status_code == 400
    assert client.get("/api/integrations/books").status_code == 400
    assert client.get("/api/integrations/weather").status_code == 400
    assert client.get("/api/integrations/media").status_code == 400
    assert client.get("/api/integrations/programming?contests=0").status_code == 400
    assert client.get("/api/integrations/weather?lat=999&lon=78").status_code == 400


def test_academic_and_math_endpoints_handle_success_and_empty(client, monkeypatch):
    def fake_get(url, params=None, headers=None, timeout=None):
        if "wikipedia.org/w/api.php" in url:
            return DummyResponse(200, {"query": {"search": [{"title": "Newton's laws of motion", "snippet": "Three physical laws"}]}})
        if "wikipedia.org/api/rest_v1" in url:
            return DummyResponse(200, {"extract": "Newton's laws describe motion.", "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Newton%27s_laws_of_motion"}}})
        if "newton.vercel.app" in url:
            return DummyResponse(200, {"operation": "derive", "expression": "x^2", "result": "2 x"})
        if "api.mathjs.org" in url:
            return DummyResponse(200, text_data="4")
        if "dictionaryapi.dev" in url:
            return DummyResponse(404, {})
        if "pubchem" in url:
            return DummyResponse(404, {})
        if "gbif.org" in url or "inaturalist.org" in url:
            return DummyResponse(200, {"results": []})
        return DummyResponse(200, {})

    monkeypatch.setattr("services.http_client.requests.get", fake_get)

    acad = client.get("/api/integrations/academic?q=Newton&subject=physics")
    assert acad.status_code == 200
    acad_json = acad.get_json()
    assert acad_json["success"] is True
    assert acad_json["items"][0]["source"] == "Wikipedia"

    math_res = client.get("/api/integrations/math?expr=x%5E2&op=derive")
    assert math_res.status_code == 200
    assert math_res.get_json()["symbolic_result"] == "2 x"


def test_careers_jobs_handles_missing_optional_keys_and_prioritizes_india(client, monkeypatch):
    monkeypatch.setattr(APIConfig, "ADZUNA_APP_ID", "")
    monkeypatch.setattr(APIConfig, "ADZUNA_APP_KEY", "")

    def fake_get(url, params=None, headers=None, timeout=None):
        if "aidevboard.com" in url:
            return DummyResponse(200, {"jobs": [{"id": "1", "title": "ML Intern", "company": "IndicAI", "location": "Bengaluru, India", "workplace": "remote", "tags": ["python", "ml"], "url": "https://aidevboard.com/jobs/1"}]})
        if "arbeitnow.com" in url:
            return DummyResponse(200, {"data": [{"slug": "2", "title": "Backend Dev", "company_name": "EuroTech", "location": "Berlin", "remote": False, "tags": ["python"], "url": "https://arbeitnow.com/jobs/2"}]})
        if "remoteok.com" in url:
            return DummyResponse(200, [{"id": "0"}, {"id": "3", "position": "Python Intern", "company": "RemoteCo", "location": "Worldwide", "tags": ["python"], "url": "https://remoteok.com/remote-jobs/3"}])
        return DummyResponse(404, {})

    monkeypatch.setattr("services.http_client.requests.get", fake_get)
    res = client.get("/api/integrations/careers/jobs?q=python&location=India")
    assert res.status_code == 200
    data = res.get_json()
    assert data["india_keyed_feed_configured"] is False
    assert len(data["jobs"]) >= 2
    assert data["jobs"][0]["title"] == "ML Intern"


def test_books_news_programming_weather_and_media_services(client, monkeypatch):
    arxiv_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>http://arxiv.org/abs/2501.00001v1</id>
        <published>2025-01-01T00:00:00Z</published>
        <title>Neural Learning Survey</title>
        <summary>Survey of neural methods.</summary>
        <author><name>A. Researcher</name></author>
      </entry>
    </feed>"""

    def fake_get(url, params=None, headers=None, timeout=None):
        if "openlibrary.org" in url:
            return DummyResponse(200, {"docs": [{"title": "Pattern Recognition", "key": "/works/OL1W", "author_name": ["Bishop"], "first_publish_year": 2006}]})
        if "arxiv.org" in url:
            return DummyResponse(200, text_data=arxiv_xml)
        if "openalex.org" in url:
            return DummyResponse(200, {"results": [{"title": "OpenAlex ML", "id": "https://openalex.org/W1", "cited_by_count": 12, "publication_year": 2024}]})
        if "crossref.org" in url:
            return DummyResponse(200, {"message": {"items": [{"title": ["Crossref ML"], "URL": "https://doi.org/10.1000/1", "DOI": "10.1000/1", "type": "journal-article"}]}})
        if "hn.algolia.com" in url:
            return DummyResponse(200, {"hits": [{"title": "New AI Model", "url": "https://example.org/ai", "created_at": "2026-12-01T10:00:00Z", "points": 120, "num_comments": 40}]})
        if "dev.to" in url:
            return DummyResponse(200, [{"title": "Learn Python", "url": "https://dev.to/learn-python", "published_at": "2026-12-01T09:00:00Z", "description": "Guide"}])
        if "spaceflightnewsapi.net" in url:
            return DummyResponse(200, {"results": [{"title": "Orbital Telescope", "url": "https://spaceflightnews.example/1", "published_at": "2026-12-02T00:00:00Z", "summary": "Launch update", "news_site": "SN"}]})
        if "developer.mozilla.org" in url:
            return DummyResponse(200, {"documents": [{"title": "Loops and iteration", "mdn_url": "/en-US/docs/Web/JavaScript/Guide/Loops_and_iteration", "summary": "JS loops"}]})
        if "api.stackexchange.com" in url:
            return DummyResponse(200, {"items": [{"title": "How do Python for loops work?", "link": "https://stackoverflow.com/q/1", "score": 50, "tags": ["python"]}]})
        if "api.github.com" in url:
            return DummyResponse(200, {"items": [{"full_name": "edu/python-loops", "html_url": "https://github.com/edu/python-loops", "stargazers_count": 99, "language": "Python", "description": "Examples"}]})
        if "codeforces.com" in url:
            return DummyResponse(200, {"status": "OK", "result": [{"id": 2100, "name": "Codeforces Round 2100", "phase": "BEFORE", "startTimeSeconds": 1800000000, "durationSeconds": 7200}]})
        if "geocoding-api.open-meteo.com" in url:
            return DummyResponse(200, {"results": [{"name": "Hyderabad", "admin1": "Telangana", "country": "India", "latitude": 17.385, "longitude": 78.4867, "timezone": "Asia/Kolkata"}]})
        if "api.open-meteo.com" in url:
            return DummyResponse(200, {"current": {"temperature_2m": 28.5, "apparent_temperature": 29.0, "relative_humidity_2m": 55, "precipitation": 0, "weather_code": 1, "wind_speed_10m": 10.2, "time": "2026-12-08T12:00"}, "hourly": {"soil_temperature_0cm": [26.0], "soil_moisture_0_to_1cm": [0.22]}})
        if "air-quality-api.open-meteo.com" in url:
            return DummyResponse(200, {"current": {"european_aqi": 42, "pm2_5": 18.1, "pm10": 31.0}})
        if "power.larc.nasa.gov" in url:
            return DummyResponse(200, {"properties": {"parameter": {"ALLSKY_SFC_SW_DWN": {"20261204": 5.2, "20261205": 5.4}}}})
        if "images-api.nasa.gov" in url:
            return DummyResponse(200, {"collection": {"items": [{"data": [{"nasa_id": "PIA01", "media_type": "image", "title": "Solar System", "description": "Planets"}], "links": [{"rel": "preview", "href": "https://images-assets.nasa.gov/image/PIA01/PIA01~thumb.jpg"}]}]}})
        if "commons.wikimedia.org" in url:
            return DummyResponse(200, {"query": {"pages": {"1": {"title": "File:Solar.png", "imageinfo": [{"thumburl": "https://upload.wikimedia.org/solar.png", "descriptionurl": "https://commons.wikimedia.org/wiki/File:Solar.png", "extmetadata": {"LicenseShortName": {"value": "CC BY-SA 4.0"}}}]}}}})
        return DummyResponse(200, {})

    monkeypatch.setattr("services.http_client.requests.get", fake_get)

    books = client.get("/api/integrations/books?q=machine+learning").get_json()
    assert books["success"] is True
    assert {"book", "paper", "reference"}.issubset({item["kind"] for item in books["items"]})

    news = client.get("/api/integrations/news?q=AI").get_json()
    assert news["success"] is True
    assert len(news["articles"]) == 3

    prog = client.get("/api/integrations/programming?q=loops&language=Python").get_json()
    assert prog["success"] is True
    assert len(prog["resources"]) >= 2
    assert len(prog["contests"]) == 1

    weather = client.get("/api/integrations/weather?location=Hyderabad").get_json()
    assert weather["success"] is True
    assert weather["location"]["name"] == "Hyderabad, Telangana, India"
    assert weather["agriculture"]["surface_soil_temp_c"] == 26.0
    assert weather["agriculture"]["nasa_solar_irradiance_kwh_m2_day"] == 5.3

    media = client.get("/api/integrations/media?q=solar+system").get_json()
    assert media["success"] is True
    assert media["retrieval_only"] is True
    assert len(media["items"]) == 2


def test_timeout_rate_limit_and_invalid_json_handling(client, monkeypatch):
    def raise_timeout(*args, **kwargs):
        raise requests.Timeout("timed out")

    monkeypatch.setattr("services.http_client.requests.get", raise_timeout)
    res_timeout = client.get("/api/integrations/books?q=physics")
    assert res_timeout.status_code == 504

    clear_api_cache()
    monkeypatch.setattr(
        "services.http_client.requests.get",
        lambda *args, **kwargs: DummyResponse(429, headers={"Retry-After": "30"}),
    )
    res_429 = client.get("/api/integrations/news?q=ai")
    assert res_429.status_code == 429

    clear_api_cache()
    monkeypatch.setattr(
        "services.http_client.requests.get",
        lambda *args, **kwargs: DummyResponse(200, json_data=ValueError("bad json"), text_data="not-json"),
    )
    res_bad = client.get("/api/integrations/academic?q=gravity")
    assert res_bad.status_code == 502


def test_intelligent_api_manager_routing_and_chat_integration(client, monkeypatch):
    manager = APIManager()
    assert manager.classify_intent("Explain Newton's laws.")[0] == "academic"
    assert manager.classify_intent("Find AI/ML internships.")[0] == "career"
    assert manager.classify_intent("Show recent AI developments.")[0] == "news"
    assert manager.classify_intent("Explain Python loops.")[0] == "programming"
    assert manager.classify_intent("Find books about machine learning.")[0] == "books"
    assert manager.classify_intent("What is the weather today?") == ("weather", {"location": ""})
    assert manager.classify_intent("What is the weather in Hyderabad?") == ("weather", {"location": "Hyderabad"})
    assert manager.classify_intent("Hello")[0] == "general"

    # Weather without location must not call external weather APIs or guess user location
    called = []
    monkeypatch.setattr("services.http_client.requests.get", lambda *args, **kwargs: called.append(1) or DummyResponse(200, {}))
    weather_ctx = manager.fetch_context_for_chat("What is the weather today?")
    assert weather_ctx["intent"] == "weather"
    assert "Ask the student which city" in weather_ctx["context"]
    assert called == []

    # Verify /api/chat integrates APIManager context + preserves Groq history + DB compatibility
    def fake_wiki(url, params=None, headers=None, timeout=None):
        if "wikipedia.org/w/api.php" in url:
            return DummyResponse(200, {"query": {"search": [{"title": "Newton's laws of motion", "snippet": "Inertia, F=ma, action-reaction"}]}})
        if "wikipedia.org/api/rest_v1" in url:
            return DummyResponse(200, {"extract": "Newton's three laws of motion.", "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Newton%27s_laws_of_motion"}}})
        return DummyResponse(404, {})

    monkeypatch.setattr("services.http_client.requests.get", fake_wiki)
    monkeypatch.setattr(tina_app, "client", object())
    captured = {}

    def fake_verified(messages, model=None, verification_context=""):
        captured["messages"] = messages
        return "Newton's laws describe force and motion.", True

    monkeypatch.setattr(tina_app, "generate_verified_answer", fake_verified)
    chat_res = client.post(
        "/api/chat",
        json={"message": "Explain Newton's laws", "history": [{"role": "user", "content": "Hi"}]},
    )
    assert chat_res.status_code == 200
    payload = chat_res.get_json()
    assert payload["success"] is True
    assert payload["routed_service"] == "academic"
    assert len(payload["sources"]) >= 1
    assert "VERIFIED EXTERNAL REFERENCE DATA" in captured["messages"][0]["content"]
    assert payload["verification_succeeded"] is True

    # Ensure frontend routes still render cleanly with updated templates
    for path in ("/jobs", "/learning", "/programming-lab", "/labs/physics", "/labs/chemistry", "/resources", "/assistant"):
        assert client.get(path).status_code == 200
    assistant_html = client.get("/assistant").get_data(as_text=True)
    assert "chatImageGenToggle" in assistant_html


def _make_jpeg_bytes():
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), color="blue").save(buf, format="JPEG")
    return buf.getvalue()


def test_chatbox_image_intent_detection():
    manager = APIManager()
    for prompt in (
        "Generate a 3D model-style illustration of the human heart.",
        "Create an image explaining photosynthesis.",
        "Generate a diagram of the solar system.",
        "Create an illustration of a hydraulic machine.",
        "Generate a realistic image of a DNA structure.",
    ):
        assert manager.classify_intent(prompt)[0] == "image_generate"
    assert manager.classify_intent("Explain photosynthesis in simple steps.")[0] == "biology"


def test_chatbox_image_generation_refinement_history_and_auth(client, monkeypatch):
    jpeg_bytes = _make_jpeg_bytes()

    class RawImageResponse:
        def __init__(self, status_code=200, content=jpeg_bytes):
            self.status_code = status_code
            self.content = content
            self.headers = {"content-type": "image/jpeg"}

    captured_urls = []

    def fake_image_get(url, params=None, headers=None, timeout=None):
        captured_urls.append(url)
        return RawImageResponse(200, jpeg_bytes)

    monkeypatch.setattr("services.image_service.requests.get", fake_image_get)
    # Also mock Groq client absent to prove free image generation works independently
    monkeypatch.setattr(tina_app, "client", None)

    # 1. Normal text question still requires Groq when Groq is unconfigured
    normal_err = client.post("/api/chat", json={"message": "What is a variable?"})
    assert normal_err.status_code == 503

    # 2. Natural image-generation request works inside /api/chat
    gen_res = client.post(
        "/api/chat",
        json={"message": "Create an image explaining photosynthesis."},
    )
    assert gen_res.status_code == 200
    gen_data = gen_res.get_json()
    assert gen_data["success"] is True
    assert gen_data["routed_service"] == "image_generate"
    assert gen_data["image_url"].startswith("/api/chat/images/")
    assert gen_data["image_prompt"] == "Create an image explaining photosynthesis."

    # 3. Follow-up image refinement updates prompt and generates new image
    ref_res = client.post(
        "/api/chat",
        json={
            "message": "Make the chloroplast labels clearer in 3D style",
            "mode": "image",
            "previous_image_prompt": gen_data["image_prompt"],
        },
    )
    assert ref_res.status_code == 200
    ref_data = ref_res.get_json()
    assert "Create an image explaining photosynthesis." in ref_data["image_prompt"]
    assert "Make the chloroplast labels clearer in 3D style" in ref_data["image_prompt"]
    assert ref_data["image_url"] != gen_data["image_url"]

    # 4. Save conversation and verify generated image persists when reopened
    save_res = client.post(
        "/api/chats",
        json={
            "title": "Photosynthesis Diagram",
            "messages": [
                {"role": "user", "content": "Create an image explaining photosynthesis."},
                {
                    "role": "assistant",
                    "content": gen_data["reply"],
                    "image_url": gen_data["image_url"],
                    "image_prompt": gen_data["image_prompt"],
                    "image_provider": gen_data["image_provider"],
                },
            ],
        },
    )
    assert save_res.status_code == 201
    chat_id = save_res.get_json()["id"]

    reopened = client.get(f"/api/chats/{chat_id}").get_json()["chat"]
    assert reopened["messages"][1]["image_url"] == gen_data["image_url"]
    assert reopened["messages"][1]["image_prompt"] == gen_data["image_prompt"]

    # Image is accessible to the owning user (and supports download=1)
    img_res = client.get(gen_data["image_url"])
    assert img_res.status_code == 200
    assert img_res.mimetype == "image/jpeg"
    dl_res = client.get(gen_data["image_url"] + "?download=1")
    assert dl_res.status_code == 200
    assert "attachment;" in dl_res.headers.get("Content-Disposition", "")

    # 5. Unauthorized requests are safely rejected:
    # 5a. Missing/invalid CSRF token
    csrf_fail = client.post(
        "/api/chat/generate-image",
        json={"prompt": "Draw a DNA helix"},
        headers={"X-CSRF-Token": "invalid-csrf"},
    )
    assert csrf_fail.status_code == 403

    # 5b. Cross-user access to another user's generated image is rejected
    with client.session_transaction() as sess:
        sess["user_id"] = 2
    other_user_img = client.get(gen_data["image_url"])
    assert other_user_img.status_code == 404


def test_chatbox_image_generation_failures_and_limits(client, monkeypatch):
    # Empty prompt -> 400
    assert client.post("/api/chat/generate-image", json={"prompt": "   "}).status_code == 400

    # Timeout -> 504 with friendly error
    monkeypatch.setattr(
        "services.image_service.requests.get",
        lambda *args, **kwargs: (_ for _ in ()).throw(requests.Timeout("timed out")),
    )
    timeout_res = client.post("/api/chat/generate-image", json={"prompt": "Draw a solar system"})
    assert timeout_res.status_code == 504
    assert "timed out" in timeout_res.get_json()["error"].lower()

    # Invalid image bytes -> 502
    class BadBytesResponse:
        status_code = 200
        content = b"not-an-image"
        headers = {"content-type": "image/jpeg"}

    monkeypatch.setattr("services.image_service.requests.get", lambda *args, **kwargs: BadBytesResponse())
    bad_res = client.post("/api/chat/generate-image", json={"prompt": "Draw a solar system"})
    assert bad_res.status_code == 502

    # Rate limit exceeded -> 429
    monkeypatch.setattr(APIConfig, "CHAT_IMAGE_DAILY_LIMIT", 2)
    limited = client.post("/api/chat/generate-image", json={"prompt": "Draw a solar system"})
    assert limited.status_code == 429


def test_pollinations_503_retry_402_message_and_hf_fallback(client, monkeypatch):
    jpeg_bytes = _make_jpeg_bytes()
    monkeypatch.setattr("services.image_service.time.sleep", lambda *_: None)

    class MockResp:
        def __init__(self, status_code, content=b""):
            self.status_code = status_code
            self.content = content
            self.headers = {"content-type": "image/jpeg"}

    # 1. Transient 503 on 768x768 succeeds on 512x512 retry
    calls = []
    def fake_retry_get(url, params=None, headers=None, timeout=None):
        calls.append(params.get("width"))
        return MockResp(503) if len(calls) == 1 else MockResp(200, jpeg_bytes)

    monkeypatch.setattr("services.image_service.requests.get", fake_retry_get)
    res_retry = client.post("/api/chat/generate-image", json={"prompt": "Draw a plant cell"})
    assert res_retry.status_code == 200
    assert calls == [768, 512]

    # 2. Persistent 503 falls back to Hugging Face when HF_TOKEN is set
    monkeypatch.setenv("HF_TOKEN", "hf_test_token")
    monkeypatch.setattr("services.image_service.requests.get", lambda *args, **kwargs: MockResp(503))
    monkeypatch.setattr("services.image_service.requests.post", lambda *args, **kwargs: MockResp(200, jpeg_bytes))
    res_hf = client.post("/api/chat/generate-image", json={"prompt": "Draw a plant cell"})
    assert res_hf.status_code == 200
    assert "Hugging Face" in res_hf.get_json()["image_provider"]

    # 3. Pollinations 402 keyless cooldown returns user-friendly 429 when no backup exists
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.setattr("services.image_service.requests.get", lambda *args, **kwargs: MockResp(402))
    res_402 = client.post("/api/chat/generate-image", json={"prompt": "Draw a plant cell"})
    assert res_402.status_code == 429
    assert "45 seconds" in res_402.get_json()["error"]

