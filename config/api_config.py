"""Centralized configuration for external public API integrations."""

import os


class APIConfig:
    """Endpoints, timeouts, cache TTLs, and optional credentials for public APIs."""

    USER_AGENT = os.getenv(
        "TINA_USER_AGENT",
        "TINA-AI-EduPlatform/2.0 (https://github.com/navaloknaik18/tina-edu-tech)",
    ).strip()

    # Default HTTP timeout (connect_seconds, read_seconds)
    DEFAULT_TIMEOUT = (6, 12)
    SLOW_API_TIMEOUT = (8, 18)

    # Cache configuration (seconds)
    CACHE_MAX_ITEMS = int(os.getenv("TINA_API_CACHE_MAX", "256"))
    TTL_EDUCATION = int(os.getenv("TINA_TTL_EDUCATION", "600"))
    TTL_CAREERS = int(os.getenv("TINA_TTL_CAREERS", "300"))
    TTL_NEWS = int(os.getenv("TINA_TTL_NEWS", "300"))
    TTL_BOOKS = int(os.getenv("TINA_TTL_BOOKS", "600"))
    TTL_WEATHER = int(os.getenv("TINA_TTL_WEATHER", "300"))
    TTL_PROGRAMMING = int(os.getenv("TINA_TTL_PROGRAMMING", "600"))
    TTL_MEDIA = int(os.getenv("TINA_TTL_MEDIA", "600"))

    # Optional API keys (all primary integrations work keyless; optional keys unlock extra sources)
    ADZUNA_APP_ID = os.getenv("ADZUNA_APP_ID", "").strip()
    ADZUNA_APP_KEY = os.getenv("ADZUNA_APP_KEY", "").strip()
    AIDEVBOARD_API_KEY = os.getenv("AIDEVBOARD_API_KEY", "").strip()
    GNEWS_API_KEY = os.getenv("GNEWS_API_KEY", "").strip()
    GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
    STACKEXCHANGE_API_KEY = os.getenv("STACKEXCHANGE_API_KEY", "").strip()
    NASA_API_KEY = os.getenv("NASA_API_KEY", "").strip()
    PEXELS_API_KEY = os.getenv("PEXELS_API_KEY", "").strip()
    OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY", "").strip()

    # Chatbox Image Generation Configuration (free Pollinations default)
    TINA_CHAT_IMAGE_PROVIDER = os.getenv("TINA_CHAT_IMAGE_PROVIDER", "pollinations").strip().lower()
    POLLINATIONS_IMAGE_URL = "https://image.pollinations.ai/prompt"
    POLLINATIONS_API_KEY = os.getenv("POLLINATIONS_API_KEY", "").strip()
    HF_TOKEN = (os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_API_KEY") or "").strip()
    HUGGINGFACE_IMAGE_MODEL = os.getenv("HUGGINGFACE_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell").strip()
    CLOUDFLARE_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    CLOUDFLARE_API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    CLOUDFLARE_IMAGE_MODEL = os.getenv("CLOUDFLARE_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell").strip()
    CHAT_IMAGE_DAILY_LIMIT = int(os.getenv("CHAT_IMAGE_DAILY_LIMIT", "25"))
    CHAT_IMAGE_TIMEOUT = (8, 45)

    # Verified HTTPS API Base URLs
    WIKIPEDIA_REST_SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary"
    WIKIPEDIA_ACTION_API = "https://en.wikipedia.org/w/api.php"
    FREE_DICTIONARY_URL = "https://api.dictionaryapi.dev/api/v2/entries/en"
    NEWTON_MATH_URL = "https://newton.vercel.app/api/v2"
    MATHJS_URL = "https://api.mathjs.org/v4/"
    PUBCHEM_PUG_URL = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name"
    GBIF_SPECIES_URL = "https://api.gbif.org/v1/species/search"
    INATURALIST_TAXA_URL = "https://api.inaturalist.org/v1/taxa"
    ISRO_SPACECRAFTS_URL = "https://isro.vercel.app/api/spacecrafts"

    AIDEVBOARD_JOBS_URL = "https://aidevboard.com/api/v1/jobs"
    ARBEITNOW_JOBS_URL = "https://www.arbeitnow.com/api/job-board-api"
    REMOTEOK_JOBS_URL = "https://remoteok.com/api"
    ADZUNA_IN_JOBS_URL = "https://api.adzuna.com/v1/api/jobs/in/search/1"

    MDN_SEARCH_URL = "https://developer.mozilla.org/api/v1/search"
    STACKEXCHANGE_SEARCH_URL = "https://api.stackexchange.com/2.3/search/advanced"
    GITHUB_REPO_SEARCH_URL = "https://api.github.com/search/repositories"
    CDNJS_LIBRARIES_URL = "https://api.cdnjs.com/libraries"
    CODEFORCES_CONTESTS_URL = "https://codeforces.com/api/contest.list"

    HN_ALGOLIA_URL = "https://hn.algolia.com/api/v1/search"
    DEVTO_ARTICLES_URL = "https://dev.to/api/articles"
    SPACEFLIGHT_NEWS_URL = "https://api.spaceflightnewsapi.net/v4/articles/"
    GNEWS_SEARCH_URL = "https://gnews.io/api/v4/search"

    OPEN_LIBRARY_SEARCH_URL = "https://openlibrary.org/search.json"
    ARXIV_API_URL = "https://export.arxiv.org/api/query"
    OPENALEX_WORKS_URL = "https://api.openalex.org/works"
    CROSSREF_WORKS_URL = "https://api.crossref.org/works"

    OPEN_METEO_GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
    OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
    OPEN_METEO_AQI_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
    NASA_POWER_DAILY_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"

    NASA_IMAGES_SEARCH_URL = "https://images-api.nasa.gov/search"
    WIKIMEDIA_COMMONS_URL = "https://commons.wikimedia.org/w/api.php"
    CODECOGS_SVG_URL = "https://latex.codecogs.com/svg.image"
    PEXELS_SEARCH_URL = "https://api.pexels.com/v1/search"
