"""Flask blueprint exposing verified free external API integrations for TINA AI modules."""

from flask import Blueprint, current_app, jsonify, request

from config.api_config import APIConfig
from services import (
    books_service,
    career_service,
    education_service,
    media_service,
    news_service,
    programming_service,
    weather_service,
)
from services.http_client import ExternalAPIError, safe_str

integrations_bp = Blueprint("integrations", __name__)


def _error(message: str, status: int = 400):
    return jsonify({"success": False, "error": message}), status


def _handle_service(fn):
    try:
        payload = fn()
        return jsonify(payload)
    except ExternalAPIError as exc:
        return _error(exc.message, exc.status_code)
    except Exception:
        current_app.logger.exception("Unexpected external integration error")
        return _error("The external service is temporarily unavailable. Please try again.", 502)


@integrations_bp.get("/api/integrations/status")
def integrations_status():
    """Report availability of keyless and optional-key external API services."""
    return jsonify({
        "success": True,
        "services": {
            "ai_chat": {"configured": bool(current_app.extensions.get("tina_ai_client")), "provider": "Groq"},
            "academic": {"configured": True, "providers": ["Wikipedia", "Newton Math", "MathJS", "Free Dictionary", "PubChem", "GBIF", "iNaturalist", "ISRO"]},
            "careers": {
                "configured": True,
                "providers": ["AI Dev Jobs", "Arbeitnow", "RemoteOK"] + (["Adzuna India"] if APIConfig.ADZUNA_APP_ID and APIConfig.ADZUNA_APP_KEY else []),
                "optional_keys": {"adzuna_india": bool(APIConfig.ADZUNA_APP_ID and APIConfig.ADZUNA_APP_KEY)},
            },
            "programming": {
                "configured": True,
                "providers": ["MDN Web Docs", "Stack Overflow", "GitHub", "CDNJS", "Codeforces"],
                "optional_keys": {"github": bool(APIConfig.GITHUB_TOKEN), "stackexchange": bool(APIConfig.STACKEXCHANGE_API_KEY)},
            },
            "news": {
                "configured": True,
                "providers": ["Hacker News", "Dev.to", "Spaceflight News"] + (["GNews"] if APIConfig.GNEWS_API_KEY else []),
                "optional_keys": {"gnews": bool(APIConfig.GNEWS_API_KEY)},
            },
            "books_research": {"configured": True, "providers": ["Open Library", "arXiv", "OpenAlex", "Crossref"]},
            "weather_environment": {"configured": True, "providers": ["Open-Meteo", "Open-Meteo Air Quality", "NASA POWER"], "requires_user_location": True},
            "media": {
                "configured": True,
                "retrieval_only": True,
                "providers": ["NASA Image & Video Library", "Wikimedia Commons", "CodeCogs LaTeX"] + (["Pexels"] if APIConfig.PEXELS_API_KEY else []),
                "optional_keys": {"pexels": bool(APIConfig.PEXELS_API_KEY), "youtube": bool(current_app.config.get("YOUTUBE_API_KEY"))},
            },
        },
    })


@integrations_bp.get("/api/integrations/academic")
def academic_search():
    q = safe_str(request.args.get("q", ""), 180)
    subject = safe_str(request.args.get("subject", "all"), 40)
    if not q:
        return _error("Provide a search query 'q'.")
    return _handle_service(lambda: education_service.search_academic_resources(q, subject=subject, limit=8))


@integrations_bp.get("/api/integrations/math")
def math_evaluate():
    expr = safe_str(request.args.get("expr", ""), 200)
    op = safe_str(request.args.get("op", "simplify"), 24)
    if not expr:
        return _error("Provide a mathematical expression 'expr'.")
    return _handle_service(lambda: education_service.evaluate_math(expr, operation=op))


@integrations_bp.get("/api/integrations/careers/jobs")
def career_jobs():
    q = safe_str(request.args.get("q", ""), 120)
    location = safe_str(request.args.get("location", "India"), 80)
    remote_only = request.args.get("remote", "").lower() in ("1", "true", "yes")
    return _handle_service(lambda: career_service.search_jobs(query=q, location=location, remote_only=remote_only, limit=12))


@integrations_bp.get("/api/integrations/programming")
def programming_search():
    q = safe_str(request.args.get("q", ""), 120)
    language = safe_str(request.args.get("language", ""), 40)
    include_contests = request.args.get("contests", "1").lower() not in ("0", "false", "no")
    if not q and not include_contests:
        return _error("Provide a programming query 'q'.")
    return _handle_service(
        lambda: programming_service.search_programming_resources(q, language=language, include_contests=include_contests)
    )


@integrations_bp.get("/api/integrations/news")
def tech_news():
    q = safe_str(request.args.get("q", ""), 120)
    category = safe_str(request.args.get("category", "all"), 40)
    return _handle_service(lambda: news_service.get_news_updates(query=q, category=category, limit=10))


@integrations_bp.get("/api/integrations/books")
def books_and_papers():
    q = safe_str(request.args.get("q", ""), 180)
    kind = safe_str(request.args.get("kind", "all"), 20)
    if not q:
        return _error("Provide a book or research query 'q'.")
    return _handle_service(lambda: books_service.search_books_and_papers(q, kind=kind, limit=8))


@integrations_bp.get("/api/integrations/weather")
def weather_and_environment():
    location = safe_str(request.args.get("location", ""), 100)
    lat = request.args.get("lat")
    lon = request.args.get("lon")
    include_agri = request.args.get("agri", "1").lower() not in ("0", "false", "no")
    if not location and (lat is None or lon is None):
        return _error("Provide a city 'location' (or 'lat' and 'lon') to check weather.", 400)
    return _handle_service(
        lambda: weather_service.get_weather_and_environment(location=location, lat=lat, lon=lon, include_agri=include_agri)
    )


@integrations_bp.get("/api/integrations/media")
def educational_media():
    q = safe_str(request.args.get("q", ""), 120)
    media_type = safe_str(request.args.get("type", "all"), 20)
    if not q:
        return _error("Provide a media search query 'q'.")
    return _handle_service(lambda: media_service.search_educational_media(q, media_type=media_type, limit=8))
