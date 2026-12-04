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

Learning-profile context is opt-in and disabled by default. When enabled, the chat service uses the saved education level, branch, preferred language, and goals to adapt its explanations. Turning it off removes that context on the next request.

## Reference repository policy

Three.js, React Three Rapier, React Postprocessing, Blender MCP, Librosa, Shotcut, REA, and ECC are not runtime dependencies in this first slice. The ambiguous names “Pixelflex,” “Claude animation base,” “Lemo Opus/OpusCar,” “Opus 5.5 videos,” and “Opus video prompts” need exact project identification before any integration; similarly named repositories must not be guessed. Reassess each named reference only when its matching feature is scheduled.
