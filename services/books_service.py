"""Books and research papers discovery service (Open Library, arXiv, OpenAlex, Crossref)."""

from typing import Any, Dict, List
from urllib.parse import quote
import xml.etree.ElementTree as ET

from config.api_config import APIConfig
from services.http_client import ExternalAPIError, fetch_json, fetch_text, run_providers, safe_str

ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}


def _search_open_library(query: str, limit: int) -> List[Dict[str, Any]]:
    data = fetch_json(
        APIConfig.OPEN_LIBRARY_SEARCH_URL,
        provider="Open Library",
        params={"q": query, "limit": max(1, min(limit, 8))},
        timeout=APIConfig.SLOW_API_TIMEOUT,
        cache_ttl=APIConfig.TTL_BOOKS,
        expect_type=dict,
    )
    items = []
    for doc in data.get("docs", [])[:limit]:
        title = safe_str(doc.get("title"), 180)
        key = safe_str(doc.get("key"), 120)
        if not title or not key:
            continue
        authors = ", ".join(safe_str(a, 60) for a in (doc.get("author_name") or [])[:3])
        year = doc.get("first_publish_year")
        cover_id = doc.get("cover_i")
        items.append({
            "kind": "book",
            "title": title,
            "authors": authors or "Unknown author",
            "year": str(year) if year else "",
            "summary": f"Subjects: {', '.join((doc.get('subject') or [])[:4])}" if doc.get("subject") else "Open Library catalog entry.",
            "cover_url": f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg" if cover_id else "",
            "url": f"https://openlibrary.org{key}",
            "source": "Open Library",
        })
    return items


def _search_arxiv(query: str, limit: int) -> List[Dict[str, Any]]:
    xml_text = fetch_text(
        APIConfig.ARXIV_API_URL,
        provider="arXiv",
        params={"search_query": f"all:{query}", "start": 0, "max_results": max(1, min(limit, 6))},
        timeout=APIConfig.SLOW_API_TIMEOUT,
        cache_ttl=APIConfig.TTL_BOOKS,
    )
    if "<!DOCTYPE" in xml_text[:500] or "<!ENTITY" in xml_text[:500]:
        raise ExternalAPIError("Unexpected XML DTD in arXiv response.", status_code=502, provider="arXiv")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ExternalAPIError("arXiv returned invalid XML.", status_code=502, provider="arXiv") from exc

    items = []
    for entry in root.findall("atom:entry", ATOM_NS)[:limit]:
        title = safe_str(entry.findtext("atom:title", default="", namespaces=ATOM_NS), 200)
        summary = safe_str(entry.findtext("atom:summary", default="", namespaces=ATOM_NS), 360)
        link = safe_str(entry.findtext("atom:id", default="", namespaces=ATOM_NS), 300)
        published = safe_str(entry.findtext("atom:published", default="", namespaces=ATOM_NS), 20)[:10]
        authors = [
            safe_str(a.findtext("atom:name", default="", namespaces=ATOM_NS), 60)
            for a in entry.findall("atom:author", ATOM_NS)[:3]
        ]
        if not title or not link.startswith("http"):
            continue
        if link.startswith("http://"):
            link = "https://" + link[len("http://"):]
        items.append({
            "kind": "paper",
            "title": title,
            "authors": ", ".join(a for a in authors if a) or "arXiv authors",
            "year": published[:4],
            "summary": summary,
            "cover_url": "",
            "url": link,
            "source": "arXiv",
        })
    return items


def _search_openalex(query: str, limit: int) -> List[Dict[str, Any]]:
    data = fetch_json(
        APIConfig.OPENALEX_WORKS_URL,
        provider="OpenAlex",
        params={"search": query, "per-page": max(1, min(limit, 6))},
        cache_ttl=APIConfig.TTL_BOOKS,
        expect_type=dict,
    )
    items = []
    for work in data.get("results", [])[:limit]:
        title = safe_str(work.get("title"), 200)
        oa_url = safe_str((work.get("open_access") or {}).get("oa_url"), 400)
        landing = safe_str(work.get("doi") or work.get("id"), 400)
        target_url = oa_url if oa_url.startswith("https://") else landing
        if not title or not target_url.startswith("https://"):
            continue
        authors = ", ".join(
            safe_str((a.get("author") or {}).get("display_name"), 60)
            for a in (work.get("authorships") or [])[:3]
            if (a.get("author") or {}).get("display_name")
        )
        year = work.get("publication_year")
        citations = work.get("cited_by_count", 0)
        items.append({
            "kind": "paper",
            "title": title,
            "authors": authors or "Academic authors",
            "year": str(year) if year else "",
            "summary": f"Cited by {citations} works · {'Open Access' if oa_url else 'Academic index'}",
            "cover_url": "",
            "url": target_url,
            "source": "OpenAlex",
        })
    return items


def _search_crossref(query: str, limit: int) -> List[Dict[str, Any]]:
    data = fetch_json(
        APIConfig.CROSSREF_WORKS_URL,
        provider="Crossref",
        params={"query": query, "rows": max(1, min(limit, 5))},
        timeout=APIConfig.SLOW_API_TIMEOUT,
        cache_ttl=APIConfig.TTL_BOOKS,
        expect_type=dict,
    )
    items = []
    for work in data.get("message", {}).get("items", [])[:limit]:
        titles = work.get("title") or []
        title = safe_str(titles[0], 200) if titles else ""
        url = safe_str(work.get("URL"), 400)
        if not title or not url.startswith("https://"):
            continue
        authors = ", ".join(
            safe_str(f"{a.get('given', '')} {a.get('family', '')}".strip(), 60)
            for a in (work.get("author") or [])[:3]
        )
        items.append({
            "kind": "reference",
            "title": title,
            "authors": authors or safe_str(work.get("publisher"), 80) or "Academic publisher",
            "year": "",
            "summary": f"Type: {safe_str(work.get('type'), 40)} · DOI: {safe_str(work.get('DOI'), 80)}",
            "cover_url": "",
            "url": url,
            "source": "Crossref",
        })
    return items


def search_books_and_papers(query: str, kind: str = "all", limit: int = 8) -> Dict[str, Any]:
    """Search books, research papers, and scholarly references."""
    q = safe_str(query, 180)
    if not q:
        raise ExternalAPIError("Provide a book title, author, or research topic.", status_code=400, provider="Books & Research")

    k = safe_str(kind, 20).lower() or "all"

    fetchers = []
    if k in ("all", "books", "book"):
        fetchers.append(("Open Library", lambda: _search_open_library(q, min(limit, 5))))
    if k in ("all", "papers", "paper", "research"):
        fetchers.extend([
            ("arXiv", lambda: _search_arxiv(q, min(limit, 4))),
            ("OpenAlex", lambda: _search_openalex(q, min(limit, 4))),
            ("Crossref", lambda: _search_crossref(q, min(limit, 3))),
        ])

    items, providers, warnings = run_providers(fetchers, "Books & Research")

    return {
        "success": True,
        "query": q,
        "kind": k,
        "providers": providers,
        "items": items[:limit],
        "warnings": warnings,
    }
