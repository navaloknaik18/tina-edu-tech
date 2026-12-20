# PROJECT_STATUS.md — TINA AI Platform

> Living status handoff for **TINA AI** (`https://tina.edu.tech` · `https://github.com/navaloknaik18/tina-edu-tech`).  
> Active integration branch: `feat/jarvis-ultimate` (PR #3 targeting `main` at `42f2fc8`).  
> Backup archive preserved at `origin/backup/local-main-after-force` (`f997488`).

## 1. Architecture Summary
- **Backend:** Python 3.13, Flask 3.1, SQLite (WAL + foreign keys, **33 tables**), Gunicorn (`render.yaml`), Authlib (Google OAuth 2.0), Groq SDK, Pillow, cryptography (Fernet).
- **Frontend:** Existing Jinja2 multi-page portal (`templates/base.html` + 17 pages), legacy single-page workspace at `/classic`, `static/portal.css`, `static/portal.js`, `static/voice.js`, `static/jarvis.js`.
- **Unified Assistant Engine:** Single `/api/chat` interface integrates Groq educational chat, native image generation, honest video-unavailable notice, AND JARVIS multi-agent task orchestration (`orchestrator.orchestrate_request`) with persistent approvals and audit logs.
- **Blueprints (15):** `ai_studio`, `auth`, `automation`, `coding_lab`, `coding_practice`, `companion`, `discovery`, `hackathons`, `integrations`, `jarvis`, `learning_labs`, `learning_tools`, `notes`, `productivity`, `voice`.

## 2. Feature Status
### Completed & Tested
- Core AI chat + 2-pass verification + vision (`/api/solve-image`) + native chat image generation (Pollinations default + fallbacks).
- Unified TINA + JARVIS chat orchestration (`/api/chat` + `/api/jarvis/*`) with persistent tasks, approvals, notifications, and opt-in personal memory.
- Natural female voice assistant (`en-IN-NeerjaExpressiveNeural` & `te-IN-ShrutiNeural` defaults via optional `edge-tts` + ranked female browser fallback, speed/volume, pause/resume/stop/interrupt, continuous conversation toggle, wake word, animated HUD).
- 12 specialized least-privilege agents with explicit tool allowlists and structured logging.
- Standalone Windows 11 Desktop Companion (`companion/`) with outbound HMAC-SHA256 polling, replay protection, Fernet-encrypted secrets, root containment, and zero shell execution.
- SSRF-safe browser fetch, HTML extraction, summarization, website monitors, and approval gates (`routes/automation.py`).
- Student learning tools: Study Notes CRUD + AI generation (`POST /api/notes/generate`), Mermaid flowcharts (`/api/learning/flowchart`), AI quizzes (`/api/learning/quiz`), PDF parser/Q&A endpoint (`/api/learning/pdf`, optional `pypdf`), Programming/Physics/Chemistry labs, Progress tracking.
- Career center: 6 roadmaps (`aiml`, `fullstack`, `software`, `cybersecurity`, `agriculture`, `bba`), resume skill-gap analyzer (`/api/careers/analyze-resume`), verified remote job feeds, Hackathon planner.
- Productivity suite: daily tasks, reminders, daily summary, and local-only email drafts (`/api/productivity/*` — never auto-sends).
- **TINA AI Coding Practice Agent (`/coding-practice` & `/api/coding/*`):** 6 languages (`Python`, `C`, `C++`, `Java`, `JavaScript`, `SQL`), 6 modes (`Learn`, `Practice`, `Debug`, `Challenge`, `Interview`, `Projects`), syntax-highlighted editor, isolated browser execution (JS Web Worker, lazy Pyodide, lazy `sql.js`), optional remote Piston sandbox for C/C++/Java, real output/test-case verification (server never trusts spoofed `passed=True`), progressive hints, adaptive TINA Coding Mentor, weak-topic analytics, project milestones, and achievements. Preserves `/programming-lab` untouched.
- **Render Blueprint (`render.yaml`) and `API_INTEGRATIONS.md`.**

### Honestly Incomplete / Provider-Gated
- **Video generation:** Not connected (no free video API configured); `/api/chat` and `/api/studio/status` explicitly report unavailability.
- **Gmail / Google Calendar live OAuth sync:** Not wired (local-only email drafts and reminders work today).
- **PowerPoint `.pptx` file export:** Slide outlines work via `PresentationAgent`; binary `.pptx` export requires future `python-pptx` adapter.
- **Interactive Playwright browser sessions:** Optional (`playwright` not installed); SSRF-safe fetch/summarize/monitor work keyless.
- **Smart home / IoT hardware control:** Registry/approval design ready; physical device drivers not connected.
- **Neural TTS (`edge-tts`), `psutil`, `pypdf`:** Listed in `requirements-optional.txt`; graceful fallbacks run when omitted.
- **Dedicated UI pages for Productivity/Companion/Quiz:** APIs are live and tested; UI preservation intentionally kept changes minimal on `/assistant`, `/notes`, and `/settings`.
- **In-Flask code execution:** Intentionally disabled on `/programming-lab` for security (requires an external isolated sandbox runner).

## 3. Rollback Plan (Production)
- **GitHub `main` rollback:** `origin/backup/github-main-before-force` (`42f2fc8`) and `origin/backup/local-main-after-force` (`f997488`) are preserved.
- **Database safety:** All schema additions use `CREATE TABLE IF NOT EXISTS` and conditional `ALTER TABLE`. Back up `tina.db` before upgrading production.
