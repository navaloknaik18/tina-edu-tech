# PROJECT_STATUS.md — TINA AI Platform

> **Purpose:** Living handoff and status document so any developer or AI session can resume TINA AI work immediately without losing context. Update this file after every major milestone.

---

## 1. Project Overview

**TINA AI — Your Intelligent Navigation Assistant** is an AI-powered educational platform designed to help students:
- Explore career roadmaps (AI/ML, Full Stack, Software Engineering, Cybersecurity, Agriculture Technology)
- Ask academic, programming, science, math, and career questions (text & image upload)
- Track learning progress per career and overall
- Save, reopen, and manage chat conversations
- Personalize their learning profile (name, theme, education level, branch, preferred language, learning goals)

**Repository:** `https://github.com/navaloknaik18/tina-edu-tech`  
**Local Path:** `C:\Users\banot\tina-edu-tech`

---

## 2. Tech Stack

- **Backend:** Python, Flask, Authlib (Google OAuth 2.0), Groq SDK, Pillow, python-dotenv, Gunicorn
- **Database:** SQLite (`tina.db`, WAL mode, foreign keys enabled)
- **Frontend:** Vanilla HTML5, CSS3 (CSS custom properties + `body.dark` theme), Vanilla JavaScript (`index.html`)
- **Testing:** `pytest`

---

## 3. Current Architecture

```text
tina-edu-tech/
├── app.py                  # Main Flask app, AI chat/vision, roadmaps, saved chats, progress, CSRF & security headers
├── config.py               # Centralized Config class loading .env variables
├── requirements.txt        # Python dependencies
├── .env.example            # Safe environment variable template
├── .gitignore              # Ignores .env, .venv/, tina.db*, backups/, __pycache__/, .pytest_cache/
├── index.html              # Single-page dashboard UI + frontend JS
├── style.css               # Main stylesheet (light + body.dark + responsive breakpoints)
├── db/
│   ├── __init__.py
│   ├── connection.py       # Per-request SQLite connection (get_db, close_db)
│   └── migrations.py       # Safe non-destructive schema init & migrations (init_db)
├── routes/
│   ├── __init__.py
│   ├── auth.py             # Auth blueprint: Google OAuth, /api/auth/me, logout, settings, export, delete
│   ├── integrations.py     # Public API registry & educational lookup endpoints (/api/integrations*)
│   └── notes.py            # User-isolated Study Notes CRUD blueprint (/api/notes*)
├── services/
│   ├── __init__.py
│   ├── api_registry.py     # Centralized metadata registry of free-tier public APIs
│   ├── api_connector.py    # Resilient HTTP connector (SSRF allowlist, TTL cache, retries, rate limits)
│   └── edu_apis.py         # Wikipedia, Open Library, arXiv, PubChem, Open-Meteo connectors & context retriever
├── static/
│   ├── voice.js            # Web Speech API STT + interruptible multilingual TTS (EN/TE/HI)
│   └── images/             # Static assets (tina.png, etc.)
└── tests/
    ├── conftest.py         # Adds repo root to sys.path
    ├── test_phase1.py      # Core API, progress, chats, validation tests
    ├── test_phase2_auth.py # Auth, CSRF, user isolation, settings, export, account deletion tests
    ├── test_phase3_apis.py # API registry, SSRF/cache/rate-limit connector, edu APIs, personalization tests
    └── test_phase4_notes.py# Voice static serving, Notes CRUD, user isolation, AI note generation tests
```

---

## 4. Implemented Features

- **AI Chat & Image Solver:** `/api/chat` and `/api/solve-image` using Groq (`generate_verified_answer` with 2-pass review), image format verification via Pillow, and conversation history support.
- **Career Roadmaps & Progress Tracker:** `/api/careers`, `/api/careers/<id>`, `/api/progress`, `/api/progress/<item_id>` with per-user completion tracking and accurate total-task percentages.
- **Saved Chats:** `/api/chats` (list, create/update, get, delete) scoped by `user_id`, with sidebar UI and auto-save.
- **Authentication & User Isolation (`routes/auth.py`):**
  - Google OAuth 2.0 (`/auth/google/login`, `/auth/google/callback`) via Authlib
  - `/api/auth/me`, `/api/auth/logout`, `/api/auth/settings` (PUT), `/api/auth/export` (JSON download), `/api/auth/account` (DELETE)
  - Local single-user fallback (`user_id = 1`) when Google OAuth is not configured
  - `audit_logs` table recording login, logout, settings updates, data export, and account deletion
- **Security Controls:**
  - `X-CSRF-Token` verification on all `/api/*` write methods (`POST`, `PUT`, `PATCH`, `DELETE`)
  - `HttpOnly` & `SameSite=Lax` session cookies
  - `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`
  - Parameterized SQLite queries and HTML escaping / safe Markdown rendering on frontend
- **Dark / Light / System Theme:** `applyTheme()` with `localStorage` persistence and `user_settings.theme` sync.

---

## 5. Features In Progress

- **Phase 4 Completed:**
  - Voice Assistant (`static/voice.js`): Speech-to-Text mic dictation + interruptible multilingual Text-to-Speech (English, Telugu, Hindi) + auto-read toggle & per-message Listen/Stop controls
  - Student Notes Workspace (`db/migrations.py`, `routes/notes.py`, `/api/notes/generate` in `app.py`, `#notesView` in `index.html`, styles in `style.css`) with "Save Note" on TINA replies and export/delete integration
- **Next Up (Phase 5):** Interactive Flowcharts & Educational Diagram / Image Generation.

---

## 6. Remaining Features (Roadmap)

1. **AI Educational Answering Engine Upgrades:** Trusted source retrieval, citations/links, personalization using `user_settings` (`education_level`, `branch`, `preferred_language`, `learning_goals`), prompt-injection hardening, rate limiting.
2. **Public APIs Ecosystem (`public-apis`):** Central API registry + modular connector framework (timeout, retry, caching, rate limiting, validation, fallback).
3. **Voice Assistant:** Speech recognition + natural multilingual TTS + interruptible voice controls (populate `static/voice.js`).
4. **Notes & Student Knowledge Workspace:** Persistent student notes, AI-generated lesson notes, saved roadmaps/projects.
5. **Flowcharts & AI Image Generation:** Interactive/expandable flowcharts and educational diagram generation.
6. **AI Video Explanations Studio:** Large-screen animated explanations, narration, subtitles, scene generation, lesson notes.
7. **Virtual Labs:**
   - Coding Lab (multi-file editor, syntax highlighting, sandboxed execution, AI debug/explain, practice)
   - Physics Virtual Lab (interactive simulations, calculations, animations, narration, notes, viva)
   - Chemistry Virtual Lab (molecular visualization, simulations, animations, narration, notes, viva)

---

## 7. Current Bugs / Cleanup Notes

- Empty 0-byte placeholder files exist in root/static: `voice.js`, `static/voice.js`, and stray `c` file (to be cleaned up/populated in Voice Assistant phase; do not delete user files without review).

---

## 8. Database Information

- **Engine:** SQLite (`tina.db`, path configurable via `TINA_DB_PATH`)
- **Tables:**
  - `users` (`id`, `email`, `password_hash`, `name`, `avatar_url`, `google_id`, `created_at`)
  - `chats` (`id`, `user_id`, `title`, `messages`, `created_at`, `updated_at`)
  - `progress` (`user_id`, `item_id`, `completed`, `updated_at`, composite PK `(user_id, item_id)`)
  - `user_settings` (`user_id`, `theme`, `education_level`, `branch`, `preferred_language`, `learning_goals`, `updated_at`)
  - `audit_logs` (`id`, `user_id`, `action`, `details`, `created_at`)
- **Rule:** Never delete or reset `tina.db`; use non-destructive migrations in `db/migrations.py`.

---

## 9. API Integrations

- **Groq API (`groq` SDK):** Text chat & vision image solving.
- **Google OAuth 2.0 (`Authlib`):** Optional user sign-in via OpenID Connect (`https://accounts.google.com/.well-known/openid-configuration`).
- **Public APIs:** Pending Phase 3.

---

## 10. Environment Variables Required (Names Only)

- `FLASK_HOST` (default `127.0.0.1`)
- `PORT` (default `5000`)
- `FLASK_DEBUG` (`0` or `1`)
- `SECRET_KEY` (required strong random secret in production)
- `TINA_DB_PATH` (optional custom SQLite path)
- `SESSION_COOKIE_SECURE` (`0` for local HTTP, `1` for HTTPS)
- `SESSION_LIFETIME_DAYS` (default `7`)
- `GROQ_API_KEY` (required for AI chat & image solver)
- `GROQ_MODEL`
- `GROQ_VERIFY_MODEL`
- `GROQ_VISION_MODEL`
- `AI_TEMPERATURE`
- `MAX_HISTORY_MESSAGES`
- `MAX_QUESTION_LENGTH`
- `GOOGLE_CLIENT_ID` (optional; enables Google Sign-In)
- `GOOGLE_CLIENT_SECRET` (optional; enables Google Sign-In)
- `GOOGLE_REDIRECT_URI` (default `http://127.0.0.1:5000/auth/google/callback`)

---

## 11. Commands to Run & Test

```powershell
# Activate virtual environment & run app
cd C:\Users\banot\tina-edu-tech
.\.venv\Scripts\python.exe app.py

# Run test suite
.\.venv\Scripts\python.exe -m pytest tests -v
```

---

## 12. Testing Status

- **Last Verified:** `19 passed in 9.20s` (`test_phase1.py`, `test_phase2_auth.py`, `test_phase3_apis.py`, `test_phase4_notes.py`).

---

## 13. Latest Modifications

- **Fixed TINA Chat Failure:** Updated deprecated Groq models in `.env` (`llama-3.3-70b-versatile` -> `openai/gpt-oss-20b`, `llama-3.2-11b-vision-preview` -> `qwen/qwen3.8-27b`) and added automatic `NotFoundError` model fallback, 30s timeout, `RateLimitError`/`APITimeoutError`/`APIConnectionError` handling, and per-user AI rate limiting in `app.py`.
- **UI/UX Symbol Repair:** Replaced strange placeholder symbols (`♧`, `▣`, `△`) in `index.html` with clean icons (`🧭`, `💬`, `🔔`, `💡`, `🚀`, `✨`).
- **Expanded Public APIs:** Added Free Dictionary API, GitHub Public Search API, and Spaceflight News API + `GET /api/integrations/health`, and documented all integrations in `API_INTEGRATIONS.md`.

---

## 14. Next Task

1. Implement **Phase 5: Interactive Flowcharts & AI Educational Diagram/Image Generation** (expandable interactive flowcharts for learning paths/algorithms/processes + educational diagram generation).

---

## 15. Important Development Instructions

- Never commit `.env`, `tina.db*`, secrets, or `.venv/`.
- Never reset or destructively modify `tina.db`.
- Preserve all existing working features and test after every milestone.
- Update `PROJECT_STATUS.md` after every major milestone.
