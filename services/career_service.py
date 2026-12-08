"""Career guidance service connecting free live job and internship APIs."""

from typing import Any, Dict, List

from config.api_config import APIConfig
from services.http_client import ExternalAPIError, fetch_json, run_providers, safe_str

INDIA_KEYWORDS = ("india", "bengaluru", "bangalore", "hyderabad", "pune", "mumbai", "delhi", "chennai", "noida", "gurgaon", "remote", "worldwide", "anywhere")


def _score_relevance(item: Dict[str, Any], prefer_india: bool) -> int:
    text = f"{item.get('title', '')} {item.get('location', '')} {item.get('tags', '')}".lower()
    score = 0
    if prefer_india and any(k in text for k in INDIA_KEYWORDS):
        score += 3
    if any(k in text for k in ("intern", "junior", "graduate", "fresher", "entry", "trainee", "student")):
        score += 2
    if item.get("remote"):
        score += 1
    return score


def _fetch_aidevboard(query: str, location: str, remote_only: bool, limit: int) -> List[Dict[str, Any]]:
    params: Dict[str, Any] = {"limit": max(5, min(limit, 20))}
    if query:
        params["q"] = query
    if location and location.lower() not in ("all", "global"):
        params["location"] = location
    if remote_only:
        params["workplace"] = "remote"
    headers = {}
    if APIConfig.AIDEVBOARD_API_KEY:
        headers["Authorization"] = f"Bearer {APIConfig.AIDEVBOARD_API_KEY}"

    data = fetch_json(
        APIConfig.AIDEVBOARD_JOBS_URL,
        provider="AI Dev Board",
        params=params,
        headers=headers,
        cache_ttl=APIConfig.TTL_CAREERS,
        expect_type=dict,
    )
    items = []
    for job in data.get("jobs", []):
        title = safe_str(job.get("title"), 160)
        url = safe_str(job.get("url") or job.get("apply_url"), 400)
        if not title or not url.startswith("https://"):
            continue
        tags = job.get("tags") or []
        items.append({
            "id": safe_str(job.get("id"), 80),
            "title": title,
            "company": safe_str(job.get("company") or job.get("company_name"), 120) or "Company",
            "location": safe_str(job.get("location"), 120) or ("Remote" if job.get("workplace") == "remote" else "See listing"),
            "remote": job.get("workplace") == "remote" or bool(job.get("global_remote")),
            "tags": [safe_str(t, 40) for t in tags[:5]] if isinstance(tags, list) else [],
            "published_at": safe_str(job.get("posted_at") or job.get("created_at"), 40),
            "url": url,
            "source": "AI Dev Jobs",
        })
    return items


def _fetch_arbeitnow(query: str, remote_only: bool, limit: int) -> List[Dict[str, Any]]:
    data = fetch_json(
        APIConfig.ARBEITNOW_JOBS_URL,
        provider="Arbeitnow",
        cache_ttl=APIConfig.TTL_CAREERS,
        expect_type=dict,
    )
    q = query.lower()
    items = []
    for job in data.get("data", []):
        title = safe_str(job.get("title"), 160)
        company = safe_str(job.get("company_name"), 120)
        tags = job.get("tags") or []
        loc = safe_str(job.get("location"), 120)
        is_remote = bool(job.get("remote"))
        if remote_only and not is_remote:
            continue
        haystack = f"{title} {company} {loc} {' '.join(tags)}".lower()
        if q and q not in haystack:
            continue
        url = safe_str(job.get("url"), 400)
        if not title or not url.startswith("https://"):
            continue
        items.append({
            "id": safe_str(job.get("slug"), 80),
            "title": title,
            "company": company or "Company",
            "location": loc or ("Remote" if is_remote else "See listing"),
            "remote": is_remote,
            "tags": [safe_str(t, 40) for t in tags[:5]],
            "published_at": safe_str(job.get("created_at"), 40),
            "url": url,
            "source": "Arbeitnow",
        })
        if len(items) >= limit:
            break
    return items


def _fetch_remoteok(query: str, limit: int) -> List[Dict[str, Any]]:
    data = fetch_json(
        APIConfig.REMOTEOK_JOBS_URL,
        provider="RemoteOK",
        timeout=APIConfig.SLOW_API_TIMEOUT,
        cache_ttl=APIConfig.TTL_CAREERS,
        expect_type=list,
    )
    q = query.lower()
    items = []
    for job in data:
        if not isinstance(job, dict) or not job.get("position"):
            continue
        title = safe_str(job.get("position"), 160)
        company = safe_str(job.get("company"), 120)
        tags = job.get("tags") or []
        loc = safe_str(job.get("location"), 120) or "Remote"
        haystack = f"{title} {company} {loc} {' '.join(tags)}".lower()
        if q and q not in haystack:
            continue
        url = safe_str(job.get("url") or job.get("apply_url"), 400)
        if not url.startswith("https://"):
            continue
        items.append({
            "id": safe_str(job.get("id"), 80),
            "title": title,
            "company": company or "Company",
            "location": loc,
            "remote": True,
            "tags": [safe_str(t, 40) for t in tags[:5]],
            "published_at": safe_str(job.get("date"), 40),
            "url": url,
            "source": "RemoteOK",
        })
        if len(items) >= limit:
            break
    return items


def _fetch_adzuna_india(query: str, location: str, limit: int) -> List[Dict[str, Any]]:
    if not (APIConfig.ADZUNA_APP_ID and APIConfig.ADZUNA_APP_KEY):
        return []
    params = {
        "app_id": APIConfig.ADZUNA_APP_ID,
        "app_key": APIConfig.ADZUNA_APP_KEY,
        "results_per_page": max(1, min(limit, 15)),
        "what": query or "software intern developer",
    }
    if location and location.lower() not in ("all", "global", "remote"):
        params["where"] = location
    data = fetch_json(
        APIConfig.ADZUNA_IN_JOBS_URL,
        provider="Adzuna India",
        params=params,
        cache_ttl=APIConfig.TTL_CAREERS,
        expect_type=dict,
    )
    items = []
    for job in data.get("results", []):
        title = safe_str(job.get("title"), 160)
        url = safe_str(job.get("redirect_url"), 400)
        if not title or not url.startswith("https://"):
            continue
        items.append({
            "id": safe_str(job.get("id"), 80),
            "title": title,
            "company": safe_str(job.get("company", {}).get("display_name"), 120) or "Employer",
            "location": safe_str(job.get("location", {}).get("display_name"), 120) or "India",
            "remote": "remote" in title.lower(),
            "tags": [safe_str(job.get("category", {}).get("label"), 40)] if job.get("category") else [],
            "published_at": safe_str(job.get("created"), 40),
            "url": url,
            "source": "Adzuna India",
        })
    return items


def search_jobs(query: str = "", location: str = "India", remote_only: bool = False, limit: int = 12) -> Dict[str, Any]:
    """Search verified free job and internship feeds, prioritizing Indian & remote student roles."""
    q = safe_str(query, 120)
    loc = safe_str(location, 80) or "India"
    prefer_india = "india" in loc.lower()

    fetchers = [
        ("Adzuna India", lambda: _fetch_adzuna_india(q, loc, limit)),
        ("AI Dev Jobs", lambda: _fetch_aidevboard(q, loc if not prefer_india else "", remote_only, limit)),
        ("Arbeitnow", lambda: _fetch_arbeitnow(q, remote_only, limit)),
        ("RemoteOK", lambda: _fetch_remoteok(q, limit)),
    ]

    results, providers_used, warnings = run_providers(fetchers, "Career Service")

    # Deduplicate by title+company and prioritize student/India/remote relevance
    seen = set()
    unique: List[Dict[str, Any]] = []
    for item in results:
        key = (item["title"].lower(), item["company"].lower())
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)

    unique.sort(key=lambda item: _score_relevance(item, prefer_india), reverse=True)

    return {
        "success": True,
        "query": q,
        "location": loc,
        "providers": providers_used,
        "india_keyed_feed_configured": bool(APIConfig.ADZUNA_APP_ID and APIConfig.ADZUNA_APP_KEY),
        "jobs": unique[:limit],
        "warnings": warnings,
    }
