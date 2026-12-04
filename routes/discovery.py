from datetime import datetime, timedelta, timezone
import re

import requests
from flask import Blueprint, current_app, g, jsonify, request

from db.connection import get_db

discovery_bp = Blueprint("discovery", __name__)
YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
MAX_QUERY_LENGTH = 120
PER_USER_DAILY_LIMIT = 10
APP_DAILY_LIMIT = 70
VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def _error(message, status=400):
    return jsonify({"success": False, "error": message}), status


@discovery_bp.get("/api/discovery/status")
def discovery_status():
    available = bool(current_app.config.get("YOUTUBE_API_KEY"))
    return jsonify({
        "success": True,
        "available": available,
        "provider": "YouTube Data API" if available else None,
        "reason": None if available else "Learning video search is unavailable until the server owner configures YOUTUBE_API_KEY.",
        "daily_search_limit": PER_USER_DAILY_LIMIT if available else 0,
    })


@discovery_bp.post("/api/discovery/videos")
def search_videos():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("q"), str):
        return _error("Send a video search term.")
    query = data["q"].strip()
    if not query or len(query) > MAX_QUERY_LENGTH:
        return _error(f"Search terms must be 1–{MAX_QUERY_LENGTH} characters.")
    api_key = current_app.config.get("YOUTUBE_API_KEY", "")
    if not api_key:
        return _error("Learning video search is unavailable because no YouTube API key is configured.", 503)

    user_id = int(g.get("user_id") or 1)
    now = datetime.now(timezone.utc)
    since = (now - timedelta(hours=24)).isoformat()
    connection = get_db()
    connection.execute("BEGIN IMMEDIATE")
    per_user_count = connection.execute(
        "SELECT COUNT(*) FROM video_search_usage WHERE user_id = ? AND occurred_at >= ?",
        (user_id, since),
    ).fetchone()[0]
    global_count = connection.execute(
        "SELECT COUNT(*) FROM video_search_usage WHERE occurred_at >= ?", (since,)
    ).fetchone()[0]
    if per_user_count >= PER_USER_DAILY_LIMIT or global_count >= APP_DAILY_LIMIT:
        connection.rollback()
        return _error("The learning video search limit has been reached. Please try again later.", 429)
    connection.execute(
        "INSERT INTO video_search_usage (user_id, occurred_at) VALUES (?, ?)",
        (user_id, now.isoformat()),
    )
    connection.commit()

    params = {
        "part": "snippet",
        "type": "video",
        "q": query,
        "safeSearch": "strict",
        "videoEmbeddable": "true",
        "maxResults": 8,
        "order": "relevance",
        "key": api_key,
    }
    try:
        response = requests.get(YOUTUBE_SEARCH_URL, params=params, timeout=(4, 12))
        response.raise_for_status()
        payload = response.json()
        results = []
        for item in payload.get("items", []):
            video_id = str(item.get("id", {}).get("videoId", ""))
            snippet = item.get("snippet", {})
            if not VIDEO_ID.fullmatch(video_id):
                continue
            results.append({
                "id": video_id,
                "title": str(snippet.get("title", "Learning video"))[:300],
                "description": str(snippet.get("description", ""))[:600],
                "channel": str(snippet.get("channelTitle", "YouTube creator"))[:160],
                "thumbnail": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
                "url": f"https://www.youtube.com/watch?v={video_id}",
            })
        return jsonify({"success": True, "videos": results, "remaining_today": PER_USER_DAILY_LIMIT - per_user_count - 1})
    except requests.Timeout:
        current_app.logger.warning("YouTube video search timed out")
        return _error("Video search took too long. Please try again later.", 504)
    except requests.RequestException as exc:
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
        current_app.logger.warning("YouTube video search failed (status=%s)", status_code)
        return _error("The video service could not complete this search.", 502)
    except (ValueError, TypeError):
        current_app.logger.warning("YouTube API returned an unusable search response")
        return _error("The video service returned an unusable response.", 502)
