"""Isolated code execution coordinator and real test-case evaluation engine.

Security invariants:
- NEVER executes student code inside the Flask server process.
- Python runs in browser Pyodide (WASM Web Worker).
- JavaScript runs in an isolated browser Web Worker (timeout-terminated, no DOM).
- SQL runs in browser sql.js (in-memory SQLite WASM, never touches backend tina.db).
- Compiled languages (C, C++, Java) dispatch ONLY to an explicitly configured
  external sandbox (e.g., Piston API via CODING_EXECUTION_PROVIDER_URL) with strict
  timeout, memory, and output caps.
"""

import os
import re
from typing import Any, Dict, List, Optional

import requests

from services.automation.browser_agent import UnsafeURLError, validate_public_url
from services.coding.curriculum import LANGUAGES

MAX_CODE_CHARS = 12000
MAX_STDIN_CHARS = 4000
MAX_OUTPUT_CHARS = 8000
REMOTE_TIMEOUT_SECONDS = 10


def _provider_url() -> str:
    return os.getenv("CODING_EXECUTION_PROVIDER_URL", "").strip()


def get_runner_capabilities() -> Dict[str, Any]:
    remote_url = _provider_url()
    remote_configured = bool(remote_url)
    return {
        "in_flask_execution": False,
        "browser_sandboxes": {
            "python": {"engine": "pyodide", "available": True, "isolated": True},
            "javascript": {"engine": "web_worker", "available": True, "isolated": True},
            "sql": {"engine": "sqljs_wasm", "available": True, "isolated": True},
        },
        "remote_sandbox": {
            "languages": ["c", "cpp", "java"],
            "available": remote_configured,
            "provider": "piston-compatible" if remote_configured else "none",
            "reason": None
            if remote_configured
            else "Set CODING_EXECUTION_PROVIDER_URL to a Piston-compatible sandbox to run C, C++, and Java remotely. AI Mentor static review & debugging work immediately.",
        },
    }


def _normalize_output(text: str) -> str:
    lines = [line.rstrip() for line in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return "\n".join(lines).strip()


def evaluate_test_results(
    expected_cases: List[Dict[str, Any]],
    submitted_results: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Verify actual execution outputs against authoritative server-side test cases.

    Never trusts client-supplied `passed=True` booleans — always compares stdout!
    """
    if not expected_cases:
        return {
            "evaluated": False,
            "passed_count": 0,
            "total_count": 0,
            "status": "attempted",
            "details": [],
        }

    by_id = {str(item.get("id", "")): item for item in (submitted_results or []) if isinstance(item, dict)}
    passed_count = 0
    details = []

    for tc in expected_cases:
        tc_id = tc["id"]
        expected_norm = _normalize_output(tc.get("expected", ""))
        submitted = by_id.get(tc_id)
        if not submitted:
            details.append({
                "id": tc_id,
                "hidden": bool(tc.get("hidden")),
                "passed": False,
                "actual": "",
                "expected": "(hidden)" if tc.get("hidden") else expected_norm,
                "error": "Test case was not executed.",
            })
            continue

        actual_norm = _normalize_output(submitted.get("stdout", ""))
        stderr = str(submitted.get("stderr", "") or "")[:600]
        is_pass = not stderr and actual_norm == expected_norm
        if is_pass:
            passed_count += 1
        details.append({
            "id": tc_id,
            "hidden": bool(tc.get("hidden")),
            "passed": is_pass,
            "actual": "(hidden)" if tc.get("hidden") else actual_norm[:400],
            "expected": "(hidden)" if tc.get("hidden") else expected_norm[:400],
            "error": stderr,
        })

    total = len(expected_cases)
    status = "solved" if passed_count == total else ("partial" if passed_count > 0 else "failed")
    return {
        "evaluated": True,
        "passed_count": passed_count,
        "total_count": total,
        "status": status,
        "details": details,
    }


def execute_remote(
    language_id: str,
    code: str,
    stdin_input: str = "",
) -> Dict[str, Any]:
    """Dispatch ONLY compiled/remote languages to a configured Piston-compatible sandbox."""
    lang_id = str(language_id or "").strip().lower()
    lang = LANGUAGES.get(lang_id)
    if not lang:
        raise ValueError(f"Unsupported language '{lang_id}'.")

    if lang["runner_type"] != "remote_sandbox":
        return {
            "executed": False,
            "delegate_to_browser": True,
            "runner_type": lang["runner_type"],
            "language": lang_id,
            "stdout": "",
            "stderr": "",
            "runtime_ms": 0,
            "message": f"{lang['name']} executes inside your browser's isolated {lang['runner_label']}.",
        }

    if not isinstance(code, str) or not code.strip():
        raise ValueError("Code cannot be empty.")
    if len(code) > MAX_CODE_CHARS:
        raise ValueError(f"Code exceeds the {MAX_CODE_CHARS} character limit.")
    if len(stdin_input or "") > MAX_STDIN_CHARS:
        raise ValueError(f"Input exceeds the {MAX_STDIN_CHARS} character limit.")

    remote_url = _provider_url()
    if not remote_url:
        return {
            "executed": False,
            "delegate_to_browser": False,
            "runner_type": "remote_sandbox",
            "language": lang_id,
            "stdout": "",
            "stderr": "",
            "runtime_ms": 0,
            "error": (
                f"Remote sandbox execution for {lang['name']} is not configured on this server. "
                "Set CODING_EXECUTION_PROVIDER_URL (Piston-compatible) in .env to compile and run "
                f"{lang['name']} code remotely. You can still use TINA Coding Mentor to debug, review, and learn!"
            ),
        }

    # SSRF guard on configured remote runner URL
    try:
        safe_url = validate_public_url(remote_url, resolve_dns=True)
    except UnsafeURLError as exc:
        raise ValueError(f"Configured execution provider URL is unsafe: {exc}") from exc

    payload = {
        "language": lang["piston_lang"],
        "version": "*",
        "files": [{"name": f"main.{lang['ext']}", "content": code}],
        "stdin": stdin_input or "",
        "compile_timeout": 8000,
        "run_timeout": 4000,
        "compile_memory_limit": 256 * 1024 * 1024,
        "run_memory_limit": 128 * 1024 * 1024,
    }
    headers = {"Content-Type": "application/json"}
    api_key = os.getenv("CODING_EXECUTION_API_KEY", "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    resp = requests.post(safe_url, json=payload, headers=headers, timeout=REMOTE_TIMEOUT_SECONDS)
    resp.raise_for_status()
    data = resp.json() if isinstance(resp.json(), dict) else {}
    compile_out = data.get("compile") or {}
    run_out = data.get("run") or {}

    if compile_out.get("code", 0) not in (0, None):
        return {
            "executed": True,
            "language": lang_id,
            "stdout": str(compile_out.get("stdout", ""))[:MAX_OUTPUT_CHARS],
            "stderr": str(compile_out.get("stderr") or compile_out.get("output") or "Compilation failed.")[:MAX_OUTPUT_CHARS],
            "exit_code": compile_out.get("code", 1),
            "runtime_ms": 0,
            "stage": "compile",
        }

    stdout = str(run_out.get("stdout", ""))[:MAX_OUTPUT_CHARS]
    stderr = str(run_out.get("stderr", ""))[:MAX_OUTPUT_CHARS]
    return {
        "executed": True,
        "language": lang_id,
        "stdout": stdout,
        "stderr": stderr,
        "exit_code": run_out.get("code", 0),
        "runtime_ms": int(run_out.get("time_ms") or 0),
        "stage": "run",
    }
