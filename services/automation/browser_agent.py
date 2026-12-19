"""SSRF-guarded web fetch, HTML extraction, summarization, and website monitoring service."""

import hashlib
import importlib.util
import ipaddress
import re
import socket
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urljoin, urlparse

import requests

from db.connection import get_db

MAX_RESPONSE_BYTES = 512 * 1024  # 512 KB
MAX_REDIRECTS = 3
MAX_EXTRACTED_CHARS = 12000
MAX_MONITORS_PER_USER = 25
REQUEST_TIMEOUT = (5, 10)
USER_AGENT = "TINA-AI-Assistant/1.0 (+https://tina.edu.tech)"


class UnsafeURLError(ValueError):
    """Raised when a URL fails SSRF or scheme validation."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def playwright_installed() -> bool:
    return importlib.util.find_spec("playwright") is not None


def _is_forbidden_ip(ip_obj) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_reserved
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
    )


def validate_public_url(url: str, *, resolve_dns: bool = True) -> str:
    """Strictly validate HTTP/HTTPS public URLs and block SSRF targets."""
    cleaned = str(url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise UnsafeURLError("Only valid http:// or https:// URLs are permitted.")
    if parsed.username or parsed.password:
        raise UnsafeURLError("Embedded credentials in URLs are not permitted.")

    host = parsed.hostname.lower().strip(".")
    if host in ("localhost", "localhost.localdomain") or host.endswith((".local", ".internal")):
        raise UnsafeURLError("Local or internal hostnames are blocked for safety.")

    try:
        raw_ip = ipaddress.ip_address(host)
    except ValueError:
        raw_ip = None

    if raw_ip is not None:
        if _is_forbidden_ip(raw_ip):
            raise UnsafeURLError("Private, loopback, or internal IP addresses are blocked.")
        return cleaned

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
        except socket.gaierror as exc:
            raise UnsafeURLError(f"Could not resolve hostname '{host}'.") from exc
        if not infos:
            raise UnsafeURLError(f"Hostname '{host}' resolved to no addresses.")
        for info in infos:
            ip_str = info[4][0]
            try:
                ip_obj = ipaddress.ip_address(ip_str)
            except ValueError:
                raise UnsafeURLError("Hostname resolved to an invalid address.")
            if _is_forbidden_ip(ip_obj):
                raise UnsafeURLError("Hostname resolves to a private or internal IP address.")

    return cleaned


class _ReadableHTMLParser(HTMLParser):
    """Lightweight stdlib HTML text/title/meta/link extractor (skips scripts/styles)."""

    SKIP_TAGS = {"script", "style", "noscript", "svg", "iframe"}

    def __init__(self, base_url: str):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self._skip_depth = 0
        self._in_title = False
        self.title_parts: List[str] = []
        self.description = ""
        self.text_parts: List[str] = []
        self.links: List[Dict[str, str]] = []
        self._current_href: Optional[str] = None
        self._current_link_text: List[str] = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t in self.SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if t == "title":
            self._in_title = True
        elif t == "meta" and attr_map.get("name", "").lower() == "description" and not self.description:
            self.description = attr_map.get("content", "").strip()[:400]
        elif t == "a":
            href = attr_map.get("href", "").strip()
            if href and not href.startswith(("#", "javascript:", "mailto:")):
                full = urljoin(self.base_url, href)
                if full.startswith(("http://", "https://")):
                    self._current_href = full
                    self._current_link_text = []

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in self.SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
            return
        if t == "title":
            self._in_title = False
        elif t == "a" and self._current_href:
            label = re.sub(r"\s+", " ", " ".join(self._current_link_text)).strip()[:120]
            if label and len(self.links) < 15:
                self.links.append({"title": label, "url": self._current_href})
            self._current_href = None
            self._current_link_text = []

    def handle_data(self, data):
        if self._skip_depth:
            return
        if self._in_title:
            self.title_parts.append(data)
            return
        cleaned = data.strip()
        if not cleaned:
            return
        if self._current_href:
            self._current_link_text.append(cleaned)
        self.text_parts.append(cleaned)


def extract_html_content(html: str, base_url: str) -> Dict[str, Any]:
    parser = _ReadableHTMLParser(base_url)
    parser.feed(html or "")
    title = re.sub(r"\s+", " ", " ".join(parser.title_parts)).strip()[:200]
    text = re.sub(r"\s+", " ", " ".join(parser.text_parts)).strip()[:MAX_EXTRACTED_CHARS]
    return {
        "title": title,
        "description": parser.description,
        "text": text,
        "links": parser.links,
        "content_hash": hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
    }


def fetch_page(url: str, *, resolve_dns: bool = True) -> Dict[str, Any]:
    """Safely fetch a public HTTP/HTTPS page with per-hop SSRF validation and byte cap."""
    current_url = validate_public_url(url, resolve_dns=resolve_dns)
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9"}

    for _ in range(MAX_REDIRECTS + 1):
        resp = requests.get(
            current_url,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=False,
            stream=True,
        )
        try:
            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("Location", "")
                if not location:
                    raise ValueError("Redirect response lacked a Location header.")
                next_url = urljoin(current_url, location)
                current_url = validate_public_url(next_url, resolve_dns=resolve_dns)
                continue

            if resp.status_code >= 400:
                raise RuntimeError(f"Target site returned HTTP {resp.status_code}.")

            ctype = (resp.headers.get("Content-Type") or "").lower()
            if ctype and not any(allowed in ctype for allowed in ("text/html", "text/plain", "application/xhtml")):
                raise ValueError(f"Unsupported content type: {ctype.split(';')[0]}")

            buf = bytearray()
            for chunk in resp.iter_content(chunk_size=16384):
                buf.extend(chunk)
                if len(buf) > MAX_RESPONSE_BYTES:
                    break
            raw_text = buf.decode(resp.encoding or "utf-8", errors="replace")
            extracted = extract_html_content(raw_text, current_url)
            return {
                "url": current_url,
                "status_code": resp.status_code,
                **extracted,
            }
        finally:
            resp.close()

    raise ValueError("Too many redirects while fetching target page.")


def summarize_page(
    url: str,
    *,
    ai_client: Any = None,
    model: Optional[str] = None,
    answer_fn: Optional[Callable] = None,
    resolve_dns: bool = True,
) -> Dict[str, Any]:
    page = fetch_page(url, resolve_dns=resolve_dns)
    text = page["text"]

    if ai_client is not None and answer_fn is not None and text:
        messages = [
            {
                "role": "system",
                "content": (
                    "Summarize the supplied webpage content clearly in 4–6 concise bullet points. "
                    "Only state facts present in the text and note any ambiguity or missing context."
                ),
            },
            {"role": "user", "content": f"Title: {page['title']}\nURL: {page['url']}\n\nContent:\n{text[:5000]}"},
        ]
        summary, verified = answer_fn(messages=messages, model=model, verification_context=page["title"])
        mode = "groq"
    else:
        # Clean extractive fallback (first ~3 sentences)
        sentences = re.split(r"(?<=[.!?])\s+", text)
        summary = " ".join(sentences[:3]).strip()[:600] or page["description"] or "Page fetched with no readable text."
        verified = False
        mode = "extractive"

    return {
        "url": page["url"],
        "title": page["title"],
        "description": page["description"],
        "summary": summary,
        "summary_mode": mode,
        "verified": verified,
        "links": page["links"][:8],
    }


def list_monitors(user_id: int) -> List[Dict[str, Any]]:
    rows = get_db().execute(
        "SELECT id, url, label, last_hash, last_title, last_checked_at, changed, created_at FROM web_monitors WHERE user_id = ? ORDER BY created_at DESC",
        (int(user_id),),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "url": r["url"],
            "label": r["label"],
            "last_hash": r["last_hash"],
            "last_title": r["last_title"],
            "last_checked_at": r["last_checked_at"],
            "changed": bool(r["changed"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def add_monitor(user_id: int, url: str, label: str = "", *, resolve_dns: bool = True) -> Dict[str, Any]:
    safe_url = validate_public_url(url, resolve_dns=resolve_dns)
    uid = int(user_id)
    conn = get_db()
    count = conn.execute("SELECT COUNT(*) FROM web_monitors WHERE user_id = ?", (uid,)).fetchone()[0]
    if count >= MAX_MONITORS_PER_USER:
        raise ValueError(f"Monitor limit reached ({MAX_MONITORS_PER_USER} sites).")
    clean_label = str(label or "").strip()[:100] or urlparse(safe_url).hostname or safe_url[:60]
    now = _utc_now()
    cursor = conn.execute(
        "INSERT INTO web_monitors (user_id, url, label, created_at) VALUES (?, ?, ?, ?)",
        (uid, safe_url, clean_label, now),
    )
    conn.commit()
    row = conn.execute("SELECT id, url, label, last_hash, last_title, last_checked_at, changed, created_at FROM web_monitors WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return {**dict(row), "changed": bool(row["changed"])}


def check_monitor(user_id: int, monitor_id: int, *, resolve_dns: bool = True) -> Optional[Dict[str, Any]]:
    uid = int(user_id)
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM web_monitors WHERE id = ? AND user_id = ?",
        (int(monitor_id), uid),
    ).fetchone()
    if row is None:
        return None
    page = fetch_page(row["url"], resolve_dns=resolve_dns)
    changed = bool(row["last_hash"] and row["last_hash"] != page["content_hash"])
    now = _utc_now()
    conn.execute(
        """
        UPDATE web_monitors
        SET last_hash = ?, last_title = ?, last_checked_at = ?, changed = ?
        WHERE id = ? AND user_id = ?
        """,
        (page["content_hash"], page["title"], now, int(changed), int(monitor_id), uid),
    )
    conn.commit()
    updated = conn.execute(
        "SELECT id, url, label, last_hash, last_title, last_checked_at, changed, created_at FROM web_monitors WHERE id = ?",
        (int(monitor_id),),
    ).fetchone()
    return {**dict(updated), "changed": bool(updated["changed"])}


def delete_monitor(user_id: int, monitor_id: int) -> bool:
    conn = get_db()
    cursor = conn.execute(
        "DELETE FROM web_monitors WHERE id = ? AND user_id = ?",
        (int(monitor_id), int(user_id)),
    )
    conn.commit()
    return cursor.rowcount > 0
