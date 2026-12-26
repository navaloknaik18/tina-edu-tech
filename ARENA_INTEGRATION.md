# Arena AI Integration (`ARENA_INTEGRATION.md`)

Modular backend & chat UI integration connecting **TINA AI** to the official **Arena AI** API gateway (`https://platform.arena.ai/docs/api`).

> **Security Notice:** Never commit or paste real API keys into code, documentation, logs, browser scripts, or `.env.example`. Always store `ARENA_API_KEY` solely in your local `.env` file or server secret manager. If a key was ever shared in chat or committed, **revoke and rotate it immediately** in the Arena dashboard.

---

## 1. Verified API Capabilities & Limitations

Verified directly against `https://platform.arena.ai/docs/api` (base URL `https://api.arena.ai/v1`):

### Documented Endpoints
| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/v1/models` | Dynamic list of models accessible to your API key |
| `POST` | `/v1/chat/completions` | OpenAI Chat Completions format |
| `POST` | `/v1/responses` (`/compact`) | OpenAI Responses format |
| `POST` | `/v1/messages` (alias `/anthropic/v1/messages`) | Anthropic Messages format |

### Image & Video Generation Limitations
- **Image generation (`text-to-image` / `image editing`):** Dedicated REST endpoints such as `/v1/images/generations` or `/v1/images/edits` are **not** documented on `api.arena.ai/v1`.
- **Video generation (`text-to-video` / `image-to-video`):** Dedicated REST endpoints and async job-polling schemas (such as `/v1/videos`) are **not** documented on `api.arena.ai/v1`.
- Models shown on Arena's public **web evaluation arenas/leaderboards** are **not** automatically available as programmatic media-generation REST APIs.
- **TINA's contract:** When Arena does not expose a verified media generation API, TINA returns HTTP `501` (`code: "capability_unavailable"`), never fabricates endpoints, never pretends text output is an image/video, never displays fake progress bars or download links, and never silently substitutes another provider.
- The chat Creative Menu provides an explicit user-clicked button (**Use TINA Free Image Provider**) to switch to TINA's existing separate chatbox image generator if desired.

### Rate Limits & Pricing
- Documented account-wide limits: **4,800 RPM**, **4,000,000 TPM**, **40 RPS**.
- Exceeding limits returns `HTTP 429` with a `Retry-After` header (honored by `ArenaClient`'s cooldown).
- Billing is pay-as-you-go at provider list pricing with no markup; failed requests prior to generation are not billed.

---

## 2. Architecture

```text
services/arena/
  __init__.py          # Package exports
  exceptions.py        # Typed ArenaError hierarchy & secret redaction helper
  client.py            # HTTPS-only Bearer client, retries, timeouts, TTL cache
  models.py            # Dynamic GET /v1/models parsing & capability classification
  image_generation.py  # Validation, capability gate, DB persistence, future hook
  video_generation.py  # Validation, capability gate, job/history lookup, future hook

routes/arena.py        # Flask blueprint (/api/arena/*) with CSRF & user isolation
static/arena_studio.js # Creative mode tabs (AI Chat / Generate Image / Generate Video)
templates/pages/assistant.html  # Creative studio bar integrated into existing chat UI
templates/pages/studio.html     # Live Arena gateway status card
db/migrations.py       # Non-destructive additive table: arena_media_jobs
```

### TINA Backend Routes
| Method | Route | Description |
| :--- | :--- | :--- |
| `GET` | `/api/arena/status` | Safe config & discovery snapshot (never exposes API key) |
| `GET` | `/api/arena/models` | Dynamically queries `GET /v1/models` (`?refresh=1` bypasses cache) |
| `GET` | `/api/arena/capabilities` | Supported vs. unavailable capability matrix & limitations |
| `POST` | `/api/arena/images/generate` | Validates prompt/optional image upload; returns `501` honestly until verified API exists |
| `POST` | `/api/arena/videos/generate` | Validates prompt/optional image upload; returns `501` honestly until verified API exists |
| `GET` | `/api/arena/videos/jobs/<id>` | User-scoped job status record for future async video polling |
| `GET` | `/api/arena/history` | User-scoped Arena media history (`?type=image|video`) |
| `GET` | `/api/arena/media/<id>` | User-scoped media delivery (`?download=1` adds attachment header) |

---

## 3. Environment Configuration

Copy `.env.example` to `.env` (which is git-ignored) and set your key locally:

```env
ARENA_API_KEY=
ARENA_API_BASE_URL=https://api.arena.ai/v1
ARENA_TIMEOUT_SECONDS=20
ARENA_MAX_RETRIES=2
ARENA_MODELS_CACHE_TTL=300
```

All Arena calls execute server-side in Flask. Credentials are never placed in HTML, JavaScript, browser responses, logs, or error messages.

---

## 4. Existing Functionality Preserved

- Groq AI chat & SSE streaming (`/api/chat`, `/api/chat/stream`)
- Existing chat image generation (`/api/chat/generate-image`, `/api/chat/images/<id>`)
- Saved chat history, authentication, Google OAuth, and CSRF protection
- Coding Practice, Programming Lab, Career Roadmaps, Notes, and Integrations
- Female voice playback, speech sanitization, and continuous voice mode
- Dark & light themes and responsive layouts

---

## 5. Installation & Local Verification

```bash
pip install -r requirements.txt
# Copy .env.example to .env and configure ARENA_API_KEY locally
python app.py
```

Open `http://127.0.0.1:5000/assistant` and use the **AI Chat / Generate Image / Generate Video** mode tabs above the composer, or open `http://127.0.0.1:5000/studio` to inspect the **Arena AI Gateway** status card.

---

## 6. Automated Testing

All automated tests mock external HTTP calls and never spend real API credits:

```bash
pytest tests/test_arena_integration.py -v
pytest tests --ignore=tests/verify_live_apis.py -p no:cacheprovider -q
```

---

## 7. Deployment Configuration (e.g., Render)

Set these as server-side environment variables in your host dashboard (do **not** modify production automatically or commit `.env`):
- `ARENA_API_KEY` (secret)
- `ARENA_API_BASE_URL=https://api.arena.ai/v1`
- `ARENA_TIMEOUT_SECONDS=20`
- `ARENA_MAX_RETRIES=2`
- `ARENA_MODELS_CACHE_TTL=300`

---

## 8. Known Issues & Future Readiness

- Once Arena AI officially publishes REST schemas for image generation, image editing, or async text/image-to-video generation:
  1. Confirm the exact request/response schema and output modalities from `GET /v1/models`.
  2. Implement `_dispatch_verified_image_generation()` in `services/arena/image_generation.py` and/or `_dispatch_verified_video_generation()` in `services/arena/video_generation.py`.
  3. Reuse the existing `arena_media_jobs` table and `/api/arena/media/<id>` delivery routes without changing the frontend contract.
