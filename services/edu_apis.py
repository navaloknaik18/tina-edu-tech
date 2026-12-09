"""Educational public API connectors and intelligent context retriever for TINA AI."""

import logging
import re
import xml.etree.ElementTree as ET
from urllib.parse import quote

from services.api_connector import connector

logger = logging.getLogger(__name__)


def search_wikipedia(query, limit=2):
    """Search Wikipedia and return concise summaries with canonical URLs."""
    q = (query or "").strip()
    if not q:
        return []

    search_data = connector.fetch_json(
        "wikipedia",
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "list": "search",
            "srsearch": q,
            "srlimit": max(1, min(limit, 5)),
            "format": "json",
            "utf8": 1,
        },
        max_per_minute=40,
    )
    hits = search_data.get("query", {}).get("search", [])
    results = []

    for hit in hits[:limit]:
        title = hit.get("title", "").strip()
        if not title:
            continue
        encoded_title = quote(title.replace(" ", "_"), safe="")
        try:
            summary_data = connector.fetch_json(
                "wikipedia",
                f"https://en.wikipedia.org/api/rest_v1/page/summary/{encoded_title}",
                max_per_minute=40,
            )
            extract = (summary_data.get("extract") or "").strip()
            page_url = (
                summary_data.get("content_urls", {})
                .get("desktop", {})
                .get("page")
                or f"https://en.wikipedia.org/wiki/{encoded_title}"
            )
            if extract:
                results.append({
                    "provider": "Wikipedia",
                    "title": summary_data.get("title", title),
                    "summary": extract[:600],
                    "url": page_url,
                })
        except Exception:
            snippet = re.sub(r"<[^>]+>", "", hit.get("snippet", "")).strip()
            if snippet:
                results.append({
                    "provider": "Wikipedia",
                    "title": title,
                    "summary": snippet[:400],
                    "url": f"https://en.wikipedia.org/wiki/{encoded_title}",
                })

    return results


def search_openlibrary(query, limit=3):
    """Search Open Library for relevant textbooks and reference books."""
    q = (query or "").strip()
    if not q:
        return []

    data = connector.fetch_json(
        "openlibrary",
        "https://openlibrary.org/search.json",
        params={"q": q, "limit": max(1, min(limit, 5))},
        max_per_minute=30,
    )
    docs = data.get("docs", [])
    results = []
    for doc in docs[:limit]:
        title = doc.get("title")
        if not title:
            continue
        authors = ", ".join(doc.get("author_name", [])[:2]) or "Unknown author"
        year = doc.get("first_publish_year", "")
        key = doc.get("key", "")
        url = f"https://openlibrary.org{key}" if key else "https://openlibrary.org"
        year_str = f" ({year})" if year else ""
        results.append({
            "provider": "Open Library",
            "title": f"{title}{year_str}",
            "summary": f"Author(s): {authors}",
            "url": url,
        })
    return results


def search_arxiv(query, limit=2):
    """Search arXiv for academic research papers."""
    q = (query or "").strip()
    if not q:
        return []

    xml_text = connector.fetch_text(
        "arxiv",
        "https://export.arxiv.org/api/query",
        params={
            "search_query": f"all:{q}",
            "start": 0,
            "max_results": max(1, min(limit, 5)),
        },
        max_per_minute=15,
    )

    root = ET.fromstring(xml_text)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    results = []
    for entry in root.findall("atom:entry", ns)[:limit]:
        title = (entry.findtext("atom:title", "", ns) or "").replace("\n", " ").strip()
        summary = (entry.findtext("atom:summary", "", ns) or "").replace("\n", " ").strip()
        link = (entry.findtext("atom:id", "", ns) or "").strip()
        if title and link:
            results.append({
                "provider": "arXiv",
                "title": title,
                "summary": summary[:500],
                "url": link,
            })
    return results


def lookup_pubchem(compound_name):
    """Look up verified chemical properties on PubChem by compound name."""
    name = (compound_name or "").strip()
    if not name:
        return []

    encoded = quote(name, safe="")
    url = (
        f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{encoded}/"
        "property/MolecularFormula,MolecularWeight,IUPACName/JSON"
    )
    data = connector.fetch_json("pubchem", url, max_per_minute=30)
    props = data.get("PropertyTable", {}).get("Properties", [])
    if not props:
        return []

    item = props[0]
    cid = item.get("CID")
    formula = item.get("MolecularFormula", "N/A")
    weight = item.get("MolecularWeight", "N/A")
    iupac = item.get("IUPACName", "N/A")
    return [{
        "provider": "PubChem (NCBI)",
        "title": f"{name} (CID {cid})" if cid else name,
        "summary": f"Formula: {formula} | Molecular Weight: {weight} g/mol | IUPAC: {iupac}",
        "url": f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}" if cid else "https://pubchem.ncbi.nlm.nih.gov/",
    }]


def lookup_weather(location_name):
    """Look up current weather via Open-Meteo Geocoding + Forecast API."""
    loc = (location_name or "").strip()
    if not loc:
        return []

    geo = connector.fetch_json(
        "open_meteo",
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": loc, "count": 1, "language": "en", "format": "json"},
        max_per_minute=30,
    )
    places = geo.get("results", [])
    if not places:
        return []

    place = places[0]
    lat, lon = place["latitude"], place["longitude"]
    label = f"{place.get('name', loc)}, {place.get('country', '')}".strip(", ")

    forecast = connector.fetch_json(
        "open_meteo",
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,wind_speed_10m",
        },
        max_per_minute=30,
    )
    current = forecast.get("current", {})
    temp = current.get("temperature_2m", "N/A")
    humidity = current.get("relative_humidity_2m", "N/A")
    wind = current.get("wind_speed_10m", "N/A")

    return [{
        "provider": "Open-Meteo",
        "title": f"Current Weather in {label}",
        "summary": f"Temperature: {temp} °C | Humidity: {humidity}% | Wind: {wind} km/h",
        "url": "https://open-meteo.com/",
    }]


def lookup_dictionary(word):
    """Look up English word definition and usage via Free Dictionary API."""
    term = re.sub(r"[^a-zA-Z-]", "", (word or "").strip())
    if not term:
        return []

    url = f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote(term, safe='')}"
    data = connector.fetch_json("dictionary", url, max_per_minute=30)
    if not isinstance(data, list) or not data:
        return []

    entry = data[0]
    meanings = entry.get("meanings", [])
    defs = []
    for m in meanings[:2]:
        pos = m.get("partOfSpeech", "")
        for d in m.get("definitions", [])[:1]:
            defs.append(f"({pos}) {d.get('definition', '')}")
    if not defs:
        return []

    return [{
        "provider": "Free Dictionary",
        "title": entry.get("word", term),
        "summary": " | ".join(defs)[:500],
        "url": entry.get("sourceUrls", ["https://dictionaryapi.dev/"])[0],
    }]


def search_github_repos(query, limit=2):
    """Search GitHub public repositories for programming & project inspiration."""
    q = (query or "").strip()
    if not q:
        return []

    data = connector.fetch_json(
        "github_repos",
        "https://api.github.com/search/repositories",
        params={"q": q, "sort": "stars", "order": "desc", "per_page": max(1, min(limit, 5))},
        max_per_minute=8,
    )
    items = data.get("items", [])
    results = []
    for repo in items[:limit]:
        name = repo.get("full_name")
        url = repo.get("html_url")
        if not name or not url:
            continue
        desc = (repo.get("description") or "No description").strip()
        lang = repo.get("language") or "Various"
        stars = repo.get("stargazers_count", 0)
        results.append({
            "provider": "GitHub",
            "title": f"{name} ({lang}, {stars} stars)",
            "summary": desc[:300],
            "url": url,
        })
    return results


def search_space_news(query="", limit=2):
    """Fetch recent space & astronomy science articles from Spaceflight News API."""
    params = {"limit": max(1, min(limit, 5))}
    if (query or "").strip():
        params["search"] = query.strip()[:100]

    data = connector.fetch_json(
        "spaceflight_news",
        "https://api.spaceflightnewsapi.net/v4/articles/",
        params=params,
        max_per_minute=20,
    )
    articles = data.get("results", [])
    results = []
    for art in articles[:limit]:
        title = (art.get("title") or "").strip()
        url = (art.get("url") or "").strip()
        if not title or not url:
            continue
        summary = (art.get("summary") or "").strip()
        results.append({
            "provider": "Spaceflight News",
            "title": title,
            "summary": summary[:350],
            "url": url,
        })
    return results


def _extract_topic_query(question):
    """Reduce a conversational student question to a cleaner search phrase."""
    cleaned = re.sub(
        r"^(what is|what are|explain|define|tell me about|how does|who invented|recommend books on|books for)\s+",
        "",
        question.strip(),
        flags=re.IGNORECASE,
    )
    return cleaned.strip(" ?.!\"'")[:120]


def retrieve_educational_context(question):
    """
    Retrieve trustworthy external context for a student question with graceful fallback.
    Returns a list of source dicts: {provider, title, summary, url}.
    """
    q = (question or "").strip()
    if len(q) < 4:
        return []

    lower = q.lower()
    topic = _extract_topic_query(q) or q[:100]
    sources = []

    try:
        if any(kw in lower for kw in ("book", "textbook", "reading list", "author")):
            sources.extend(search_openlibrary(topic, limit=2))

        if any(kw in lower for kw in ("research paper", "arxiv", "paper on", "latest research", "deep learning", "transformer")):
            sources.extend(search_arxiv(topic, limit=2))

        chem_match = re.search(
            r"(?:formula|molecular weight|iupac|properties|structure)\s+(?:of|for)\s+([a-zA-Z0-9\s-]{2,40})",
            lower,
        )
        if chem_match:
            sources.extend(lookup_pubchem(chem_match.group(1).strip()))

        weather_match = re.search(r"weather\s+(?:in|at|for)\s+([a-zA-Z\s,]{2,40})", lower)
        if weather_match:
            sources.extend(lookup_weather(weather_match.group(1).strip()))

        dict_match = re.search(r"(?:meaning|definition|define)\s+(?:of\s+)?([a-zA-Z-]{2,30})\b", lower)
        if dict_match and not sources:
            sources.extend(lookup_dictionary(dict_match.group(1).strip()))

        if any(kw in lower for kw in ("open source", "github repo", "github project", "sample project")):
            sources.extend(search_github_repos(topic, limit=2))

        if any(kw in lower for kw in ("spaceflight", "nasa", "isro", "rocket launch", "space news")):
            sources.extend(search_space_news(topic, limit=2))

        if not sources and any(
            kw in lower
            for kw in ("what is", "explain", "define", "history of", "how does", "principle", "law of", "theorem", "algorithm")
        ):
            sources.extend(search_wikipedia(topic, limit=1))
    except Exception as exc:
        logger.warning("External educational context retrieval fell back gracefully: %s", exc)

    return sources[:4]
