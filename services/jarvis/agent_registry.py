"""Declarative registry of the 12 specialized TINA JARVIS agents and tool allowlists."""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class AgentSpec:
    agent_id: str
    name: str
    description: str
    intents: Tuple[str, ...]
    allowed_tools: Tuple[str, ...]
    risk_ceiling: str  # "read" | "write" | "sensitive"
    phase: int
    available: bool = True
    metadata: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        return {
            "id": self.agent_id,
            "name": self.name,
            "description": self.description,
            "intents": list(self.intents),
            "allowed_tools": list(self.allowed_tools),
            "risk_ceiling": self.risk_ceiling,
            "phase": self.phase,
            "available": self.available,
        }


AGENTS: Dict[str, AgentSpec] = {
    "main_jarvis": AgentSpec(
        agent_id="main_jarvis",
        name="Main JARVIS Agent",
        description="Central planner, conversational coordinator, and multi-step workflow orchestrator.",
        intents=("general", "memory", "plan"),
        allowed_tools=("chat_llm", "memory_read", "memory_propose", "task_plan", "notify"),
        risk_ceiling="write",
        phase=2,
    ),
    "voice": AgentSpec(
        agent_id="voice",
        name="Voice Agent",
        description="Manages natural female English/Telugu TTS, STT transcripts, and voice preferences.",
        intents=("voice",),
        allowed_tools=("voice_tts", "voice_stt", "voice_prefs"),
        risk_ceiling="read",
        phase=3,
    ),
    "research": AgentSpec(
        agent_id="research",
        name="Research Agent",
        description="Synthesizes multi-source web, academic, news, and citation-backed research.",
        intents=("news", "books", "research"),
        allowed_tools=("search_news", "search_books", "search_academic", "web_summarize", "cite"),
        risk_ceiling="read",
        phase=4,
    ),
    "coding": AgentSpec(
        agent_id="coding",
        name="Coding Agent",
        description="Explains, debugs, reviews, tests, and architects software without unsafe execution.",
        intents=("programming", "coding"),
        allowed_tools=("search_programming", "chat_llm", "code_review", "repo_read", "git_propose"),
        risk_ceiling="sensitive",
        phase=4,
    ),
    "education": AgentSpec(
        agent_id="education",
        name="Education Agent",
        description="B.Tech, agriculture, math, science, chemistry, biology, and virtual lab tutoring.",
        intents=("academic", "math", "chemistry", "biology", "education", "weather"),
        allowed_tools=("search_academic", "math_eval", "search_weather", "search_media", "chat_llm"),
        risk_ceiling="read",
        phase=2,
    ),
    "career": AgentSpec(
        agent_id="career",
        name="Career Agent",
        description="Roadmaps, internships, jobs, resume analysis, and interview preparation.",
        intents=("career",),
        allowed_tools=("search_jobs", "roadmap_read", "chat_llm"),
        risk_ceiling="read",
        phase=2,
    ),
    "browser": AgentSpec(
        agent_id="browser",
        name="Browser Agent",
        description="Safe website navigation, extraction, summarization, and monitored research.",
        intents=("browser",),
        allowed_tools=("web_fetch", "web_summarize", "web_monitor", "form_assist"),
        risk_ceiling="sensitive",
        phase=6,
    ),
    "desktop": AgentSpec(
        agent_id="desktop",
        name="Desktop Agent",
        description="Dispatches explicitly approved actions to the paired Windows 11 local companion.",
        intents=("desktop",),
        allowed_tools=("companion_open_app", "companion_list_files", "companion_read_file", "companion_organize", "companion_screenshot"),
        risk_ceiling="sensitive",
        phase=5,
    ),
    "productivity": AgentSpec(
        agent_id="productivity",
        name="Productivity Agent",
        description="Daily tasks, reminders, calendar scheduling, study plans, and summaries.",
        intents=("productivity", "communication"),
        allowed_tools=("notes_read", "notes_write", "task_plan", "task_manage", "reminder_manage", "calendar_propose", "email_draft"),
        risk_ceiling="sensitive",
        phase=7,
    ),
    "document": AgentSpec(
        agent_id="document",
        name="Document Agent",
        description="Document/PDF understanding, report generation, and knowledge extraction.",
        intents=("document", "media", "image_generate"),
        allowed_tools=("doc_extract", "image_generate", "search_media", "chat_llm"),
        risk_ceiling="write",
        phase=8,
    ),
    "presentation": AgentSpec(
        agent_id="presentation",
        name="Presentation Agent",
        description="Creates PowerPoint decks, speaker notes, scripts, and voice slide control.",
        intents=("presentation",),
        allowed_tools=("pptx_generate", "notes_generate", "chat_llm"),
        risk_ceiling="write",
        phase=8,
    ),
    "monitoring": AgentSpec(
        agent_id="monitoring",
        name="System Monitoring Agent",
        description="Tracks local device health, CPU/RAM/storage/battery, and IoT readiness status.",
        intents=("monitoring", "iot"),
        allowed_tools=("system_status_read", "iot_status_read", "iot_command_propose"),
        risk_ceiling="sensitive",
        phase=10,
    ),
}

INTENT_TO_AGENT: Dict[str, str] = {
    intent: spec.agent_id
    for spec in AGENTS.values()
    for intent in spec.intents
}


def list_agents() -> List[Dict[str, object]]:
    return [spec.to_dict() for spec in AGENTS.values()]


def get_agent(agent_id: str) -> Optional[AgentSpec]:
    return AGENTS.get(str(agent_id or "").strip().lower())


def select_agent_for_intent(intent: str) -> AgentSpec:
    agent_id = INTENT_TO_AGENT.get(str(intent or "").strip().lower(), "main_jarvis")
    return AGENTS[agent_id]


def is_tool_allowed(agent_id: str, tool_name: str) -> bool:
    """Strictly enforce explicit per-agent tool allowlists."""
    spec = get_agent(agent_id)
    if spec is None:
        return False
    if not tool_name:
        return True
    return tool_name in spec.allowed_tools
