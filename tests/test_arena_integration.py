"""Mocked tests for the Arena AI integration, security guardrails, and honest capability reporting."""

from __future__ import annotations

import io
import json
from pathlib import Path

from PIL import Image
import pytest
import requests

import app as tina_app
from db.connection import get_db
from services.arena.client import ArenaClient, clear_arena_cache
from services.arena.exceptions import ArenaConfigurationError, redact_secrets
from services.arena.image_generation import _record_media_result

ROOT = Path(__file__).resolve().parent.parent
FAKE_ARENA_KEY = "sk-arena-dummy-unit-test-key-0000"


class DummyArenaResponse:
    def __init__(self, status_code=200, json_data=None, headers=None):
        self.status_code = status_code
        self._json_data = json_data
        self.headers = headers or {}

    def json(self):
        if isinstance(self._json_data, Exception):
            raise self._json_data
        return self._json_data


def _make_png_bytes(width=8, height=8) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color="purple").save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(autouse=True)
def reset_arena_state(monkeypatch):
    clear_arena_cache()
    monkeypatch.setattr("services.arena.client.time.sleep", lambda *_: None)
    yield
    clear_arena_cache()


def test_secret_redaction_and_client_repr():
    leaked = f"Authorization failed with Bearer {FAKE_ARENA_KEY} for {FAKE_ARENA_KEY}"
    safe = redact_secrets(leaked, FAKE_ARENA_KEY)
    assert FAKE_ARENA_KEY not in safe
    assert "[REDACTED]" in safe

    client_obj = ArenaClient(api_key=FAKE_ARENA_KEY)
    assert FAKE_ARENA_KEY not in repr(client_obj)
    assert "configured" in repr(client_obj)

    with pytest.raises(ArenaConfigurationError):
        ArenaClient(api_key=FAKE_ARENA_KEY, base_url="http://api.arena.ai/v1")


def test_unconfigured_arena_status_models_and_capabilities(client, monkeypatch):
    monkeypatch.setitem(tina_app.app.config, "ARENA_API_KEY", "")
    monkeypatch.delenv("ARENA_API_KEY", raising=False)

    status_res = client.get("/api/arena/status")
    assert status_res.status_code == 200
    status = status_res.get_json()
    assert status["success"] is True
    assert status["configured"] is False
    assert status["model_count"] == 0
    assert status["capabilities"]["image_generation"]["available"] is False
    assert status["capabilities"]["text_to_video"]["available"] is False
    assert "GET /v1/models" in status["documented_endpoints"]

    models_res = client.get("/api/arena/models")
    assert models_res.status_code == 503
    assert models_res.get_json()["code"] == "arena_not_configured"

    cap_res = client.get("/api/arena/capabilities")
    assert cap_res.status_code == 200
    assert cap_res.get_json()["configured"] is False


def test_dynamic_model_discovery_auth_header_caching_and_no_secret_leak(client, monkeypatch):
    monkeypatch.setitem(tina_app.app.config, "ARENA_API_KEY", FAKE_ARENA_KEY)
    calls = []

    def fake_request(method, url, headers=None, json=None, timeout=None):
        calls.append({"method": method, "url": url, "headers": headers or {}})
        return DummyArenaResponse(
            200,
            {
                "object": "list",
                "data": [
                    {
                        "id": "arena-auto",
                        "owned_by": "arena",
                        "modalities": {"input": ["text"], "output": ["text"]},
                    },
                    {
                        "id": "vision-chat-model",
                        "owned_by": "example-lab",
                        "modalities": {"input": ["text", "image"], "output": ["text"]},
                        "attachment": True,
                        "tool_call": True,
                        "reasoning": True,
                        "variants": ["low", "high"],
                        "limit": {"context": 200000, "output": 16384},
                    },
                ],
            },
        )

    monkeypatch.setattr("services.arena.client.requests.request", fake_request)

    res1 = client.get("/api/arena/models")
    assert res1.status_code == 200
    raw = res1.get_data(as_text=True)
    assert FAKE_ARENA_KEY not in raw

    data = res1.get_json()
    assert data["success"] is True
    assert data["model_count"] == 2
    assert calls[0]["method"] == "GET"
    assert calls[0]["url"] == "https://api.arena.ai/v1/models"
    assert calls[0]["headers"]["Authorization"] == f"Bearer {FAKE_ARENA_KEY}"

    caps = data["capabilities"]
    assert caps["text_chat"]["available"] is True
    assert caps["image_input"]["available"] is True
    assert caps["image_input"]["models"] == ["vision-chat-model"]
    assert caps["image_generation"]["available"] is False
    assert caps["image_editing"]["available"] is False
    assert caps["text_to_video"]["available"] is False
    assert caps["image_to_video"]["available"] is False

    # Cached response should not hit upstream a second time
    res2 = client.get("/api/arena/models")
    assert res2.status_code == 200
    assert len(calls) == 1

    # Explicit refresh=1 bypasses cache
    res3 = client.get("/api/arena/models?refresh=1")
    assert res3.status_code == 200
    assert len(calls) == 2


def test_invalid_credentials_timeout_rate_limit_and_transient_retry(client, monkeypatch):
    monkeypatch.setitem(tina_app.app.config, "ARENA_API_KEY", FAKE_ARENA_KEY)
    monkeypatch.setitem(tina_app.app.config, "ARENA_MAX_RETRIES", 1)

    # 1. Invalid credentials (401)
    monkeypatch.setattr(
        "services.arena.client.requests.request",
        lambda *a, **kw: DummyArenaResponse(401, {"error": f"bad key {FAKE_ARENA_KEY}"}),
    )
    res_401 = client.get("/api/arena/models")
    assert res_401.status_code == 401
    assert res_401.get_json()["code"] == "arena_auth_failed"
    assert FAKE_ARENA_KEY not in res_401.get_data(as_text=True)

    # 2. Timeout -> retries once then returns 504
    timeout_calls = []

    def raise_timeout(*a, **kw):
        timeout_calls.append(1)
        raise requests.Timeout("timed out")

    monkeypatch.setattr("services.arena.client.requests.request", raise_timeout)
    res_timeout = client.get("/api/arena/models")
    assert res_timeout.status_code == 504
    assert len(timeout_calls) == 2

    # 3. Transient 503 succeeds on retry
    retry_calls = []

    def flaky_503(*a, **kw):
        retry_calls.append(1)
        if len(retry_calls) == 1:
            return DummyArenaResponse(503, {"error": "temporary"})
        return DummyArenaResponse(200, {"data": [{"id": "arena-auto"}]})

    monkeypatch.setattr("services.arena.client.requests.request", flaky_503)
    res_ok = client.get("/api/arena/models")
    assert res_ok.status_code == 200
    assert len(retry_calls) == 2

    # 4. Rate limit (429) triggers cooldown without hammering upstream
    clear_arena_cache()
    rl_calls = []

    def always_429(*a, **kw):
        rl_calls.append(1)
        return DummyArenaResponse(429, {"error": "slow down"}, headers={"Retry-After": "45"})

    monkeypatch.setattr("services.arena.client.requests.request", always_429)
    res_429 = client.get("/api/arena/models")
    assert res_429.status_code == 429
    assert res_429.get_json()["details"]["retry_after_seconds"] == 45
    res_cooldown = client.get("/api/arena/models")
    assert res_cooldown.status_code == 429
    assert len(rl_calls) == 1


def test_unsupported_image_and_video_fail_honestly_without_fallback(client, monkeypatch):
    monkeypatch.setitem(tina_app.app.config, "ARENA_API_KEY", FAKE_ARENA_KEY)
    upstream_urls = []
    other_provider_called = []

    def fake_arena(*args, **kwargs):
        url = kwargs.get("url") or (args[1] if len(args) > 1 else "")
        upstream_urls.append(url)
        return DummyArenaResponse(
            200,
            {"data": [{"id": "arena-auto", "modalities": {"input": ["text"], "output": ["text"]}}]},
        )

    monkeypatch.setattr("services.arena.client.requests.request", fake_arena)
    monkeypatch.setattr(
        "services.image_service.requests.get",
        lambda *a, **kw: other_provider_called.append("pollinations"),
    )

    img_res = client.post("/api/arena/images/generate", json={"prompt": "A solar system diagram"})
    assert img_res.status_code == 501
    img_data = img_res.get_json()
    assert img_data["code"] == "capability_unavailable"
    assert img_data["provider"] == "arena"
    assert "image_url" not in img_data
    assert other_provider_called == []

    vid_res = client.post("/api/arena/videos/generate", json={"prompt": "Waves crashing on a beach"})
    assert vid_res.status_code == 501
    vid_data = vid_res.get_json()
    assert vid_data["code"] == "capability_unavailable"
    assert vid_data["provider"] == "arena"
    assert "video_url" not in vid_data

    # Confirm no fabricated /images or /videos endpoints were ever called on api.arena.ai
    assert all(url == "https://api.arena.ai/v1/models" for url in upstream_urls)


def test_media_request_validation_and_file_checks(client, monkeypatch):
    monkeypatch.setitem(tina_app.app.config, "ARENA_API_KEY", FAKE_ARENA_KEY)

    assert client.post("/api/arena/images/generate", data="bad", content_type="application/json").status_code == 400
    assert client.post("/api/arena/images/generate", json={"prompt": "   "}).status_code == 400
    assert client.post("/api/arena/images/generate", json={"prompt": "a" * 1600}).status_code == 400
    assert client.post("/api/arena/videos/generate", json={"prompt": ""}).status_code == 400
    assert client.post("/api/arena/videos/generate", json={"prompt": "v" * 1600}).status_code == 400

    # Invalid uploaded image bytes -> 400
    bad_upload = client.post(
        "/api/arena/videos/generate",
        data={"prompt": "Animate this", "image": (io.BytesIO(b"not-an-image"), "bad.png")},
        content_type="multipart/form-data",
    )
    assert bad_upload.status_code == 400

    # Valid PNG upload still verifies capabilities honestly -> 501
    monkeypatch.setattr(
        "services.arena.client.requests.request",
        lambda *a, **kw: DummyArenaResponse(200, {"data": [{"id": "arena-auto"}]}),
    )
    good_upload = client.post(
        "/api/arena/videos/generate",
        data={"prompt": "Animate this", "image": (io.BytesIO(_make_png_bytes()), "frame.png")},
        content_type="multipart/form-data",
    )
    assert good_upload.status_code == 501
    assert good_upload.get_json()["details"]["capability"] == "image_to_video"


def test_media_delivery_history_user_isolation_and_csrf(client, tmp_path, monkeypatch):
    png_bytes = _make_png_bytes()
    with tina_app.app.app_context():
        media_id = _record_media_result(
            user_id=1,
            media_type="image",
            mode="text_to_image",
            prompt="Mocked nebula",
            model="future-image-model",
            status="completed",
            mime_type="image/png",
            media_data=png_bytes,
        )

    # Owning user can list history, inspect job, view media, and download media
    hist = client.get("/api/arena/history?type=image").get_json()
    assert hist["success"] is True
    assert len(hist["items"]) == 1
    assert hist["items"][0]["media_url"] == f"/api/arena/media/{media_id}"

    job = client.get(f"/api/arena/videos/jobs/{media_id}").get_json()
    assert job["success"] is True
    assert job["job"]["id"] == media_id

    view = client.get(f"/api/arena/media/{media_id}")
    assert view.status_code == 200
    assert view.mimetype == "image/png"
    assert view.headers.get("Cache-Control") == "private, max-age=86400"

    dl = client.get(f"/api/arena/media/{media_id}?download=1")
    assert dl.status_code == 200
    assert "attachment;" in dl.headers.get("Content-Disposition", "")

    # Invalid history filter -> 400
    assert client.get("/api/arena/history?type=audio").status_code == 400

    # CSRF enforced on Arena mutating endpoints
    csrf_fail = client.post(
        "/api/arena/images/generate",
        json={"prompt": "Draw a circle"},
        headers={"X-CSRF-Token": "invalid"},
    )
    assert csrf_fail.status_code == 403

    # Cross-user access is strictly blocked
    with client.session_transaction() as sess:
        sess["user_id"] = 2
    assert client.get(f"/api/arena/media/{media_id}").status_code == 404
    assert client.get(f"/api/arena/videos/jobs/{media_id}").status_code == 404
    assert client.get("/api/arena/history").get_json()["items"] == []


def test_assistant_and_studio_ui_preserve_existing_features(client):
    assistant_html = client.get("/assistant").get_data(as_text=True)
    # New creative mode menu
    for token in (
        'id="creativeModeChat"',
        'id="creativeModeImage"',
        'id="creativeModeVideo"',
        'id="arenaImagePanel"',
        'id="arenaVideoPanel"',
        'id="arenaUseExistingImage"',
        "arena_studio.js",
        # Existing required IDs preserved
        'id="chatForm"',
        'id="chatMessages"',
        'id="chatImageGenToggle"',
        "data-voice-continuous",
        "data-voice-input",
    ):
        assert token in assistant_html

    studio_html = client.get("/studio").get_data(as_text=True)
    assert 'id="arenaStudioCard"' in studio_html
    assert 'id="arenaRefreshModels"' in studio_html
    assert "arena_studio.js" in studio_html

    # Confirm no real Arena key pattern exists in frontend JS or .env.example
    arena_js = (ROOT / "static" / "arena_studio.js").read_text(encoding="utf-8")
    env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "sk-arena-" not in arena_js
    assert "sk-arena-" not in env_example
    assert "ARENA_API_KEY=\n" in env_example or env_example.endswith("ARENA_API_KEY=")


def test_arena_chat_completions_request_parsing_validation_and_errors(client, monkeypatch):
    # 1. Unconfigured -> 503
    monkeypatch.setitem(tina_app.app.config, "ARENA_API_KEY", "")
    monkeypatch.delenv("ARENA_API_KEY", raising=False)
    unconf = client.post("/api/arena/chat", json={"message": "Hello"})
    assert unconf.status_code == 503
    assert unconf.get_json()["code"] == "arena_not_configured"

    # 2. Validation errors
    monkeypatch.setitem(tina_app.app.config, "ARENA_API_KEY", FAKE_ARENA_KEY)
    assert client.post("/api/arena/chat", data="bad", content_type="application/json").status_code == 400
    assert client.post("/api/arena/chat", json={"messages": []}).status_code == 400
    assert client.post("/api/arena/chat", json={"messages": [{"role": "invalid", "content": "hi"}]}).status_code == 400
    assert client.post("/api/arena/chat", json={"messages": [{"role": "user", "content": "   "}]}).status_code == 400
    assert client.post("/api/arena/chat", json={"message": "hi", "model": "   "}).status_code == 400
    assert client.post("/api/arena/chat", json={"message": "hi", "max_tokens": True}).status_code == 400
    assert client.post("/api/arena/chat", json={"message": "hi", "max_tokens": 99999}).status_code == 400
    assert client.post("/api/arena/chat", json={"message": "hi", "temperature": 3.5}).status_code == 400

    # 3. Successful request & response parsing (including arena-auto router metadata)
    captured = {}

    def fake_chat_ok(method, url, headers=None, json=None, timeout=None):
        captured["method"] = method
        captured["url"] = url
        captured["headers"] = headers or {}
        captured["json"] = json
        return DummyArenaResponse(
            200,
            {
                "id": "chatcmpl-arena-test-123",
                "object": "chat.completion",
                "model": "arena-router",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "Hello from Arena!"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13},
            },
            headers={"X-Arena-Routing-Mode": "router"},
        )

    monkeypatch.setattr("services.arena.client.requests.request", fake_chat_ok)
    ok_res = client.post(
        "/api/arena/chat",
        json={"message": "Say hello in three words.", "model": "arena-auto", "max_tokens": 64, "temperature": 0.1},
    )
    assert ok_res.status_code == 200
    raw = ok_res.get_data(as_text=True)
    assert FAKE_ARENA_KEY not in raw

    body = ok_res.get_json()
    assert body["success"] is True
    assert body["provider"] == "arena"
    assert body["requested_model"] == "arena-auto"
    assert body["model"] == "arena-router"
    assert body["routing_mode"] == "router"
    assert body["content"] == "Hello from Arena!"
    assert body["finish_reason"] == "stop"
    assert body["usage"]["total_tokens"] == 13

    assert captured["method"] == "POST"
    assert captured["url"] == "https://api.arena.ai/v1/chat/completions"
    assert captured["headers"]["Authorization"] == f"Bearer {FAKE_ARENA_KEY}"
    assert captured["json"] == {
        "model": "arena-auto",
        "messages": [{"role": "user", "content": "Say hello in three words."}],
        "max_tokens": 64,
        "temperature": 0.1,
        "stream": False,
    }

    # 4. Upstream 400 error message is safely redacted & propagated
    monkeypatch.setattr(
        "services.arena.client.requests.request",
        lambda *a, **kw: DummyArenaResponse(400, {"error": {"message": f"Invalid model for {FAKE_ARENA_KEY}"}}),
    )
    err_400 = client.post("/api/arena/chat", json={"message": "hi", "model": "bad-model"})
    assert err_400.status_code == 400
    assert FAKE_ARENA_KEY not in err_400.get_data(as_text=True)
    assert "[REDACTED]" in err_400.get_json()["error"]

    # 4b. Upstream 402 insufficient balance is surfaced honestly without leaking credentials
    monkeypatch.setattr(
        "services.arena.client.requests.request",
        lambda *a, **kw: DummyArenaResponse(
            402,
            {"error": {"message": "Your eligible USD balance cannot cover this request."}},
        ),
    )
    err_402 = client.post("/api/arena/chat", json={"message": "hi", "model": "arena-auto"})
    assert err_402.status_code == 402
    assert "balance" in err_402.get_json()["error"].lower()
    assert FAKE_ARENA_KEY not in err_402.get_data(as_text=True)

    # 5. Auth 401 -> 401 without secret leak
    monkeypatch.setattr(
        "services.arena.client.requests.request",
        lambda *a, **kw: DummyArenaResponse(401, {"error": "unauthorized"}),
    )
    assert client.post("/api/arena/chat", json={"message": "hi"}).status_code == 401

    # 6. Malformed choice / empty content -> 502
    monkeypatch.setattr(
        "services.arena.client.requests.request",
        lambda *a, **kw: DummyArenaResponse(200, {"choices": []}),
    )
    assert client.post("/api/arena/chat", json={"message": "hi"}).status_code == 502

    monkeypatch.setattr(
        "services.arena.client.requests.request",
        lambda *a, **kw: DummyArenaResponse(200, {"choices": [{"message": {"role": "assistant", "content": "  "}}]}),
    )
    assert client.post("/api/arena/chat", json={"message": "hi"}).status_code == 502

    # 7. Rate limit 429 -> 429
    clear_arena_cache()
    monkeypatch.setattr(
        "services.arena.client.requests.request",
        lambda *a, **kw: DummyArenaResponse(429, {"error": "rate limit"}, headers={"Retry-After": "12"}),
    )
    assert client.post("/api/arena/chat", json={"message": "hi"}).status_code == 429

    # 8. CSRF enforced
    csrf_res = client.post(
        "/api/arena/chat",
        json={"message": "hi"},
        headers={"X-CSRF-Token": "wrong"},
    )
    assert csrf_res.status_code == 403

    # 9. Default AI provider endpoint remains Groq (unchanged)
    provider_info = client.get("/api/ai/provider").get_json()
    assert provider_info["provider"] == "groq"

