"""News and technology updates service aggregating verified public feeds."""

from typing import Any, Dict, List

from config.api_config import APIConfig
from services.http_client import ExternalAPIError, fetch_json, run_providers, safe_str


def _fetch_hackernews(query: str, limit: int) -> List[Dict[str, Any]]:
    params: Dict[str, Any] = {
        "tags": "story",
        "hitsPerPage": max(1, min(limit, 10)),
    }
    if query:
        params["query"] = query
    else:
        params["query"] = "AI OR science OR programming OR technology"

    data = fetch_json(
        APIConfig.HN_ALGOLIA_URL,
        provider="Hacker News",
        params=params,
        cache_ttl=APIConfig.TTL_NEWS,
        expect_type=dict,
    )
    items = []
    for hit in data.get("hits", []):
        title = safe_str(hit.get("title"), 200)
        url = safe_str(hit.get("url"), 400) or (
            f"https://news.ycombinator.com/item?id={hit.get('objectID')}" if hit.get("objectID") else ""
        )
        if not title or not url.startswith("https://"):
            continue
        items.append({
            "title": title,
            "summary": f"Discussion ({hit.get('points', 0)} points, {hit.get('num_comments', 0)} comments)",
            "published_at": safe_str(hit.get("created_at"), 40),
            "url": url,
            "source": "Hacker News",
            "category": "Technology & AI",
        })
    return items[:limit]


def _fetch_devto(query: str, limit: int) -> List[Dict[str, Any]]:
    params: Dict[str, Any] = {"per_page": max(1, min(limit, 10))}
    if query:
        # Dev.to tag parameter works cleanly for single-word topics
        tag = query.lower().split()[0].strip("#")
        if tag.isalnum():
            params["tag"] = tag
    else:
        params["tag"] = "ai"

    data = fetch_json(
        APIConfig.DEVTO_ARTICLES_URL,
        provider="Dev.to",
        params=params,
        cache_ttl=APIConfig.TTL_NEWS,
        expect_type=list,
    )
    items = []
    for article in data:
        title = safe_str(article.get("title"), 200)
        url = safe_str(article.get("url"), 400)
        if not title or not url.startswith("https://"):
            continue
        items.append({
            "title": title,
            "summary": safe_str(article.get("description"), 280),
            "published_at": safe_str(article.get("published_at"), 40),
            "url": url,
            "source": "Dev.to",
            "category": "Programming & AI",
        })
    return items[:limit]


def _fetch_spaceflight_news(query: str, limit: int) -> List[Dict[str, Any]]:
    params: Dict[str, Any] = {"limit": max(1, min(limit, 8))}
    if query:
        params["search"] = query

    data = fetch_json(
        APIConfig.SPACEFLIGHT_NEWS_URL,
        provider="Spaceflight News",
        params=params,
        cache_ttl=APIConfig.TTL_NEWS,
        expect_type=dict,
    )
    items = []
    for article in data.get("results", []):
        title = safe_str(article.get("title"), 200)
        url = safe_str(article.get("url"), 400)
        if not title or not url.startswith("https://"):
            continue
        items.append({
            "title": title,
            "summary": safe_str(article.get("summary"), 280),
            "published_at": safe_str(article.get("published_at"), 40),
            "url": url,
            "source": safe_str(article.get("news_site"), 80) or "Spaceflight News",
            "category": "Science & Space",
        })
    return items[:limit]


def _fetch_gnews(query: str, limit: int) -> List[Dict[str, Any]]:
    if not APIConfig.GNEWS_API_KEY:
        return []
    data = fetch_json(
        APIConfig.GNEWS_SEARCH_URL,
        provider="GNews",
        params={
            "q": query or "technology education AI",
            "lang": "en",
            "country": "in",
            "max": max(1, min(limit, 10)),
            "apikey": APIConfig.GNEWS_API_KEY,
        },
        cache_ttl=APIConfig.TTL_NEWS,
        expect_type=dict,
    )
    items = []
    for article in data.get("articles", []):
        title = safe_str(article.get("title"), 200)
        url = safe_str(article.get("url"), 400)
        if not title or not url.startswith("https://"):
            continue
        items.append({
            "title": title,
            "summary": safe_str(article.get("description"), 280),
            "published_at": safe_str(article.get("publishedAt"), 40),
            "url": url,
            "source": safe_str(article.get("source", {}).get("name"), 80) or "GNews",
            "category": "Education & Tech (India)",
        })
    return items[:limit]


def get_news_updates(query: str = "", category: str = "all", limit: int = 10) -> Dict[str, Any]:
    """Fetch technology, AI, science, and education news with publication dates and links."""
    q = safe_str(query, 120)
    cat = safe_str(category, 40).lower() or "all"

    sources = []
    if cat in ("all", "tech", "ai", "technology"):
        sources.extend([
            ("Hacker News", lambda: _fetch_hackernews(q, min(limit, 5))),
            ("Dev.to", lambda: _fetch_devto(q, min(limit, 4))),
        ])
    if cat in ("all", "science", "space", "research", "engineering"):
        sources.append(("Spaceflight News", lambda: _fetch_spaceflight_news(q, min(limit, 4))))
    if cat in ("all", "education", "india", "tech"):
        sources.append(("GNews", lambda: _fetch_gnews(q, min(limit, 4))))

    articles, providers, warnings = run_providers(sources, "News Service")

    # Sort newest first when ISO dates exist
    articles.sort(key=lambda item: item.get("published_at", ""), reverse=True)

    return {
        "success": True,
        "query": q,
        "category": cat,
        "providers": providers,
        "articles": articles[:limit],
        "warnings": warnings,
    }
