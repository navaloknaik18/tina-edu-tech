# API_INTEGRATIONS.md — TINA AI Public API & Service Integrations

This document records all external APIs integrated into **TINA AI**, verified against official documentation and tested against live endpoints.

---

## 1. Central API Management Architecture

- **Registry:** `services/api_registry.py` (`API_REGISTRY`, `list_registered_apis()`)
- **HTTP Connector:** `services/api_connector.py` (`SafeAPIConnector`)
  - **SSRF Protection:** Strictly allows `https://` requests only to `ALLOWED_HOSTS`.
  - **Timeouts & Retries:** `default_timeout=6.0s`, `max_retries=2` with linear backoff.
  - **Caching:** Thread-safe in-memory TTL cache (`cache_ttl=300s`).
  - **Rate Limiting:** Per-API sliding 60-second window (`RateLimitExceeded`).
- **Educational Connectors:** `services/edu_apis.py` (automatic topic routing + graceful fallback to `[]` if an external API is temporarily unavailable).
- **Routes:** `routes/integrations.py`
  - `GET /api/integrations` — Lists registered APIs (supports `?category=` filter).
  - `GET /api/integrations/search?q=...&source=...` — Unified educational lookup.
  - `GET /api/integrations/health` — Live status check distinguishing `working`, `connected`, `temporarily_unavailable`, `not_configured`, and `requires_authentication` without exposing secrets.

---

## 2. Integrated AI & Auth Services

| Service | Official Docs | Purpose in TINA | Auth | Required Env Vars | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Groq Cloud API** | https://console.groq.com/docs | Primary chat (`/api/chat`), 2-pass verification, image solving (`/api/solve-image`), AI study notes (`/api/notes/generate`) | Bearer API Key | `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_VERIFY_MODEL`, `GROQ_VISION_MODEL` | Connected & Working (`openai/gpt-oss-20b`, `qwen/qwen3.8-27b`) |
| **Google OAuth 2.0** | https://developers.google.com/identity/protocols/oauth2 | Optional student sign-in, isolated profile & data | OAuth 2.0 / OIDC | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | Not configured in `.env` (falls back to local user `id=1`) |

---

## 3. Integrated Free Public APIs (from `public-apis`)

All 8 public APIs below require **no API key**, use **HTTPS**, and were verified live:

| API | Category | Official Docs | Purpose in TINA | Rate Limits / Notes | Fallback |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Wikipedia REST & Action API** | Education & General Knowledge | https://en.wikipedia.org/api/rest_v1/ | Concept definitions & topic summaries with canonical links | ~200 req/min (polite `User-Agent` set) | Falls back to AI explanation |
| **Open Library Search API** | Books & Textbooks | https://openlibrary.org/developers/api | Textbook & reference book discovery | ~100 req/min | Falls back to AI recommendations |
| **arXiv API** | Research Papers (AI/ML, Physics, Math, CS) | https://info.arxiv.org/help/api/index.html | Academic paper abstracts & arXiv links | 1 req / 3s recommended | Falls back to AI explanation |
| **PubChem PUG REST API** | Chemistry | https://pubchem.ncbi.nlm.nih.gov/docs/pug-rest | Verified molecular formulas, weights, IUPAC names | 5 req/sec | Falls back to AI explanation |
| **Open-Meteo API** | Agriculture & Environment | https://open-meteo.com/en/docs | Live weather & climate data by location | 10,000 req/day (non-commercial free tier) | Graceful `[]` fallback |
| **Free Dictionary API** | Education & Language | https://dictionaryapi.dev/ | Word definitions, parts of speech, usage examples | Polite usage | Falls back to AI explanation |
| **GitHub Public Search API** | Programming & Projects | https://docs.github.com/en/rest/search/search | Open-source repositories & project inspiration | 10 req/min unauthenticated | Falls back to AI project ideas |
| **Spaceflight News API (v4)** | Space & Science | https://api.spaceflightnewsapi.net/v4/docs/ | Current aerospace & astronomy articles | Polite usage | Graceful `[]` fallback |

---

## 4. Environment Variables (Names Only)

See `.env.example` for the complete template:
- `FLASK_HOST`, `PORT`, `FLASK_DEBUG`, `SECRET_KEY`, `TINA_DB_PATH`
- `SESSION_COOKIE_SECURE`, `SESSION_LIFETIME_DAYS`
- `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_VERIFY_MODEL`, `GROQ_VISION_MODEL`, `AI_TEMPERATURE`, `MAX_HISTORY_MESSAGES`, `MAX_QUESTION_LENGTH`
- `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`
