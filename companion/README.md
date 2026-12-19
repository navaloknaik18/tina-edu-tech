# TINA AI — Local Windows 11 Desktop Companion

A secure, outbound-only local companion that connects your Windows 11 PC to TINA without exposing any desktop-control port publicly.

## Security Model
- **No inbound ports:** Polls TINA over outbound HTTPS/localhost only.
- **One-time pairing + HMAC-SHA256:** Every request is signed with timestamp (±300s clock skew) and single-use nonce replay protection.
- **Zero arbitrary shell execution:** Never uses `shell=True`, `cmd`, or PowerShell.
- **Folder containment:** File actions strictly validate `Path.resolve()` inside user-approved `allowed_roots`.
- **Approval-gated sensitive actions:** `open_app`, `open_folder`, `create_folder`, `organize_files`, `launch_script`, and `capture_screenshot` always wait for explicit user approval.

## Setup
```powershell
# Optional hardware telemetry (CPU, RAM, battery)
.\.venv\Scripts\pip.exe install psutil

# 1. Start pairing from TINA (POST /api/companion/pair/start) to get an 8-char code
# 2. Pair this PC
.\.venv\Scripts\python.exe -m companion.tina_companion pair --server http://127.0.0.1:5000 --code YOURCODE

# 3. Run the companion daemon
.\.venv\Scripts\python.exe -m companion.tina_companion run
```
