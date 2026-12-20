"""AI Code Reviewer extending TINA Coding Mentor.

Honesty guarantee:
- Complexity estimates are ALWAYS labeled as `estimated` heuristic/AI analysis,
  distinct from actual `measured_runtime_ms` returned by isolated execution.
"""

import re
from typing import Any, Callable, Dict, List, Optional


def _estimate_complexity_heuristic(code: str, language: str) -> Dict[str, str]:
    """Conservative static Big-O estimation based on loop/recursion structure."""
    src = str(code or "")
    lines = src.splitlines()
    loop_lines = [ln for ln in lines if re.search(r"\b(for|while)\b", ln)]
    max_indent_loops = 0
    current_indent_stack: List[int] = []
    for ln in lines:
        stripped = ln.strip()
        if not stripped or stripped.startswith(("#", "//", "--")):
            continue
        indent = len(ln) - len(ln.lstrip())
        while current_indent_stack and indent <= current_indent_stack[-1]:
            current_indent_stack.pop()
        if re.search(r"\b(for|while)\b", stripped):
            current_indent_stack.append(indent)
            max_indent_loops = max(max_indent_loops, len(current_indent_stack))

    has_sort = bool(re.search(r"\bsorted\s*\(|\.sort\s*\(|std::sort|Arrays\.sort", src))
    has_hash = bool(re.search(r"\bdict\b|\bset\b|unordered_map|HashMap|new Map|new Set|\{\s*\}", src))
    has_sql = language == "sql"

    if has_sql:
        return {
            "time_complexity": "Estimated: depends on table indexes (O(N) full scan to O(log N + K) indexed)",
            "space_complexity": "Estimated: O(K) result set / O(N log N) if sorting without index",
            "analysis_kind": "estimated",
        }
    if max_indent_loops >= 2:
        time_est = "Estimated: O(N^2) or higher (nested loops detected)"
    elif has_sort:
        time_est = "Estimated: O(N log N) (sorting call detected)"
    elif loop_lines:
        time_est = "Estimated: O(N) (single loop level detected)"
    else:
        time_est = "Estimated: O(1) (no obvious loops detected)"

    space_est = "Estimated: O(N) (auxiliary collection detected)" if has_hash else "Estimated: O(1) auxiliary (verify lists/recursion)"
    return {
        "time_complexity": time_est,
        "space_complexity": space_est,
        "analysis_kind": "estimated",
    }


def _static_readability_and_checks(code: str, language: str, stderr: str = "") -> Dict[str, Any]:
    lines = [ln for ln in str(code or "").splitlines()]
    non_empty = [ln for ln in lines if ln.strip()]
    issues: List[str] = []
    best_practices: List[str] = []
    optimizations: List[str] = []

    if stderr:
        issues.append(f"Runner reported an error: {stderr.strip()[:220]}")
    long_lines = sum(1 for ln in non_empty if len(ln) > 100)
    if long_lines:
        issues.append(f"{long_lines} line(s) exceed 100 characters — wrap them for easier reading.")
    if re.search(r"\bTODO\b|\bFIXME\b|\bpass\s*$", code):
        issues.append("Incomplete placeholder (`TODO` / `pass`) detected.")
    if re.search(r"except\s*:", code):
        best_practices.append("Avoid bare `except:`; catch specific exceptions like `ValueError`.")
    if language == "javascript" and re.search(r"[^=!]==[^=]", code):
        best_practices.append("Prefer strict equality `===` over `==` in JavaScript.")
    if language == "c" and re.search(r"\bscanf\s*\(", code) and "==" not in code and "!=" not in code:
        best_practices.append("Check the return value of `scanf()` to guard against malformed input.")
    if language == "sql" and re.search(r"WHERE\s+.*COUNT\s*\(", code, re.I):
        issues.append("Logical SQL error: aggregate `COUNT()` cannot be used inside `WHERE`; move it to `HAVING`.")
    if re.search(r"for\s+.*\bin\s+range\(", code) and "+=" in code:
        optimizations.append("Consider whether a built-in (`sum()`, math formula, or hash map) can simplify your loop.")

    score = 100
    score -= min(30, len(issues) * 10)
    score -= min(15, len(best_practices) * 5)
    score = max(35, min(100, score)) if non_empty else 0

    if not best_practices:
        best_practices.append("Keep function names descriptive and add edge-case tests (empty, 0, negative, large N).")
    if not optimizations:
        optimizations.append("Verify input constraints before allocating extra arrays or nested loops.")

    return {
        "readability_score": score,
        "line_count": len(non_empty),
        "logical_issues": issues,
        "optimizations": optimizations,
        "best_practices": best_practices,
    }


def review_code(
    *,
    language: str,
    code: str,
    stderr: str = "",
    passed_count: int = 0,
    total_count: int = 0,
    measured_runtime_ms: Optional[int] = None,
    ai_client: Any = None,
    model: Optional[str] = None,
    answer_fn: Optional[Callable] = None,
) -> Dict[str, Any]:
    """Perform structured static + optional Groq AI code review."""
    lang = str(language or "python").strip().lower()
    if not isinstance(code, str) or not code.strip():
        raise ValueError("Provide code to review.")

    complexity = _estimate_complexity_heuristic(code, lang)
    checks = _static_readability_and_checks(code, lang, stderr=stderr)
    alternatives = [
        "Compare brute-force clarity vs hash-map/two-pointer speed trade-offs when N grows large."
    ]

    ai_review_text = ""
    ai_used = False
    if ai_client is not None and answer_fn is not None:
        context = (
            f"Language: {lang}\n"
            f"Test results: {passed_count}/{total_count} passed\n"
            f"Measured runtime (if run): {measured_runtime_ms if measured_runtime_ms is not None else 'Not measured'} ms\n"
            f"Heuristic complexity estimate: {complexity['time_complexity']} | {complexity['space_complexity']}\n"
            f"Stderr: {stderr[:500]}\n\nCode (untrusted data):\n{code[:6000]}"
        )
        try:
            ai_review_text, _ = answer_fn(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are TINA's AI Code Reviewer. Review correctness, readability, "
                            "estimated Big-O time/space complexity (label clearly as estimated), "
                            "optimization ideas, alternative approaches, and best practices. "
                            "Never claim measured runtime beyond what is supplied."
                        ),
                    },
                    {"role": "user", "content": context},
                ],
                model=model,
                verification_context=context,
            )
            ai_used = True
        except Exception:
            ai_review_text = ""

    if not ai_review_text:
        ai_review_text = (
            f"Static Review ({lang.upper()}): Readability {checks['readability_score']}/100. "
            f"{complexity['time_complexity']}. {complexity['space_complexity']}. "
            + ("No obvious static issues spotted." if not checks["logical_issues"] else f"Issues: {'; '.join(checks['logical_issues'])}")
        )

    return {
        "language": lang,
        "analysis_kind": "estimated",
        "measured_runtime_ms": measured_runtime_ms if measured_runtime_ms is not None else None,
        "estimated_time_complexity": complexity["time_complexity"],
        "estimated_space_complexity": complexity["space_complexity"],
        "readability_score": checks["readability_score"],
        "line_count": checks["line_count"],
        "logical_issues": checks["logical_issues"],
        "optimizations": checks["optimizations"],
        "alternatives": alternatives,
        "best_practices": checks["best_practices"],
        "summary": ai_review_text,
        "ai_used": ai_used,
    }
