"""Phase 3 tests: Natural female voice catalog, English/Telugu resolution, fallback, prefs, STT, and rate limits."""

from io import BytesIO
from types import SimpleNamespace

from routes import voice as voice_routes
from services.voice import text_to_speech, voice_manager


def test_voice_status_and_catalog_default_female(client):
    res = client.get("/api/voice/status")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["default_gender"] == "female"
    assert data["preferences"]["voice_enabled"] is True
    assert data["preferences"]["voice_id"] == "auto"

    cat = client.get("/api/voice/voices").get_json()
    assert cat["default_english"] == "en-IN-NeerjaExpressiveNeural"
    assert cat["default_telugu"] == "te-IN-ShrutiNeural"
    assert all(v["gender"] == "female" for v in cat["voices"])


def test_script_aware_female_voice_resolution():
    en = voice_manager.resolve_voice_id("auto", "Explain Newton's laws", "English")
    assert en["voice_id"] == "en-IN-NeerjaExpressiveNeural"
    assert en["locale"] == "en-IN"

    te = voice_manager.resolve_voice_id("auto", "నమస్కారం, ఎలా ఉన్నారు?", "English")
    assert te["voice_id"] == "te-IN-ShrutiNeural"
    assert te["locale"] == "te-IN"

    te_pref = voice_manager.resolve_voice_id("auto", "Hello", "Telugu")
    assert te_pref["voice_id"] == "te-IN-ShrutiNeural"

    hi = voice_manager.resolve_voice_id("auto", "नमस्ते दोस्त", "English")
    assert hi["voice_id"] == "hi-IN-SwaraNeural"

    explicit = voice_manager.resolve_voice_id("en-GB-SoniaNeural", "నమస్కారం", "Telugu")
    assert explicit["voice_id"] == "en-GB-SoniaNeural"


def test_sanitize_for_speech_removes_markdown_and_urls():
    raw = "Check **Newton's law** at https://example.com/physics `F=ma`\n```python\nprint(1)\n```"
    cleaned = voice_manager.sanitize_for_speech(raw)
    assert "**" not in cleaned
    assert "https://" not in cleaned
    assert "print(1)" not in cleaned
    assert "code example omitted for speech" in cleaned
    assert "Newton's law" in cleaned
    assert "F=ma" in cleaned


def test_voice_preferences_update_and_validation(client):
    upd = client.put(
        "/api/voice/preferences",
        json={
            "voice_enabled": True,
            "voice_id": "te-IN-ShrutiNeural",
            "voice_speed": 2.5,  # clamped to 1.6
            "voice_volume": -0.2,  # clamped to 0.0
            "auto_speak": True,
            "wake_word_enabled": True,
        },
    )
    assert upd.status_code == 200
    prefs = upd.get_json()["preferences"]
    assert prefs["voice_id"] == "te-IN-ShrutiNeural"
    assert prefs["voice_speed"] == 1.6
    assert prefs["voice_volume"] == 0.0
    assert prefs["auto_speak"] is True
    assert prefs["wake_word_enabled"] is True

    bad = client.put("/api/voice/preferences", json={"voice_id": "robotic-male-voice"})
    assert bad.status_code == 400


def test_synthesize_falls_back_gracefully_and_respects_disabled(client, monkeypatch):
    voice_routes.reset_voice_rate_limits()

    def fake_unavailable(*args, **kwargs):
        raise text_to_speech.TTSUnavailableError("edge-tts missing")

    monkeypatch.setattr(text_to_speech, "synthesize_mp3", fake_unavailable)
    res = client.post("/api/voice/synthesize", json={"text": "నమస్కారం TINA"})
    assert res.status_code == 503
    data = res.get_json()
    assert data["fallback"] == "browser"
    assert data["recommended_voice"] == "te-IN-ShrutiNeural"
    assert data["recommended_locale"] == "te-IN"

    # Disable voice -> synthesis returns 403
    client.put("/api/voice/preferences", json={"voice_enabled": False})
    disabled = client.post("/api/voice/synthesize", json={"text": "Hello"})
    assert disabled.status_code == 403
    assert disabled.get_json()["fallback"] == "disabled"


def test_synthesize_returns_mp3_when_provider_available(client, monkeypatch):
    voice_routes.reset_voice_rate_limits()
    monkeypatch.setattr(
        text_to_speech,
        "synthesize_mp3",
        lambda text, voice_id, **kwargs: (b"ID3fakemp3bytes", "audio/mpeg"),
    )
    res = client.post("/api/voice/synthesize", json={"text": "Hello **student**!", "voice_id": "auto"})
    assert res.status_code == 200
    assert res.mimetype == "audio/mpeg"
    assert res.headers["X-Tina-Voice-Id"] == "en-IN-NeerjaExpressiveNeural"
    assert res.data == b"ID3fakemp3bytes"


def test_transcribe_stt_validation_and_mock_provider(client, monkeypatch):
    voice_routes.reset_voice_rate_limits()

    # Without AI client configured -> browser fallback
    monkeypatch.setitem(client.application.extensions, "tina_ai_client", None)
    res = client.post(
        "/api/voice/transcribe",
        data={"audio": (BytesIO(b"RIFFdata"), "clip.wav", "audio/wav")},
        content_type="multipart/form-data",
    )
    assert res.status_code == 503
    assert res.get_json()["fallback"] == "browser"

    # With mock Groq Whisper client
    class FakeTranscriptions:
        def create(self, **kwargs):
            return SimpleNamespace(text="Explain photosynthesis")

    class FakeAudio:
        transcriptions = FakeTranscriptions()

    class FakeClient:
        audio = FakeAudio()

    monkeypatch.setitem(client.application.extensions, "tina_ai_client", FakeClient())
    ok = client.post(
        "/api/voice/transcribe",
        data={"audio": (BytesIO(b"RIFFdata"), "clip.wav", "audio/wav"), "language": "en"},
        content_type="multipart/form-data",
    )
    assert ok.status_code == 200
    assert ok.get_json()["text"] == "Explain photosynthesis"
    assert ok.get_json()["provider"] == "groq-whisper"

    # Unsupported MIME type rejected
    bad = client.post(
        "/api/voice/transcribe",
        data={"audio": (BytesIO(b"MZexe"), "bad.exe", "application/octet-stream")},
        content_type="multipart/form-data",
    )
    assert bad.status_code == 400


def test_voice_rate_limit_and_csrf(client, monkeypatch):
    voice_routes.reset_voice_rate_limits()
    monkeypatch.setattr(voice_routes, "TTS_LIMIT_PER_MIN", 2)
    monkeypatch.setattr(
        text_to_speech,
        "synthesize_mp3",
        lambda text, voice_id, **kwargs: (b"ID3", "audio/mpeg"),
    )
    assert client.post("/api/voice/synthesize", json={"text": "One"}).status_code == 200
    assert client.post("/api/voice/synthesize", json={"text": "Two"}).status_code == 200
    assert client.post("/api/voice/synthesize", json={"text": "Three"}).status_code == 429

    saved = client.environ_base.pop("HTTP_X_CSRF_TOKEN")
    try:
        assert client.put("/api/voice/preferences", json={"voice_enabled": False}).status_code == 403
    finally:
        client.environ_base["HTTP_X_CSRF_TOKEN"] = saved


def test_voice_script_and_settings_panel_rendered(client):
    home = client.get("/")
    assert home.status_code == 200
    assert b"voice.js" in home.data

    settings = client.get("/settings")
    assert settings.status_code == 200
    assert b"jarvisVoiceSection" in settings.data
    assert b"voiceTestTelugu" in settings.data
    assert b"voiceTestEnglish" in settings.data
