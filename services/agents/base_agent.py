"""Base contract enforcing explicit per-agent tool allowlists and structured outputs."""

from dataclasses import dataclass, field
import logging
from typing import Any, Callable, Dict, List, Optional

from services.jarvis import permission_manager
from services.jarvis.agent_registry import get_agent

logger = logging.getLogger("tina.agents")


@dataclass
class AgentContext:
    user_id: int
    goal: str
    intent: str
    params: Dict[str, Any] = field(default_factory=dict)
    ai_client: Any = None
    model: Optional[str] = None
    answer_fn: Optional[Callable] = None
    profile_context: str = ""
    memory_context: str = ""


@dataclass
class AgentResult:
    agent_id: str
    output: str
    sources: List[Dict[str, str]] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    verified: bool = False


class BaseAgent:
    """Least-privilege base class for every specialized TINA JARVIS agent."""

    agent_id: str = "main_jarvis"

    @property
    def spec(self):
        spec = get_agent(self.agent_id)
        if spec is None:
            raise ValueError(f"Unknown agent_id: {self.agent_id}")
        return spec

    def check_tool(self, tool_name: str) -> Dict[str, Any]:
        auth = permission_manager.authorize_tool(self.agent_id, tool_name)
        if not auth["allowed"]:
            logger.warning("Agent '%s' blocked from unauthorized tool '%s'", self.agent_id, tool_name)
            raise PermissionError(auth["reason"])
        logger.debug("Agent '%s' authorized for tool '%s' (risk=%s)", self.agent_id, tool_name, auth["risk_level"])
        return auth

    def ask_llm(self, ctx: AgentContext, role_instruction: str, extra_context: str = "") -> AgentResult:
        if ctx.ai_client is None or ctx.answer_fn is None:
            fallback = (
                f"[{self.spec.name}] Prepared response plan for your request (intent: {ctx.intent}). "
                "Configure GROQ_API_KEY in .env for live AI generation."
            )
            if extra_context:
                fallback += "\n\nRetrieved context:\n" + extra_context[:1500]
            return AgentResult(agent_id=self.agent_id, output=fallback, metadata={"llm_used": False})

        parts = [f"You are TINA AI operating as the {self.spec.name}.", role_instruction]
        if ctx.profile_context:
            parts.append("User-approved learning context:\n" + ctx.profile_context)
        if ctx.memory_context:
            parts.append(ctx.memory_context)
        if extra_context:
            parts.append("Verified reference context (cite only explicit URLs):\n" + extra_context[:3000])

        messages = [
            {"role": "system", "content": "\n\n".join(parts)},
            {"role": "user", "content": ctx.goal},
        ]
        answer, verified = ctx.answer_fn(
            messages=messages,
            model=ctx.model,
            verification_context=f"{self.spec.name} ({ctx.intent}):\n{ctx.goal}",
        )
        return AgentResult(
            agent_id=self.agent_id,
            output=answer,
            verified=bool(verified),
            metadata={"llm_used": True},
        )

    def run_step(self, ctx: AgentContext, tool_name: str, step_title: str) -> AgentResult:
        self.check_tool(tool_name)
        raise NotImplementedError(f"{self.__class__.__name__} must implement run_step.")
