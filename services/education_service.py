"""Academic learning service across Mathematics, Physics, Chemistry, Biology, CS, and Engineering."""

import re
from typing import Any, Dict, List
from urllib.parse import quote

from config.api_config import APIConfig
from services.http_client import ExternalAPIError, fetch_json, fetch_text, safe_str

VALID_MATH_OPS = {"simplify", "factor", "derive", "integrate", "zeroes", "tangent", "area", "cos", "sin", "tan", "abs", "log"}
SUBJECTS = {
    "mathematics": "Mathematics",
    "physics": "Physics",
    "chemistry": "Chemistry",
    "biology": "Biology",
    "computer_science": "Computer Science",
    "programming": "Programming",
    "engineering": "Engineering",
}


def search_wikipedia(query: str, limit: int = 4) -> List[Dict[str, Any]]:
    """Search Wikipedia for academic topic summaries and verified reference links."""
    q = safe_str(query, 160)
    if not q:
        return []
    data = fetch_json(
        APIConfig.WIKIPEDIA_ACTION_API,
        provider="Wikipedia",
        params={
            "action": "query",
            "list": "search",
            "srsearch": q,
            "srlimit": max(1, min(limit, 8)),
            "format": "json",
            "utf8": 1,
        },
        cache_ttl=APIConfig.TTL_EDUCATION,
        expect_type=dict,
    )
    items = []
    for entry in data.get("query", {}).get("search", [])[:limit]:
        title = safe_str(entry.get("title"), 180)
        if not title:
            continue
        snippet = re.sub(r"<[^>]+>", "", str(entry.get("snippet", "")))
        page_url = f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"
        items.append({
            "title": title,
            "summary": safe_str(snippet, 420),
            "url": page_url,
            "source": "Wikipedia",
        })
    if items:
        # Enrich the top result with the concise REST summary when available.
        top_slug = quote(items[0]["title"].replace(" ", "_"))
        try:
            summary_data = fetch_json(
                f"{APIConfig.WIKIPEDIA_REST_SUMMARY}/{top_slug}",
                provider="Wikipedia REST",
                cache_ttl=APIConfig.TTL_EDUCATION,
                expect_type=dict,
            )
            extract = safe_str(summary_data.get("extract"), 600)
            if extract:
                items[0]["summary"] = extract
            desktop_url = summary_data.get("content_urls", {}).get("desktop", {}).get("page")
            if desktop_url:
                items[0]["url"] = desktop_url
        except ExternalAPIError:
            pass
    return items


def evaluate_math(expression: str, operation: str = "simplify") -> Dict[str, Any]:
    """Evaluate numerical or symbolic math expressions via Newton and MathJS APIs."""
    expr = safe_str(expression, 200)
    if not expr:
        raise ExternalAPIError("Provide a mathematical expression.", status_code=400, provider="Math")

    op = safe_str(operation, 24).lower() or "simplify"
    if op not in VALID_MATH_OPS:
        op = "simplify"

    results: Dict[str, Any] = {"expression": expr, "operation": op, "sources": []}
    errors: List[str] = []

    try:
        newton_data = fetch_json(
            f"{APIConfig.NEWTON_MATH_URL}/{op}/{quote(expr, safe='')}",
            provider="Newton Math",
            cache_ttl=APIConfig.TTL_EDUCATION,
            expect_type=dict,
        )
        if newton_data.get("result") is not None:
            results["symbolic_result"] = safe_str(newton_data.get("result"), 300)
            results["sources"].append({"title": "Newton Symbolic Math API", "url": "https://newton.vercel.app"})
    except ExternalAPIError as exc:
        errors.append(exc.message)

    if op == "simplify":
        try:
            numeric = fetch_text(
                APIConfig.MATHJS_URL,
                provider="MathJS",
                params={"expr": expr},
                cache_ttl=APIConfig.TTL_EDUCATION,
            ).strip()
            if numeric and not numeric.lower().startswith("error"):
                results["numeric_result"] = safe_str(numeric, 200)
                results["sources"].append({"title": "MathJS API", "url": "https://api.mathjs.org/"})
        except ExternalAPIError as exc:
            errors.append(exc.message)

    if "symbolic_result" not in results and "numeric_result" not in results:
        raise ExternalAPIError(errors[0] if errors else "Could not evaluate math expression.", status_code=502, provider="Math")

    return {"success": True, **results}


def lookup_dictionary(word: str) -> Dict[str, Any]:
    """Fetch academic term definitions, phonetics, and examples from Free Dictionary API."""
    clean_word = safe_str(word, 80)
    if not clean_word or not re.fullmatch(r"[A-Za-z][A-Za-z\- ]{0,78}", clean_word):
        return {"found": False, "items": []}

    term = clean_word.split()[0]
    try:
        payload = fetch_json(
            f"{APIConfig.FREE_DICTIONARY_URL}/{quote(term)}",
            provider="Free Dictionary",
            cache_ttl=APIConfig.TTL_EDUCATION,
            expect_type=list,
        )
    except ExternalAPIError:
        return {"found": False, "items": []}

    items = []
    for entry in payload[:2]:
        meanings = []
        for meaning in entry.get("meanings", [])[:3]:
            defs = [safe_str(d.get("definition"), 260) for d in meaning.get("definitions", [])[:2] if d.get("definition")]
            if defs:
                meanings.append({
                    "part_of_speech": safe_str(meaning.get("partOfSpeech"), 40),
                    "definitions": defs,
                })
        if meanings:
            items.append({
                "word": safe_str(entry.get("word"), 80),
                "phonetic": safe_str(entry.get("phonetic"), 80),
                "meanings": meanings,
                "url": f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote(term)}",
                "source": "Free Dictionary API",
            })
    return {"found": bool(items), "items": items}


def lookup_chemistry(compound_name: str) -> List[Dict[str, Any]]:
    """Retrieve verified chemical compound properties from NIH PubChem PUG REST."""
    name = safe_str(compound_name, 100)
    if not name:
        return []
    url = f"{APIConfig.PUBCHEM_PUG_URL}/{quote(name)}/property/MolecularFormula,MolecularWeight,IUPACName/JSON"
    data = fetch_json(url, provider="PubChem", cache_ttl=APIConfig.TTL_EDUCATION, expect_type=dict)
    props = data.get("PropertyTable", {}).get("Properties", [])
    items = []
    for prop in props[:3]:
        cid = prop.get("CID")
        items.append({
            "cid": cid,
            "name": name,
            "formula": safe_str(prop.get("MolecularFormula"), 80),
            "molecular_weight": safe_str(prop.get("MolecularWeight"), 40),
            "iupac_name": safe_str(prop.get("IUPACName"), 200),
            "url": f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}" if cid else "https://pubchem.ncbi.nlm.nih.gov/",
            "source": "PubChem (NIH)",
        })
    return items


def search_biology(query: str, limit: int = 4) -> List[Dict[str, Any]]:
    """Search biological species and taxonomy via GBIF and iNaturalist."""
    q = safe_str(query, 120)
    if not q:
        return []
    items: List[Dict[str, Any]] = []
    try:
        gbif = fetch_json(
            APIConfig.GBIF_SPECIES_URL,
            provider="GBIF",
            params={"q": q, "limit": max(1, min(limit, 6))},
            cache_ttl=APIConfig.TTL_EDUCATION,
            expect_type=dict,
        )
        for sp in gbif.get("results", [])[:limit]:
            key = sp.get("key")
            sci = safe_str(sp.get("scientificName") or sp.get("canonicalName"), 160)
            if not sci:
                continue
            taxonomy = " · ".join(
                p for p in [sp.get("kingdom"), sp.get("phylum"), sp.get("class"), sp.get("family")] if p
            )
            items.append({
                "title": sci,
                "common_name": safe_str(sp.get("vernacularName"), 120),
                "taxonomy": safe_str(taxonomy, 180),
                "rank": safe_str(sp.get("rank"), 40),
                "url": f"https://www.gbif.org/species/{key}" if key else "https://www.gbif.org/",
                "source": "GBIF",
            })
    except ExternalAPIError:
        pass

    if len(items) < limit:
        try:
            inat = fetch_json(
                APIConfig.INATURALIST_TAXA_URL,
                provider="iNaturalist",
                params={"q": q, "per_page": max(1, limit - len(items))},
                timeout=APIConfig.SLOW_API_TIMEOUT,
                cache_ttl=APIConfig.TTL_EDUCATION,
                expect_type=dict,
            )
            for taxon in inat.get("results", [])[: limit - len(items)]:
                tid = taxon.get("id")
                name = safe_str(taxon.get("name"), 160)
                if not name:
                    continue
                items.append({
                    "title": name,
                    "common_name": safe_str(taxon.get("preferred_common_name"), 120),
                    "taxonomy": safe_str(taxon.get("iconic_taxon_name"), 120),
                    "rank": safe_str(taxon.get("rank"), 40),
                    "url": f"https://www.inaturalist.org/taxa/{tid}" if tid else "https://www.inaturalist.org/",
                    "source": "iNaturalist",
                })
        except ExternalAPIError:
            pass
    return items


def get_isro_missions(query: str = "", limit: int = 6) -> List[Dict[str, Any]]:
    """Retrieve Indian space engineering spacecraft missions from ISRO API."""
    data = fetch_json(
        APIConfig.ISRO_SPACECRAFTS_URL,
        provider="ISRO API",
        cache_ttl=APIConfig.TTL_EDUCATION,
        expect_type=dict,
    )
    crafts = data.get("spacecrafts", [])
    q = safe_str(query, 80).lower()
    items = []
    for craft in crafts:
        name = safe_str(craft.get("name"), 140)
        if not name:
            continue
        if q and q not in name.lower():
            continue
        items.append({
            "id": craft.get("id"),
            "title": name,
            "summary": f"ISRO spacecraft mission ({name})",
            "url": "https://www.isro.gov.in/",
            "source": "ISRO Spacecrafts API",
        })
        if len(items) >= limit:
            break
    return items


def search_academic_resources(query: str, subject: str = "all", limit: int = 5) -> Dict[str, Any]:
    """Search academic resources across subjects with verified links and graceful fallback."""
    q = safe_str(query, 180)
    if not q:
        raise ExternalAPIError("Enter an academic topic or question to search.", status_code=400, provider="Education")

    subj = safe_str(subject, 40).lower() or "all"
    resources: List[Dict[str, Any]] = []
    errors: List[str] = []

    search_term = f"{q} {SUBJECTS[subj]}" if subj in SUBJECTS and subj not in q.lower() else q
    try:
        for item in search_wikipedia(search_term, limit=min(limit, 4)):
            resources.append({
                "subject": SUBJECTS.get(subj, "General Academic"),
                "title": item["title"],
                "description": item["summary"],
                "url": item["url"],
                "source": item["source"],
            })
    except ExternalAPIError as exc:
        errors.append(exc.message)

    if subj == "chemistry" or (subj == "all" and len(q.split()) == 1 and q.isalpha()):
        try:
            for chem in lookup_chemistry(q)[:2]:
                resources.append({
                    "subject": "Chemistry",
                    "title": f"{chem['name']} ({chem['formula']})",
                    "description": f"Molecular Weight: {chem['molecular_weight']} · IUPAC: {chem['iupac_name']}",
                    "url": chem["url"],
                    "source": chem["source"],
                })
        except ExternalAPIError:
            pass

    if subj in ("biology", "all"):
        for bio in search_biology(q, limit=2):
            desc = f"Rank: {bio['rank']}" + (f" · Common: {bio['common_name']}" if bio["common_name"] else "")
            if bio["taxonomy"]:
                desc += f" · {bio['taxonomy']}"
            resources.append({
                "subject": "Biology",
                "title": bio["title"],
                "description": desc,
                "url": bio["url"],
                "source": bio["source"],
            })

    if subj in ("physics", "engineering") and any(k in q.lower() for k in ("isro", "satellite", "space", "rocket", "orbit")):
        try:
            for mission in get_isro_missions(limit=3):
                resources.append({
                    "subject": "Engineering & Space",
                    "title": mission["title"],
                    "description": mission["summary"],
                    "url": mission["url"],
                    "source": mission["source"],
                })
        except ExternalAPIError:
            pass

    if len(q.split()) <= 2:
        dict_res = lookup_dictionary(q)
        for entry in dict_res.get("items", [])[:1]:
            first_meaning = entry["meanings"][0] if entry["meanings"] else {}
            defs = "; ".join(first_meaning.get("definitions", []))
            if defs:
                resources.append({
                    "subject": "Vocabulary & Definitions",
                    "title": f"{entry['word']} ({first_meaning.get('part_of_speech', 'term')})",
                    "description": defs,
                    "url": entry["url"],
                    "source": entry["source"],
                })

    if not resources and errors:
        raise ExternalAPIError(errors[0], status_code=502, provider="Academic Resources")

    return {
        "success": True,
        "query": q,
        "subject": SUBJECTS.get(subj, "All Subjects"),
        "subjects_supported": list(SUBJECTS.values()),
        "items": resources[: max(limit, 8)],
        "warnings": errors,
    }
