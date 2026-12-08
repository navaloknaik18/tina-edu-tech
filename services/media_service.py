"""Educational images, scientific illustrations, and video retrieval service."""

import re
from typing import Any, Dict, List
from urllib.parse import quote

from config.api_config import APIConfig
from services.http_client import ExternalAPIError, fetch_json, run_providers, safe_str


def _strip_html(text: str) -> str:
    return safe_str(re.sub(r"<[^>]+>", " ", text or ""), 240)


def search_nasa_media(query: str, media_type: str = "all", limit: int = 6) -> List[Dict[str, Any]]:
    """Retrieve public-domain NASA images and videos with official metadata."""
    q = safe_str(query, 120)
    if not q:
        return []
    params: Dict[str, Any] = {"q": q, "page_size": max(1, min(limit, 8))}
    if media_type in ("image", "video"):
        params["media_type"] = media_type
    else:
        params["media_type"] = "image,video"

    data = fetch_json(
        APIConfig.NASA_IMAGES_SEARCH_URL,
        provider="NASA Image Library",
        params=params,
        cache_ttl=APIConfig.TTL_MEDIA,
        expect_type=dict,
    )
    items = []
    for entry in data.get("collection", {}).get("items", [])[:limit]:
        meta_list = entry.get("data") or []
        if not meta_list:
            continue
        meta = meta_list[0]
        nasa_id = safe_str(meta.get("nasa_id"), 80)
        kind = safe_str(meta.get("media_type"), 20) or "image"
        thumb = ""
        for link in entry.get("links") or []:
            href = safe_str(link.get("href"), 400)
            if href.startswith("https://") and link.get("rel") == "preview":
                thumb = href
                break
        if not nasa_id:
            continue
        items.append({
            "kind": kind,
            "title": safe_str(meta.get("title"), 180) or "NASA Educational Media",
            "description": safe_str(meta.get("description"), 280),
            "thumbnail": thumb,
            "url": f"https://images.nasa.gov/details/{quote(nasa_id)}",
            "license": "NASA Public Domain (check attribution guidelines)",
            "source": "NASA Image & Video Library",
        })
    return items


def search_wikimedia_illustrations(query: str, limit: int = 5) -> List[Dict[str, Any]]:
    """Retrieve openly licensed scientific illustrations and educational images from Wikimedia Commons."""
    q = safe_str(query, 120)
    if not q:
        return []
    data = fetch_json(
        APIConfig.WIKIMEDIA_COMMONS_URL,
        provider="Wikimedia Commons",
        params={
            "action": "query",
            "generator": "search",
            "gsrsearch": q,
            "gsrnamespace": 6,
            "gsrlimit": max(1, min(limit, 8)),
            "prop": "imageinfo",
            "iiprop": "url|extmetadata",
            "iiurlwidth": 640,
            "format": "json",
        },
        cache_ttl=APIConfig.TTL_MEDIA,
        expect_type=dict,
    )
    pages = (data.get("query") or {}).get("pages") or {}
    items = []
    for page in list(pages.values())[:limit]:
        info_list = page.get("imageinfo") or []
        if not info_list:
            continue
        info = info_list[0]
        thumb = safe_str(info.get("thumburl") or info.get("url"), 500)
        desc_url = safe_str(info.get("descriptionurl"), 500)
        if not thumb.startswith("https://") or not desc_url.startswith("https://"):
            continue
        ext = info.get("extmetadata") or {}
        lic = _strip_html((ext.get("LicenseShortName") or {}).get("value", "Open Wikimedia license"))
        artist = _strip_html((ext.get("Artist") or {}).get("value", "Wikimedia contributor"))
        title = safe_str(page.get("title", "").replace("File:", ""), 160)
        items.append({
            "kind": "image",
            "title": title or "Educational illustration",
            "description": f"Attribution: {artist}" if artist else "Wikimedia Commons educational media",
            "thumbnail": thumb,
            "url": desc_url,
            "license": lic or "Check Wikimedia Commons file page",
            "source": "Wikimedia Commons",
        })
    return items


def search_pexels_images(query: str, limit: int = 4) -> List[Dict[str, Any]]:
    """Retrieve stock photography via Pexels when PEXELS_API_KEY is configured."""
    if not APIConfig.PEXELS_API_KEY:
        return []
    data = fetch_json(
        APIConfig.PEXELS_SEARCH_URL,
        provider="Pexels",
        params={"query": safe_str(query, 100), "per_page": max(1, min(limit, 8))},
        headers={"Authorization": APIConfig.PEXELS_API_KEY},
        cache_ttl=APIConfig.TTL_MEDIA,
        expect_type=dict,
    )
    items = []
    for photo in data.get("photos", [])[:limit]:
        thumb = safe_str((photo.get("src") or {}).get("medium"), 400)
        url = safe_str(photo.get("url"), 400)
        if not thumb.startswith("https://") or not url.startswith("https://"):
            continue
        items.append({
            "kind": "image",
            "title": safe_str(photo.get("alt"), 160) or "Pexels educational photo",
            "description": f"Photographer: {safe_str(photo.get('photographer'), 80)}",
            "thumbnail": thumb,
            "url": url,
            "license": "Pexels License (free with attribution)",
            "source": "Pexels",
        })
    return items


def equation_svg_url(latex: str) -> str:
    """Return a CodeCogs SVG URL for rendering a LaTeX math/physics formula."""
    clean_latex = safe_str(latex, 240)
    if not clean_latex:
        return ""
    return f"{APIConfig.CODECOGS_SVG_URL}?{quote(clean_latex)}"


def search_educational_media(query: str, media_type: str = "all", limit: int = 8) -> Dict[str, Any]:
    """Retrieve existing educational images, scientific illustrations, and videos (no AI fabrication)."""
    q = safe_str(query, 120)
    if not q:
        raise ExternalAPIError("Enter a topic to search educational images or videos.", status_code=400, provider="Media")

    mtype = safe_str(media_type, 20).lower() or "all"
    fetchers = [("NASA Image & Video Library", lambda: search_nasa_media(q, media_type=mtype, limit=min(limit, 5)))]
    if mtype in ("all", "image"):
        fetchers.append(("Wikimedia Commons", lambda: search_wikimedia_illustrations(q, limit=min(limit, 5))))
        fetchers.append(("Pexels", lambda: search_pexels_images(q, limit=3)))

    items, providers, warnings = run_providers(fetchers, "Media Service")

    return {
        "success": True,
        "query": q,
        "media_type": mtype,
        "retrieval_only": True,
        "providers": providers,
        "items": items[:limit],
        "warnings": warnings,
    }
