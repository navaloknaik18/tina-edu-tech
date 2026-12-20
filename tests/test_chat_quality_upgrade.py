"""Tests for the ChatGPT-level intelligence, streaming, Markdown, and female voice upgrade."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import app as tina_app
from services.ai import provider as ai_provider
from services.ai.prompts import TINA_SYSTEM_PROMPT
from services.voice.voice_manager import (
    DEFAULT_ENGLISH_VOICE,
    DEFAULT_HINDI_VOICE,
    DEFAULT_TAMIL_VOICE,
    DEFAULT_TELUGU_VOICE,
    resolve_voice_id,
    sanitize_for_speech,
)

ROOT = Path(__file__).resolve().parent.parent


def _parse_sse(raw_bytes: bytes):
    """Parse SSE text/event-stream bytes into a list of (event, payload_dict)."""
    text = raw_bytes.decode("utf-8")
    events = []
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events


class _FakeCompletions:
    def __init__(self, handler):
        self._handler = handler
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self._handler(**kwargs)


class _FakeAIClient:
    def __init__(self, handler):
        self.chat = SimpleNamespace(completions=_FakeCompletions(handler))


def _make_completion(content):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


def _make_stream(tokens):
    for tok in tokens:
        yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=tok))])


# ---------------------------------------------------------------------------
# Phase 1: Prompt quality & configurable AI provider abstraction
# ---------------------------------------------------------------------------


def test_system_prompt_contains_quality_and_safety_rules():
    for phrase in (
        "ACCURACY & HONESTY",
        "Never invent facts, statistics, citations, URLs",
        "NEVER claim untested code was executed",
        "English, Telugu, or Hindi",
        "MARKDOWN",
        "```python",
        "$...$",
    ):
        assert phrase in TINA_SYSTEM_PROMPT


def test_ai_provider_endpoint_unconfigured_and_configured(client, monkeypatch):
    monkeypatch.setitem(tina_app.app.extensions, "tina_ai_client", None)
    res = client.get("/api/ai/provider")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["configured"] is False
    assert data["primary_model"] is None
    assert data["streaming_supported"] is True
    assert "GROQ_API_KEY" not in json.dumps({k: v for k, v in data.items() if k != "free_tier_note"})

    fake = _FakeAIClient(lambda **kw: _make_completion("ok"))
    monkeypatch.setitem(tina_app.app.extensions, "tina_ai_client", fake)
    res2 = client.get("/api/ai/provider")
    d2 = res2.get_json()
    assert d2["configured"] is True
    assert d2["primary_model"] == tina_app.app.config["GROQ_MODEL"]


def test_complete_chat_missing_key_empty_invalid_and_fallback(monkeypatch):
    # Missing client
    with pytest.raises(ai_provider.AIProviderError, match="not configured"):
        ai_provider.complete_chat(None, [{"role": "user", "content": "hi"}], model="m1")

    # Invalid response structure
    bad_client = _FakeAIClient(lambda **kw: SimpleNamespace(choices=[]))
    with pytest.raises(ai_provider.AIProviderError, match="invalid response"):
        ai_provider.complete_chat(bad_client, [{"role": "user", "content": "hi"}], model="m1")

    # Empty content
    empty_client = _FakeAIClient(lambda **kw: _make_completion("   "))
    with pytest.raises(ai_provider.AIProviderError, match="empty answer"):
        ai_provider.complete_chat(empty_client, [{"role": "user", "content": "hi"}], model="m1")

    # Fallback model succeeds when primary fails
    monkeypatch.setenv("TINA_AI_FALLBACK_MODELS", "backup-model")

    def handler(**kw):
        if kw["model"] == "primary-model":
            raise RuntimeError("rate limited")
        return _make_completion("Fallback succeeded.")

    fb_client = _FakeAIClient(handler)
    text, used = ai_provider.complete_chat(fb_client, [{"role": "user", "content": "hi"}], model="primary-model")
    assert text == "Fallback succeeded."
    assert used == "backup-model"
    assert [c["model"] for c in fb_client.chat.completions.calls] == ["primary-model", "backup-model"]


def test_stream_chat_tokens_failure_and_fallback(monkeypatch):
    with pytest.raises(ai_provider.AIProviderError, match="not configured"):
        list(ai_provider.stream_chat(None, [], model="m1"))

    empty_stream = _FakeAIClient(lambda **kw: _make_stream([]))
    with pytest.raises(ai_provider.AIProviderError, match="without returning"):
        list(ai_provider.stream_chat(empty_stream, [{"role": "user", "content": "hi"}], model="m1"))

    monkeypatch.setenv("TINA_AI_FALLBACK_MODELS", "stream-backup")

    def handler(**kw):
        if kw["model"] == "stream-primary":
            raise RuntimeError("upstream 503")
        return _make_stream(["Hello ", "world", "!"])

    client = _FakeAIClient(handler)
    tokens = list(ai_provider.stream_chat(client, [{"role": "user", "content": "hi"}], model="stream-primary"))
    assert tokens == ["Hello ", "world", "!"]


# ---------------------------------------------------------------------------
# Phase 2 & 3: /api/chat/stream SSE, context, formatting, honesty & errors
# ---------------------------------------------------------------------------


def test_chat_stream_validation_and_unconfigured(client, monkeypatch):
    monkeypatch.setitem(tina_app.app.extensions, "tina_ai_client", None)

    assert client.post("/api/chat/stream", data="not json", content_type="application/json").status_code == 400
    assert client.post("/api/chat/stream", json={"message": "   "}).status_code == 400
    assert client.post("/api/chat/stream", json={"message": "a" * 5000}).status_code == 400

    res = client.post("/api/chat/stream", json={"message": "What is gravity?"})
    assert res.status_code == 503
    assert "GROQ_API_KEY" in res.get_json()["error"]


def test_chat_stream_csrf_enforced(tmp_path, monkeypatch):
    test_db = tmp_path / "csrf_stream.db"
    from db.migrations import init_db

    init_db(test_db)
    tina_app.app.config["TESTING"] = True
    tina_app.app.config["DB_PATH"] = test_db
    monkeypatch.setattr(tina_app, "DB_PATH", test_db)
    with tina_app.app.test_client() as raw_client:
        res = raw_client.post("/api/chat/stream", json={"message": "Hello"})
        assert res.status_code == 403


def test_chat_stream_simple_complex_followup_long_and_telugu(client, monkeypatch):
    captured_messages = []

    def make_handler(chunks):
        def _handler(**kw):
            if kw.get("stream"):
                captured_messages.append(kw["messages"])
                return _make_stream(chunks)
            return _make_completion("general")
        return _handler

    # 1. Simple factual question
    monkeypatch.setitem(
        tina_app.app.extensions,
        "tina_ai_client",
        _FakeAIClient(make_handler(["Water boils at ", "**100°C** at sea level."])),
    )
    res = client.post("/api/chat/stream", json={"message": "At what temperature does water boil?", "mode": "text"})
    assert res.status_code == 200
    assert "text/event-stream" in res.content_type
    events = _parse_sse(res.data)
    names = [e[0] for e in events]
    assert names[0] == "meta"
    assert "token" in names
    assert names[-1] == "done"
    assert events[-1][1]["reply"] == "Water boils at **100°C** at sea level."

    # 2. Complex + long formatted answer with headings, table, math, and fenced code
    long_tokens = [
        "## Binary Search\n\n",
        "| Metric | Value |\n| --- | --- |\n| Time | $O(\\log n)$ |\n\n",
        "```python\ndef binary_search(arr, target):\n    return -1\n```\n",
    ]
    monkeypatch.setitem(tina_app.app.extensions, "tina_ai_client", _FakeAIClient(make_handler(long_tokens)))
    res_long = client.post("/api/chat/stream", json={"message": "Explain binary search with code and complexity.", "mode": "text"})
    done_long = _parse_sse(res_long.data)[-1][1]
    assert "## Binary Search" in done_long["reply"]
    assert "| Metric | Value |" in done_long["reply"]
    assert "```python" in done_long["reply"]

    # 3. Follow-up question preserves conversation history
    history = [
        {"role": "user", "content": "Explain Ohm's Law."},
        {"role": "assistant", "content": "Ohm's Law states $V = I \\cdot R$."},
    ]
    monkeypatch.setitem(
        tina_app.app.extensions,
        "tina_ai_client",
        _FakeAIClient(make_handler(["Sure — if resistance doubles at constant voltage, current halves."])),
    )
    res_fu = client.post(
        "/api/chat/stream",
        json={"message": "What happens if R doubles?", "history": history, "mode": "text"},
    )
    assert res_fu.status_code == 200
    fu_events = _parse_sse(res_fu.data)
    assert fu_events[-1][0] == "done"
    sent = captured_messages[-1]
    assert sent[1]["content"] == "Explain Ohm's Law."
    assert sent[2]["content"] == "Ohm's Law states $V = I \\cdot R$."
    assert sent[3]["content"] == "What happens if R doubles?"

    # 4. Telugu response streaming
    telugu_reply = "న్యూటన్ యొక్క రెండవ నియమం $F = ma$."
    monkeypatch.setitem(tina_app.app.extensions, "tina_ai_client", _FakeAIClient(make_handler([telugu_reply])))
    res_te = client.post("/api/chat/stream", json={"message": "న్యూటన్ రెండవ నియమాన్ని వివరించండి", "mode": "text"})
    assert _parse_sse(res_te.data)[-1][1]["reply"] == telugu_reply


def test_chat_stream_video_unavailable_honesty(client, monkeypatch):
    monkeypatch.setitem(tina_app.app.extensions, "tina_ai_client", None)
    res = client.post("/api/chat/stream", json={"message": "Generate a video explaining photosynthesis"})
    assert res.status_code == 200
    events = _parse_sse(res.data)
    assert events[0][1]["video_available"] is False
    assert "not connected" in events[-1][1]["reply"].lower()


def test_chat_stream_provider_error_emits_error_event(client, monkeypatch):
    def failing(**kw):
        raise RuntimeError("boom")

    monkeypatch.setitem(tina_app.app.extensions, "tina_ai_client", _FakeAIClient(failing))
    res = client.post("/api/chat/stream", json={"message": "Explain recursion", "mode": "text"})
    assert res.status_code == 200
    events = _parse_sse(res.data)
    assert events[-1][0] == "error"
    assert "error" in events[-1][1]


def test_chat_stream_unified_jarvis_routing(client):
    res = client.post("/api/chat/stream", json={"message": "Remember that I prefer Python examples"})
    assert res.status_code == 200
    events = _parse_sse(res.data)
    assert events[0][0] == "meta"
    assert events[0][1]["routed_service"] == "memory"
    assert events[-1][0] == "done"
    assert events[-1][1]["routed_agent"]


# ---------------------------------------------------------------------------
# Phase 4: Female voice resolution & speech sanitization
# ---------------------------------------------------------------------------


def test_female_voice_resolution_multilingual():
    en = resolve_voice_id("auto", "Hello, explain recursion.", "English")
    assert en["voice_id"] == DEFAULT_ENGLISH_VOICE

    te = resolve_voice_id("auto", "నమస్కారం, ఎలా ఉన్నారు?", "English")
    assert te["voice_id"] == DEFAULT_TELUGU_VOICE

    hi = resolve_voice_id("auto", "नमस्ते, मुझे पायथन सिखाओ।", "English")
    assert hi["voice_id"] == DEFAULT_HINDI_VOICE

    ta = resolve_voice_id("auto", "வணக்கம், இது தமிழ்.", "English")
    assert ta["voice_id"] == DEFAULT_TAMIL_VOICE


def test_sanitize_for_speech_strips_markdown_math_tables_citations_and_keeps_telugu():
    sample = (
        "## Newton's Law\n"
        "Force equals mass times acceleration [1], [2].\n"
        "$$\nF = \\frac{dp}{dt}\n$$\n"
        "Inline formula $E = mc^2$ and cost is $100.\n"
        "| Term | Meaning |\n"
        "| --- | --- |\n"
        "| F | Force |\n"
        "See [Physics Docs](https://example.com/physics).\n"
        "```python\nprint('hi')\n```\n"
        "---"
    )
    spoken = sanitize_for_speech(sample)
    assert "```" not in spoken
    assert "https://" not in spoken
    assert "[1]" not in spoken
    assert "[2]" not in spoken
    assert "$$" not in spoken
    assert "\\frac" not in spoken
    assert "| ---" not in spoken
    assert "##" not in spoken
    assert "code example omitted for speech" in spoken
    assert "dp over dt" in spoken
    assert "$100" in spoken
    assert "Physics Docs" in spoken

    te_spoken = sanitize_for_speech("## న్యూటన్\n**బలం** = ద్రవ్యరాశి × త్వరణం [1]")
    assert "న్యూటన్" in te_spoken
    assert "బలం" in te_spoken
    assert "#" not in te_spoken
    assert "*" not in te_spoken
    assert "[1]" not in te_spoken


# ---------------------------------------------------------------------------
# Phase 5 & UI integrity checks
# ---------------------------------------------------------------------------


def test_assistant_page_and_frontend_assets_ready(client):
    res = client.get("/assistant")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert 'id="chatForm"' in html
    assert 'id="chatMessages"' in html
    assert "data-voice-continuous" in html
    assert "data-voice-input" in html

    portal_js = (ROOT / "static" / "portal.js").read_text(encoding="utf-8")
    assert "/api/chat/stream" in portal_js
    assert "data-copy-code" in portal_js
    assert "data-replay-reply" in portal_js
    assert "chat-table-wrap" in portal_js
    assert "chat-math-block" in portal_js
    assert "escapeHtml" in portal_js
    assert "is-streaming" in portal_js

    voice_js = (ROOT / "static" / "voice.js").read_text(encoding="utf-8")
    assert "replay" in voice_js
    assert "interrupt" in voice_js
    assert "cleanMathForSpeech" in voice_js
    assert "FEMALE_NAME_HINTS" in voice_js

    portal_css = (ROOT / "static" / "portal.css").read_text(encoding="utf-8")
    assert ".chat-code-block" in portal_css
    assert ".chat-table" in portal_css
    assert ".chat-math-block" in portal_css
    assert "is-streaming" in portal_css
