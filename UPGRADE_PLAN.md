# TINA AI upgrade plan

## Repository audit

- Upstream: `navaloknaik18/tina-edu-tech`, checked out from `main` on 2026-12-04.
- Upgrade work is isolated on `codex/tina-upgrade`; the cloned checkout was clean before changes.
- Architecture: Flask serves a single HTML page and stylesheet; browser JavaScript calls Flask JSON endpoints. SQLite setup and migrations live in `db/`; authentication endpoints are in `routes/auth.py`.
- Existing working areas visible in the code: Groq text and image chat, saved chat sessions, Google OAuth when configured, profile/learning settings, export/delete-data actions, career roadmaps, roadmap task progress, dark/light themes, and mobile navigation.
- There is no React build system, separate frontend, code execution sandbox, lab engine, notes module, AI Studio provider, voice service wiring in the page, or hackathon module in the current app. The supplied requirements describe future scope, not existing capability.
- `requirements.txt` is intentionally small (Flask, Groq, Pillow, Authlib, requests, and runtime utilities). Keep this Flask application and SQLite store as the baseline; introduce dependencies only for a concrete feature.
- The repository has no README. `.env.example` documents Groq and optional Google OAuth. `.gitignore` excludes `.env`, the SQLite database, and backups. No database files or local configuration were copied into the upgrade checkout.

## Upgrade sequence

1. **Audit and safety baseline:** preserve the existing branch and local data; document routes, modules, configuration, and gaps.
2. **Architecture plan:** retain Flask/SQLite first; add migrations for new persisted user data; keep credentials server-side.
3. **Reference assessment:** inspect only references with a clear purpose and compatible license. Treat REA as visual inspiration only. Do not add large unrelated repositories or tools to the runtime.
4. **Home experience:** improve the student feed while reusing existing chat, roadmap, and progress endpoints. Saved feed items start as a browser-local convenience; move them to per-user storage when account sync is implemented.
5. **Chat and voice:** make chat history/session behavior explicit, add consent-based learning memory, then add speech controls behind a provider/browser capability check.
6. **Shared learning profile:** connect roadmap and future lab activity to progress using migrations and service functions.
7. **Learning labs:** build exercises and safe simulations; code execution requires a separately isolated runner, never the Flask process.
8. **AI Studio:** connect image/video generation only when a provider is configured, with clear capability and cost handling.
9. **Hackathons:** use official feeds/sites; prepare drafts and checklists, with student review before any submission.
10. **Security and privacy:** review authentication/session defaults, ownership checks, upload validation, rate limits, and data controls as features are added.
11. **Verification and deployment:** verify each changed route and screen, then document configuration and deployment steps.

## First implementation slice

The home page gains a learning feed tied to the existing assistant and roadmap screens. Feed bookmarks persist in the current browser via `localStorage`, with saved items available to reopen as chat prompts. This avoids claiming account synchronization before a bookmark API and migration exist.

The first connected module is My Notes: SQLite storage, owner-scoped CRUD endpoints, CSRF protection, account export/delete integration, and a responsive editor. Students can explicitly send the open note to the existing TINA chat for help reviewing it. Chat responses also have browser speech playback controls (listen, pause, resume, stop) using the saved language preference; available voices depend on the student's operating system and browser, so this does not yet guarantee a particular voice style.

## Implemented student modules

- **Progress:** weekly/monthly completion events are recorded only when a roadmap checkbox changes. Historical checkbox states contribute to current roadmap totals, but are not backfilled as recent activity. Lab activities are shown separately. No time-spent or streak values are inferred.
- **Programming Lab:** starter exercises and saved code are user-scoped. Hints and error explanations use the configured assistant and treat submitted code as untrusted text. The app intentionally has no code execution route. Before enabling Run, deploy a separately managed runner with per-job containers or microVMs, strict CPU/memory/time limits, no network access, read-only base images, short-lived storage, and an explicit language allowlist; do not move execution into Flask.
- **Physics and Chemistry:** calculations use fixed, validated models and bounded values; chemistry is limited to symbolic examples and atomic structure. Physics exploration is clearly labeled as student-marked. Correct chemistry checks and explored simulations feed the progress dashboard.
- **AI Studio:** image generation uses a provider adapter and stays unavailable unless `TINA_IMAGE_PROVIDER=openai` and a server-side `OPENAI_API_KEY` are configured. The key never reaches browser JavaScript. Requests are fixed to one low-quality square image and capped at three per user per rolling 24 hours; failed provider requests also use a slot. The optional provider request may incur charges and prompts are sent to that provider. Video is explicitly unavailable because no video adapter is connected. The model default is configurable because provider model availability changes.
- **Learning video discovery:** the home page has an original cinematic carousel layout for learning videos. It uses the YouTube Data API only after an explicit search, requests strict SafeSearch-filtered embeddable video results, and opens them on YouTube. A server-side `YOUTUBE_API_KEY` is required. TINA stores only search-use timestamps to enforce per-student and application-wide quotas; it does not retain search terms.
- **Hackathons:** source cards point to official MLH, Devpost, and NASA Space Apps discovery pages. Students manually save an event link and prepare a local TINA draft/checklist. Links are restricted to those secure source domains. TINA does not submit forms, accept terms, or upload files. Verify each event's age/eligibility rules, dates, time zone, and terms on its official page; a current year listing may already be closed.

## Configuration and security notes

Development creates a random session secret if `SECRET_KEY` is omitted, which invalidates sessions after an app restart. Production refuses to start without an explicit `SECRET_KEY` and marks session cookies Secure. For image generation, set `TINA_IMAGE_PROVIDER=openai`, `OPENAI_API_KEY`, and optionally `OPENAI_IMAGE_MODEL` in the server environment; leave the provider set to `none` to disable it. For learning video search, configure `YOUTUBE_API_KEY` on the server after enabling YouTube Data API v3 in a Google Cloud project. Restrict the key to the YouTube Data API and the deployed server where possible. Existing Groq chat/image understanding and Google sign-in also require their respective credentials. Never commit `.env` or provider keys.

New saved opportunity drafts, coding work, lab activity, and image request counts are included in the appropriate user-scoped storage, export, and account deletion paths. Image bytes are returned to the browser for download and are not persisted by TINA. Static official source pages are linked directly; event listings are not scraped, so TINA does not claim a deadline or eligibility is verified for any saved event.

## Verification

The Flask route suite covers progress event history, student ownership, runner unavailability, lab validation, AI provider configured/unconfigured behavior, image usage limits, and hackathon draft/checklist routes. The branch is not merged or published.

Learning-profile context is opt-in and disabled by default. When enabled, the chat service uses the saved education level, branch, preferred language, and goals to adapt its explanations. Turning it off removes that context on the next request.

## Reference repository policy

Three.js, React Three Rapier, React Postprocessing, Blender MCP, Librosa, Shotcut, REA, and ECC are not runtime dependencies in this first slice. The ambiguous names “Pixelflex,” “Claude animation base,” “Lemo Opus/OpusCar,” “Opus 5.5 videos,” and “Opus video prompts” need exact project identification before any integration; similarly named repositories must not be guessed. Reassess each named reference only when its matching feature is scheduled.
