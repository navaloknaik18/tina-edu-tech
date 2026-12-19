"""Phase 6 tests: SSRF-safe browser fetching, HTML extraction, summarization, web monitors, and approval gates."""

import json
import socket

import pytest
import requests

from services.automation import browser_agent


class _FakeResponse:
    def __init__(self, html="", status_code=200, headers=None, encoding="utf-8"):
        self._body = html.encode(encoding)
        self.status_code = status_code
        self.headers = headers or {"Content-Type": "text/html; charset=utf-8"}
        self.encoding = encoding

    def iter_content(self, chunk_size=16384):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i : i + chunk_size]

    def close(self):
        pass


def test_ssrf_blocks_private_loopback_dns_and_bad_schemes(monkeypatch):
    for bad in (
        "file:///etc/passwd",
        "ftp://example.com/file",
        "http://user:pass@example.com/",
        "http://localhost:5000/",
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.1/",
        "http://192.168.1.5/",
        "http://[::1]/",
    ):
        with pytest.raises(browser_agent.UnsafeURLError):
            browser_agent.validate_public_url(bad, resolve_dns=False)

    # DNS rebinding defense: domain resolving to private IP must be rejected
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, proto=0: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))],
    )
    with pytest.raises(browser_agent.UnsafeURLError):
        browser_agent.validate_public_url("https://rebind.attacker.example/", resolve_dns=True)


def test_html_extraction_strips_scripts_and_collects_links():
    html = """
    <html>
      <head>
        <title>Physics Notes — Optics</title>
        <meta name="description" content="Quick study sheet for optics.">
        <script>alert('xss')</script>
        <style>body{color:red}</style>
      </head>
      <body>
        <h1>Refraction</h1>
        <p>Light bends when entering a denser medium.</p>
        <a href="/snell">Snell's Law</a>
      </body>
    </html>
    """
    extracted = browser_agent.extract_html_content(html, "https://example.edu/optics")
    assert extracted["title"] == "Physics Notes — Optics"
    assert extracted["description"] == "Quick study sheet for optics."
    assert "alert" not in extracted["text"]
    assert "color:red" not in extracted["text"]
    assert "Light bends" in extracted["text"]
    assert extracted["links"] == [{"title": "Snell's Law", "url": "https://example.edu/snell"}]


def test_fetch_blocks_redirect_to_internal_host(monkeypatch):
    monkeypatch.setattr(browser_agent, "validate_public_url", lambda url, resolve_dns=True: (
        (_ for _ in ()).throw(browser_agent.UnsafeURLError("blocked")) if "127.0.0.1" in url else url
    ))
    monkeypatch.setattr(
        requests,
        "get",
        lambda *a, **kw: _FakeResponse(status_code=302, headers={"Location": "http://127.0.0.1:5000/secret"}),
    )
    with pytest.raises(browser_agent.UnsafeURLError):
        browser_agent.fetch_page("https://public.example.com/start")


def test_summarize_monitor_and_export_delete(client, monkeypatch):
    pages = {
        "https://example.edu/news": "<html><title>Campus AI</title><body><p>Version 1 released. Great news for students. Read more details.</p></body></html>",
    }
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, proto=0: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))],
    )
    monkeypatch.setattr(requests, "get", lambda url, **kw: _FakeResponse(html=pages[url]))

    # Status
    status = client.get("/api/automation/status").get_json()
    assert status["safe_fetch_available"] is True

    # Summarize (extractive fallback without Groq key)
    summ = client.post("/api/automation/summarize", json={"url": "https://example.edu/news"})
    assert summ.status_code == 200
    s_data = summ.get_json()
    assert s_data["title"] == "Campus AI"
    assert s_data["summary_mode"] == "extractive"
    assert "Version 1 released" in s_data["summary"]

    # Monitor CRUD + change detection
    created = client.post("/api/automation/monitors", json={"url": "https://example.edu/news", "label": "AI News"})
    assert created.status_code == 201
    mid = created.get_json()["monitor"]["id"]

    check1 = client.post(f"/api/automation/monitors/{mid}/check").get_json()["monitor"]
    assert check1["changed"] is False

    pages["https://example.edu/news"] = "<html><title>Campus AI</title><body><p>Version 2 released with updates.</p></body></html>"
    check2 = client.post(f"/api/automation/monitors/{mid}/check").get_json()["monitor"]
    assert check2["changed"] is True

    # Export includes web_monitors
    exported = json.loads(client.get("/api/auth/export").data.decode("utf-8"))
    assert len(exported["web_monitors"]) == 1

    # Delete monitor
    assert client.delete(f"/api/automation/monitors/{mid}").status_code == 200
    assert client.get("/api/automation/monitors").get_json()["monitors"] == []


def test_sensitive_browser_action_requires_approval(client):
    res = client.post(
        "/api/automation/action/propose",
        json={"action_type": "form_submit", "url": "https://example.edu/apply", "details": "Scholarship form"},
    )
    assert res.status_code == 202
    data = res.get_json()
    assert data["status"] == "awaiting_approval"
    assert data["approval"]["risk_level"] == "sensitive"

    # Bad action rejected
    assert client.post(
        "/api/automation/action/propose",
        json={"action_type": "exec_js", "url": "https://example.edu"},
    ).status_code == 400
