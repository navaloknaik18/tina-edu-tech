"""Programming lab service integrating official docs, Q&A, code repositories, and contests."""

from datetime import datetime, timezone
from typing import Any, Dict, List

from config.api_config import APIConfig
from services.http_client import ExternalAPIError, fetch_json, safe_str


def search_mdn_docs(query: str, limit: int = 4) -> List[Dict[str, Any]]:
    """Search MDN Web Docs for HTML, CSS, JavaScript, and Web API documentation."""
    q = safe_str(query, 120)
    if not q:
        return []
    data = fetch_json(
        APIConfig.MDN_SEARCH_URL,
        provider="MDN Web Docs",
        params={"q": q, "locale": "en-US"},
        cache_ttl=APIConfig.TTL_PROGRAMMING,
        expect_type=dict,
    )
    items = []
    for doc in data.get("documents", [])[:limit]:
        slug = safe_str(doc.get("mdn_url"), 300)
        if not slug.startswith("/"):
            continue
        items.append({
            "title": safe_str(doc.get("title"), 160),
            "summary": safe_str(doc.get("summary"), 360),
            "url": f"https://developer.mozilla.org{slug}",
            "source": "MDN Web Docs",
            "kind": "documentation",
        })
    return items


def search_stackoverflow(query: str, language: str = "", limit: int = 4) -> List[Dict[str, Any]]:
    """Search Stack Overflow answered questions for programming examples and troubleshooting."""
    q = safe_str(query, 120)
    if not q:
        return []
    params: Dict[str, Any] = {
        "order": "desc",
        "sort": "relevance",
        "q": q,
        "accepted": "True",
        "site": "stackoverflow",
        "pagesize": max(1, min(limit, 8)),
    }
    if language and language.lower() != "all":
        params["tagged"] = language.lower().replace("c++", "c++").replace("html/css", "html")
    if APIConfig.STACKEXCHANGE_API_KEY:
        params["key"] = APIConfig.STACKEXCHANGE_API_KEY

    data = fetch_json(
        APIConfig.STACKEXCHANGE_SEARCH_URL,
        provider="Stack Overflow",
        params=params,
        cache_ttl=APIConfig.TTL_PROGRAMMING,
        expect_type=dict,
    )
    items = []
    for row in data.get("items", [])[:limit]:
        link = safe_str(row.get("link"), 400)
        if not link.startswith("https://"):
            continue
        tags = [safe_str(t, 30) for t in (row.get("tags") or [])[:4]]
        items.append({
            "title": safe_str(row.get("title"), 180),
            "summary": f"Score: {row.get('score', 0)} · Tags: {', '.join(tags)}" if tags else f"Score: {row.get('score', 0)}",
            "url": link,
            "source": "Stack Overflow",
            "kind": "q_and_a",
        })
    return items


def search_github_examples(query: str, language: str = "", limit: int = 4) -> List[Dict[str, Any]]:
    """Search GitHub public repositories for tutorials and code examples."""
    q = safe_str(query, 100)
    if not q:
        return []
    full_q = f"{q} language:{language}" if language and language.lower() not in ("all", "html/css") else q
    headers = {"Accept": "application/vnd.github+json"}
    if APIConfig.GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {APIConfig.GITHUB_TOKEN}"

    data = fetch_json(
        APIConfig.GITHUB_REPO_SEARCH_URL,
        provider="GitHub",
        params={"q": full_q, "sort": "stars", "order": "desc", "per_page": max(1, min(limit, 6))},
        headers=headers,
        cache_ttl=APIConfig.TTL_PROGRAMMING,
        expect_type=dict,
    )
    items = []
    for repo in data.get("items", [])[:limit]:
        html_url = safe_str(repo.get("html_url"), 400)
        if not html_url.startswith("https://"):
            continue
        stars = repo.get("stargazers_count", 0)
        lang = safe_str(repo.get("language"), 40)
        desc = safe_str(repo.get("description"), 260) or "Open-source repository"
        items.append({
            "title": safe_str(repo.get("full_name"), 140),
            "summary": f"{desc} ({lang + ' · ' if lang else ''}{stars} stars)",
            "url": html_url,
            "source": "GitHub",
            "kind": "repository",
        })
    return items


def search_cdnjs_libraries(query: str, limit: int = 3) -> List[Dict[str, Any]]:
    """Search CDNJS for frontend JavaScript/CSS library metadata."""
    q = safe_str(query, 80)
    if not q:
        return []
    data = fetch_json(
        APIConfig.CDNJS_LIBRARIES_URL,
        provider="CDNJS",
        params={"search": q, "fields": "description,homepage", "limit": max(1, min(limit, 5))},
        cache_ttl=APIConfig.TTL_PROGRAMMING,
        expect_type=dict,
    )
    items = []
    for lib in data.get("results", [])[:limit]:
        name = safe_str(lib.get("name"), 80)
        latest = safe_str(lib.get("latest"), 300)
        homepage = safe_str(lib.get("homepage"), 300)
        target_url = homepage if homepage.startswith("https://") else latest
        if not name or not target_url.startswith("https://"):
            continue
        items.append({
            "title": f"{name} (CDNJS)",
            "summary": safe_str(lib.get("description"), 260) or "Frontend library hosted on CDNJS.",
            "url": target_url,
            "source": "CDNJS",
            "kind": "library",
        })
    return items


def get_upcoming_contests(limit: int = 5) -> List[Dict[str, Any]]:
    """Retrieve upcoming competitive coding contests from Codeforces."""
    data = fetch_json(
        APIConfig.CODEFORCES_CONTESTS_URL,
        provider="Codeforces",
        params={"gym": "false"},
        cache_ttl=APIConfig.TTL_PROGRAMMING,
        expect_type=dict,
    )
    if data.get("status") != "OK":
        return []
    upcoming = [c for c in data.get("result", []) if c.get("phase") == "BEFORE"]
    upcoming.sort(key=lambda c: c.get("startTimeSeconds") or 0)
    items = []
    for contest in upcoming[:limit]:
        cid = contest.get("id")
        start_ts = contest.get("startTimeSeconds")
        start_iso = (
            datetime.fromtimestamp(start_ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            if isinstance(start_ts, (int, float))
            else "Upcoming"
        )
        items.append({
            "id": cid,
            "title": safe_str(contest.get("name"), 180),
            "start_time": start_iso,
            "duration_minutes": round((contest.get("durationSeconds") or 0) / 60),
            "url": f"https://codeforces.com/contests/{cid}" if cid else "https://codeforces.com/contests",
            "source": "Codeforces",
        })
    return items


def search_programming_resources(query: str, language: str = "", include_contests: bool = True) -> Dict[str, Any]:
    """Search programming docs, examples, Q&A, and contests with safe error handling."""
    q = safe_str(query, 120)
    lang = safe_str(language, 40)
    if not q and not include_contests:
        raise ExternalAPIError("Provide a programming topic or language to search.", status_code=400, provider="Programming")

    resources: List[Dict[str, Any]] = []
    warnings: List[str] = []

    if q:
        if lang.lower() in ("", "all", "javascript", "html/css", "html", "css", "web"):
            try:
                resources.extend(search_mdn_docs(q, limit=3))
            except ExternalAPIError as exc:
                warnings.append(exc.message)

        try:
            resources.extend(search_stackoverflow(q, language=lang, limit=3))
        except ExternalAPIError as exc:
            warnings.append(exc.message)

        try:
            resources.extend(search_github_examples(q, language=lang, limit=3))
        except ExternalAPIError as exc:
            warnings.append(exc.message)

        if lang.lower() in ("javascript", "html/css"):
            try:
                resources.extend(search_cdnjs_libraries(q, limit=2))
            except ExternalAPIError:
                pass

    contests: List[Dict[str, Any]] = []
    if include_contests:
        try:
            contests = get_upcoming_contests(limit=4)
        except ExternalAPIError as exc:
            warnings.append(exc.message)

    return {
        "success": True,
        "query": q,
        "language": lang or "All",
        "resources": resources,
        "contests": contests,
        "warnings": warnings,
    }
