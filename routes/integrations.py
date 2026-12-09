"""Flask blueprint exposing the centralized Public API Registry and educational lookup endpoints."""

from flask import Blueprint, current_app, jsonify, request

from services.api_registry import list_registered_apis
from services.edu_apis import (
    lookup_dictionary,
    lookup_pubchem,
    lookup_weather,
    retrieve_educational_context,
    search_arxiv,
    search_github_repos,
    search_openlibrary,
    search_space_news,
    search_wikipedia,
)

integrations_bp = Blueprint("integrations", __name__)


@integrations_bp.get("/api/integrations")
def get_integrations_registry():
    category = request.args.get("category", "")
    apis = list_registered_apis(category=category)
    return jsonify({
        "success": True,
        "count": len(apis),
        "apis": apis,
    })


@integrations_bp.get("/api/integrations/search")
def search_integrations():
    query = (request.args.get("q") or "").strip()[:200]
    source = (request.args.get("source") or "auto").strip().lower()

    if not query:
        return jsonify({"success": False, "error": "Query parameter 'q' is required."}), 400

    try:
        if source == "wikipedia":
            results = search_wikipedia(query, limit=3)
        elif source == "openlibrary":
            results = search_openlibrary(query, limit=3)
        elif source == "arxiv":
            results = search_arxiv(query, limit=3)
        elif source == "pubchem":
            results = lookup_pubchem(query)
        elif source == "open_meteo":
            results = lookup_weather(query)
        elif source == "dictionary":
            results = lookup_dictionary(query)
        elif source == "github_repos":
            results = search_github_repos(query, limit=3)
        elif source == "spaceflight_news":
            results = search_space_news(query, limit=3)
        elif source == "auto":
            results = retrieve_educational_context(query)
        else:
            return jsonify({
                "success": False,
                "error": (
                    f"Unknown source '{source}'. Use auto, wikipedia, openlibrary, "
                    "arxiv, pubchem, open_meteo, dictionary, github_repos, or spaceflight_news."
                ),
            }), 400

        return jsonify({
            "success": True,
            "query": query,
            "source": source,
            "results": results,
        })
    except Exception as exc:
        return jsonify({
            "success": False,
            "error": "External educational API is temporarily unavailable.",
            "details": str(exc)[:200],
            "results": [],
        }), 502


@integrations_bp.get("/api/integrations/health")
def integrations_health():
    """Live status check for configured AI, Auth, and Public API integrations."""
    groq_ok = bool(current_app.config.get("GROQ_API_KEY"))
    google_ok = bool(
        current_app.config.get("GOOGLE_CLIENT_ID")
        and current_app.config.get("GOOGLE_CLIENT_SECRET")
    )

    probes = {
        "wikipedia": lambda: bool(search_wikipedia("Python", limit=1)),
        "openlibrary": lambda: bool(search_openlibrary("Python", limit=1)),
        "arxiv": lambda: bool(search_arxiv("neural network", limit=1)),
        "pubchem": lambda: bool(lookup_pubchem("water")),
        "open_meteo": lambda: bool(lookup_weather("Hyderabad")),
        "dictionary": lambda: bool(lookup_dictionary("algorithm")),
        "github_repos": lambda: bool(search_github_repos("python", limit=1)),
        "spaceflight_news": lambda: bool(search_space_news("", limit=1)),
    }

    api_statuses = {}
    for api_id, probe in probes.items():
        try:
            api_statuses[api_id] = "working" if probe() else "temporarily_unavailable"
        except Exception:
            api_statuses[api_id] = "temporarily_unavailable"

    return jsonify({
        "success": True,
        "services": {
            "groq_ai": "connected" if groq_ok else "not_configured",
            "google_oauth": "requires_authentication" if google_ok else "not_configured",
        },
        "public_apis": api_statuses,
    })
