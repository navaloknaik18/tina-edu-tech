# TINA AI — API Setup Guide

TINA AI is designed **free-first**: all core academic, math, chemistry, biology, books/research, tech news, programming documentation, weather/agriculture, educational media, and remote job feeds work **without any API key**.

Optional API keys only unlock AI chat (Groq), YouTube video search, Indian-specific job/news feeds (Adzuna/GNews), or higher rate limits.

---

## 1. Quick Start (Local Development)

1. Navigate to the repository root:
   ```powershell
   cd C:\Users\banot\.gemini\antigravity\scratch\tina-edu-tech
   ```
2. Copy `.env.example` to `.env`:
   ```powershell
   Copy-Item .env.example .env
   ```
3. Edit `.env` (never commit `.env` to Git; it is already listed in `.gitignore`).
4. Install dependencies in a virtual environment (if not already set up):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
5. Start the Flask server:
   ```powershell
   .\.venv\Scripts\python.exe app.py
   ```
6. Open `http://127.0.0.1:5000` in your browser.

---

## 2. Required Key for AI Chatbot & Vision

### Groq API (`GROQ_API_KEY`)
- **Used by:** `/api/chat`, `/api/solve-image`, and Programming Lab AI Coach (`/api/lab/coach`).
- **Setup:**
  1. Sign in at [Groq Console](https://console.groq.com/).
  2. Generate a free API key.
  3. Set `GROQ_API_KEY=your_key_here` in `.env`.
- **Fallback behavior:** If omitted, all external resource tabs (Academic, Jobs, Books, News, Weather, Media, Programming Docs) continue working, while `/api/chat` and `/api/lab/coach` safely return HTTP `503`.

---

## 3. Optional Free-Tier API Keys

| Variable | Provider | Free Tier & Registration | Purpose in TINA |
|---|---|---|---|
| `YOUTUBE_API_KEY` | YouTube Data API v3 | [Google Cloud Console](https://console.cloud.google.com/) (free daily quota) | Strict SafeSearch educational video search in Learning Studio |
| `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` | Adzuna Jobs API | [Adzuna Developer](https://developer.adzuna.com/overview) | Dedicated India (`in`) job & internship listings |
| `AIDEVBOARD_API_KEY` | AI Dev Jobs | [AI Dev Board](https://aidevboard.com/docs) | Stable keyed throttling for AI/ML jobs (optional; keyless works) |
| `GNEWS_API_KEY` | GNews API | [GNews](https://gnews.io/) (100 req/day free) | India-focused tech & education headlines |
| `GITHUB_TOKEN` | GitHub REST API | GitHub Settings → Developer Settings (Personal Access Token) | Raises GitHub repo search limit from 60/hr to 5,000/hr |
| `STACKEXCHANGE_API_KEY` | Stack Exchange API | [Stack Apps](https://stackapps.com/) | Raises Stack Overflow search quota from 300/day to 10,000/day |
| `PEXELS_API_KEY` | Pexels API | [Pexels API](https://www.pexels.com/api/) (200 req/hr free) | Optional stock photography alongside NASA & Wikimedia |
| `NASA_API_KEY` | NASA Open APIs | [api.nasa.gov](https://api.nasa.gov/) | Optional key for future NASA endpoints (NASA Images & POWER are keyless) |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Google OAuth 2.0 | Google Cloud Console | Optional Google Sign-In (local single-user profile works without it) |

---

## 4. Production Security Checklist
- Set `TINA_ENV=production` and a strong random `SECRET_KEY` (app refuses to start in production without `SECRET_KEY`).
- Keep `FLASK_DEBUG=0`.
- Never place API keys in `static/` JavaScript or HTML templates; all external requests are proxied server-side through `services/` and `routes/`.
- Ensure `.env` and `tina.db*` remain excluded by `.gitignore`.
