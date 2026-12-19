"""Intent engine extending existing api_manager with JARVIS agent/action intents."""

import re
from typing import Any, Dict, Optional, Tuple

from services.api_manager import api_manager
from services.jarvis.agent_registry import select_agent_for_intent


_MEMORY_RE = re.compile(
    r"\b(remember that|remember my|save to memory|forget that|what do you remember|my memories|update my memory)\b",
    re.I,
)
_VOICE_RE = re.compile(
    r"\b(change voice|voice speed|speaking speed|mute voice|unmute|enable voice|disable voice|wake word|female voice|telugu voice)\b",
    re.I,
)
_DESKTOP_RE = re.compile(
    r"\b(open vs ?code|launch vs ?code|open chrome|open browser app|open folder|organize files|take a screenshot|capture screenshot|launch app|search my files|local files|open notepad|open calculator)\b",
    re.I,
)
_BROWSER_RE = re.compile(
    r"\b(summarize (?:this |the )?(?:url|website|page|link)|browse |open website|monitor website|fill (?:out )?form|navigate to https?://|https?://\S+)\b",
    re.I,
)
_COMMS_RE = re.compile(
    r"\b(send email|draft email|compose email|check (?:my )?gmail|summarize emails|schedule (?:a )?meeting|google calendar|calendar event)\b",
    re.I,
)
_PRODUCTIVITY_RE = re.compile(
    r"\b(remind me|add (?:a )?reminder|my reminders|daily summary|task list|add (?:a )?task|my tasks|deadline|study plan|prioritize tasks|todo)\b",
    re.I,
)
_PRESENTATION_RE = re.compile(
    r"\b(powerpoint|pptx|presentation|slide deck|make slides|create slides|speaker notes|presentation script)\b",
    re.I,
)
_DOCUMENT_RE = re.compile(
    r"\b(summarize (?:this |the )?pdf|analyze pdf|academic report|export report|flowchart|mermaid diagram)\b",
    re.I,
)
_MONITORING_RE = re.compile(
    r"\b(cpu usage|ram usage|memory usage|battery status|disk usage|storage usage|system health|system status|running apps)\b",
    re.I,
)
_IOT_RE = re.compile(
    r"\b(smart light|smart home|turn on (?:the )?lights?|turn off (?:the )?lights?|iot device|iot sensor|thermostat)\b",
    re.I,
)
_CODING_ACTION_RE = re.compile(
    r"\b(review (?:my |this )?code|debug (?:my |this )?code|generate tests|unit tests|git commit|git push|analyze repo|terminal error|architecture)\b",
    re.I,
)
_RESEARCH_RE = re.compile(
    r"\b(fact check|verify sources|compare sources|research report|citation|cite this|deep research|literature review)\b",
    re.I,
)


def classify_jarvis_intent(
    text: str,
    ai_client: Any = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Return intent, parameters, confidence, and selected specialized agent."""
    cleaned = (text or "").strip()
    if not cleaned:
        spec = select_agent_for_intent("general")
        return {"intent": "general", "params": {}, "agent_id": spec.agent_id, "agent_name": spec.name, "source": "rule"}

    # Check high-signal JARVIS operational intents first
    jarvis_rules: Tuple[Tuple[re.Pattern, str], ...] = (
        (_MEMORY_RE, "memory"),
        (_VOICE_RE, "voice"),
        (_DESKTOP_RE, "desktop"),
        (_COMMS_RE, "communication"),
        (_PRESENTATION_RE, "presentation"),
        (_IOT_RE, "iot"),
        (_MONITORING_RE, "monitoring"),
        (_BROWSER_RE, "browser"),
        (_PRODUCTIVITY_RE, "productivity"),
        (_DOCUMENT_RE, "document"),
        (_CODING_ACTION_RE, "coding"),
        (_RESEARCH_RE, "research"),
    )

    for pattern, intent in jarvis_rules:
        if pattern.search(cleaned):
            spec = select_agent_for_intent(intent)
            params: Dict[str, Any] = {}
            if intent == "browser":
                url_match = re.search(r"https?://\S+", cleaned)
                if url_match:
                    params["url"] = url_match.group(0).rstrip(").,;\"'")
            return {
                "intent": intent,
                "params": params,
                "agent_id": spec.agent_id,
                "agent_name": spec.name,
                "source": "jarvis_rule",
            }

    # Fall back to existing api_manager classifier (zero duplication)
    intent, params = api_manager.classify_intent(cleaned, ai_client=ai_client, model=model)
    spec = select_agent_for_intent(intent)
    return {
        "intent": intent,
        "params": params or {},
        "agent_id": spec.agent_id,
        "agent_name": spec.name,
        "source": "api_manager",
    }
