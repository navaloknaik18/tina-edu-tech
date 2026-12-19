# API_INTEGRATIONS.md — TINA AI Public API & Service Integrations

> Adapted from the divergent snapshot `f997488` onto the current multi-page portal & JARVIS architecture (`feat/jarvis-ultimate`). See also `API_INTEGRATION_REPORT.md`, `API_SETUP_GUIDE.md`, and `JARVIS_PROGRESS.md`.

---

## 1. Central API & Orchestration Architecture

- **Intent & Routing Manager:** `services/api_manager.py` (deterministic rules + optional Groq classification) wrapped by `services/jarvis/intent_engine.py` and `services/jarvis/orchestrator.py`.
- **Shared HTTP Client:** `services/http_client.py` (thread-safe bounded `TTLCache`, timeouts, rate-limit cooldown tracking, safe normalization, `ExternalAPIError`).
- **Modular Public API Services (`services/`):**
  - `education_service.py` — Wikipedia, Newton Math, MathJS, Free Dictionary, PubChem, GBIF, iNaturalist, ISRO
  - `books_service.py` — Open Library, arXiv, OpenAlex, Crossref
  - `career_service.py` — AI Dev Jobs, Arbeitnow, RemoteOK (+ optional Adzuna India)
  - `programming_service.py` — MDN Web Docs, Stack Overflow, GitHub, CDNJS, Codeforces
  - `news_service.py` — Hacker News, Dev.to, Spaceflight News (+ optional GNews)
  - `weather_service.py` — Open-Meteo, Open-Meteo Air Quality, NASA POWER
  - `media_service.py` — NASA Image & Video Library, Wikimedia Commons, CodeCogs LaTeX (+ optional Pexels)
  - `image_service.py` — Chatbox image generation with fallback (Pollinations, Hugging Face, Cloudflare, OpenAI)
- **External Integrations Blueprint (`routes/integrations.py`):**
  - `GET /api/integrations/status`
  - `GET /api/integrations/academic?q=...&subject=...`
  - `GET /api/integrations/math?expr=...&op=...`
  - `GET /api/integrations/careers/jobs?q=...&location=...&remote=...`
  - `GET /api/integrations/programming?q=...&language=...&contests=...`
  - `GET /api/integrations/news?q=...&category=...`
  - `GET /api/integrations/books?q=...&kind=...`
  - `GET /api/integrations/weather?location=...`
  - `GET /api/integrations/media?q=...&type=...`

---

## 2. AI, Auth, Voice & Notes Services

| Service | Purpose in TINA | Auth / Env Vars | Fallback Behavior |
| :--- | :--- | :--- | :--- |
| **Groq Cloud API** | Chat (`/api/chat`), 2-pass verification, vision (`/api/solve-image`), AI study notes (`/api/notes/generate`), optional Whisper STT (`/api/voice/transcribe`), page summaries (`/api/automation/summarize`) | `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_VERIFY_MODEL`, `GROQ_VISION_MODEL` | Clear `503` / extractive or browser fallbacks when unconfigured |
| **Google OAuth 2.0** | Optional multi-user sign-in with strict per-user SQLite isolation | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | Local single-user mode (`user_id = 1`) |
| **AI Notes Generation** | `POST /api/notes/generate` (ported from `f997488`, adapted to `notes.body`) | Uses configured `GROQ_API_KEY`; respects opt-in profile & approved memories | `503` when Groq key is absent |
| **Female Neural Voice** | `edge-tts` English (`en-IN-NeerjaExpressiveNeural`) & Telugu (`te-IN-ShrutiNeural`) via `/api/voice/*` | Optional package in `requirements-optional.txt` (keyless) | Automatic ranked female browser `speechSynthesis` fallback |
| **AI Studio / Chat Images** | Native chatbox image generation (`/api/chat/generate-image`) and optional studio (`/api/studio/image`) | Default keyless Pollinations; optional `POLLINATIONS_API_KEY`, `HF_TOKEN`, `CLOUDFLARE_*`, `OPENAI_API_KEY` | Provider fallback + honest unavailable notice |
| **YouTube Discovery** | `POST /api/discovery/videos` (SafeSearch strict, embeddable) | `YOUTUBE_API_KEY` | Explicitly reports unconfigured |

---

## 3. JARVIS Core, Companion & Browser Automation APIs

| Blueprint | Route Prefix | Security Controls |
| :--- | :--- | :--- |
| `routes/jarvis.py` | `/api/jarvis/*` | Session + CSRF, per-user isolation, explicit agent tool allowlists, approval pause/resume, audit logs |
| `routes/voice.py` | `/api/voice/*` | Session + CSRF, rate limits (30 TTS/min, 20 STT/min), MIME/5 MB validation, speech sanitization |
| `routes/companion.py` | `/api/companion/*` | User routes use CSRF; `/api/companion/agent/*` uses single-use pairing + Fernet-encrypted HMAC-SHA256 + ±300s skew + nonce replay guard; zero shell execution |
| `routes/automation.py` | `/api/automation/*` | Strict SSRF guard (blocks private/loopback/link-local/DNS-rebound IPs and validates each redirect hop), 512 KB cap, approval gate for form submits/purchases/account changes |

---

## 4. Environment Variables (Names Only — Never Commit Values)

See `.env.example` for the complete template:
- **Core:** `FLASK_HOST`, `PORT`, `FLASK_DEBUG`, `SECRET_KEY`, `TINA_ENV`, `TINA_DB_PATH`, `SESSION_COOKIE_SECURE`, `SESSION_LIFETIME_DAYS`
- **Groq AI:** `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_VERIFY_MODEL`, `GROQ_VISION_MODEL`, `AI_TEMPERATURE`, `MAX_HISTORY_MESSAGES`, `MAX_QUESTION_LENGTH`
- **Auth:** `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`
- **Media & Image:** `TINA_IMAGE_PROVIDER`, `OPENAI_API_KEY`, `OPENAI_IMAGE_MODEL`, `YOUTUBE_API_KEY`, `TINA_CHAT_IMAGE_PROVIDER`, `POLLINATIONS_API_KEY`, `HF_TOKEN`, `HUGGINGFACE_IMAGE_MODEL`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_IMAGE_MODEL`, `CHAT_IMAGE_DAILY_LIMIT`
- **Optional Public API Keys:** `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `AIDEVBOARD_API_KEY`, `GNEWS_API_KEY`, `GITHUB_TOKEN`, `STACKEXCHANGE_API_KEY`, `NASA_API_KEY`, `PEXELS_API_KEY`, `OPENWEATHER_API_KEY`
- **Cache Tuning:** `TINA_API_CACHE_MAX`, `TINA_TTL_EDUCATION`, `TINA_TTL_CAREERS`, `TINA_TTL_NEWS`, `TINA_TTL_BOOKS`, `TINA_TTL_WEATHER`, `TINA_TTL_PROGRAMMING`, `TINA_TTL_MEDIA`
