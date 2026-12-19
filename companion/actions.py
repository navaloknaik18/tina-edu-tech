"""Strict allowlist action executor for the Windows 11 Desktop Companion.

Security guarantees:
- NO arbitrary shell / cmd / PowerShell execution (shell=False everywhere).
- All file operations strictly resolve inside user-approved `allowed_roots`.
- Only explicitly allowlisted applications and scripts can be launched.
"""

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List

from companion.monitor import collect_snapshot

APP_COMMANDS: Dict[str, List[str]] = {
    "vscode": ["code"],
    "chrome": ["chrome"],
    "edge": ["msedge"],
    "firefox": ["firefox"],
    "explorer": ["explorer.exe"],
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
}

MAX_READ_BYTES = 128 * 1024  # 128 KB safe read cap


def resolve_safe_path(raw_path: str, allowed_roots: List[str]) -> Path:
    """Resolve a path and enforce strict containment inside user-allowed root folders."""
    if not raw_path or not isinstance(raw_path, str):
        raise ValueError("A valid path is required.")
    if not allowed_roots:
        raise PermissionError("No allowed root folders are configured for this companion.")

    target = Path(raw_path).expanduser().resolve()
    for root in allowed_roots:
        root_resolved = Path(root).expanduser().resolve()
        try:
            target.relative_to(root_resolved)
            return target
        except ValueError:
            continue
    raise PermissionError("Access denied: path is outside the user-approved folders.")


def execute_action(
    action_type: str,
    params: Dict[str, Any],
    *,
    allowed_roots: List[str],
    approved_scripts: Dict[str, str] | None = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    action = str(action_type or "").strip().lower()

    if action == "system_status":
        return collect_snapshot()

    if action == "list_files":
        folder = resolve_safe_path(params.get("path", ""), allowed_roots)
        if not folder.is_dir():
            raise ValueError("Target path is not a directory.")
        entries = []
        for entry in sorted(folder.iterdir(), key=lambda p: p.name.lower())[:100]:
            entries.append({
                "name": entry.name,
                "is_dir": entry.is_dir(),
                "size": entry.stat().st_size if entry.is_file() else None,
            })
        return {"path": str(folder), "entries": entries}

    if action == "search_files":
        folder = resolve_safe_path(params.get("path", ""), allowed_roots)
        query = str(params.get("query", "")).strip().lower()
        if not query:
            raise ValueError("Provide a filename query.")
        matches = []
        for root, _, files in os.walk(folder):
            for fname in files:
                if query in fname.lower():
                    matches.append(str(Path(root) / fname))
                    if len(matches) >= 50:
                        return {"query": query, "matches": matches}
        return {"query": query, "matches": matches}

    if action == "read_document":
        doc = resolve_safe_path(params.get("path", ""), allowed_roots)
        if not doc.is_file():
            raise ValueError("Target file does not exist.")
        if doc.stat().st_size > MAX_READ_BYTES:
            raise ValueError("File exceeds the 128 KB safe preview limit.")
        content = doc.read_text(encoding="utf-8", errors="replace")
        return {"path": str(doc), "content": content}

    if action == "create_folder":
        folder = resolve_safe_path(params.get("path", ""), allowed_roots)
        if not dry_run:
            folder.mkdir(parents=True, exist_ok=True)
        return {"path": str(folder), "created": not dry_run}

    if action == "organize_files":
        folder = resolve_safe_path(params.get("path", ""), allowed_roots)
        if not folder.is_dir():
            raise ValueError("Target path is not a directory.")
        planned = []
        for item in folder.iterdir():
            if not item.is_file():
                continue
            ext = (item.suffix.lstrip(".") or "misc").lower()
            dest_dir = resolve_safe_path(str(folder / ext), allowed_roots)
            dest = dest_dir / item.name
            planned.append({"from": str(item), "to": str(dest)})
            if not dry_run:
                dest_dir.mkdir(exist_ok=True)
                shutil.move(str(item), str(dest))
        return {"folder": str(folder), "moved": planned, "dry_run": dry_run}

    if action == "open_app":
        app_name = str(params.get("app", "")).strip().lower()
        cmd = APP_COMMANDS.get(app_name)
        if not cmd:
            raise PermissionError(f"App '{app_name}' is not allowlisted.")
        if not dry_run:
            subprocess.Popen(cmd, shell=False)
        return {"app": app_name, "launched": not dry_run}

    if action == "open_folder":
        folder = resolve_safe_path(params.get("path", ""), allowed_roots)
        if not folder.is_dir():
            raise ValueError("Target path is not a directory.")
        if not dry_run:
            subprocess.Popen(["explorer.exe", str(folder)], shell=False)
        return {"path": str(folder), "opened": not dry_run}

    if action == "launch_script":
        script_name = str(params.get("script_name", "")).strip()
        scripts = approved_scripts or {}
        if script_name not in scripts:
            raise PermissionError(f"Script '{script_name}' is not in the approved local script registry.")
        script_path = resolve_safe_path(scripts[script_name], allowed_roots)
        if not script_path.is_file():
            raise ValueError("Approved script file was not found.")
        if not dry_run:
            subprocess.Popen(["python", str(script_path)], shell=False)
        return {"script_name": script_name, "launched": not dry_run}

    if action == "capture_screenshot":
        raise PermissionError("Screenshot capture requires explicit local GUI permission plugin.")

    raise PermissionError(f"Action '{action}' is forbidden or unsupported.")
