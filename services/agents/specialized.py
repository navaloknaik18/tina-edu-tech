"""Concrete implementations of all 12 specialized TINA JARVIS agents."""

import ipaddress
from typing import Dict, List
from urllib.parse import urlparse

from db.connection import get_db
from services import (
    books_service,
    career_service,
    education_service,
    media_service,
    news_service,
    programming_service,
)
from services.agents.base_agent import AgentContext, AgentResult, BaseAgent
from services.api_manager import api_manager
from services.http_client import ExternalAPIError
from services.jarvis import memory_service
from services.voice import voice_manager


def _safe_url_check(url: str) -> Dict[str, object]:
    """Validate URL scheme and reject loopback/private/link-local hosts (SSRF guard)."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return {"safe": False, "reason": "Only valid http/https URLs are permitted."}
    host = parsed.hostname.lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        return {"safe": False, "reason": "Local hostnames are blocked for safety."}
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return {"safe": False, "reason": "Private or internal IP addresses are blocked."}
    except ValueError:
        pass  # domain name, validated further during fetch in Phase 6
    return {"safe": True, "url": url.strip(), "hostname": host}


class MainJarvisAgent(BaseAgent):
    agent_id = "main_jarvis"

    def run_step(self, ctx: AgentContext, tool_name: str, step_title: str) -> AgentResult:
        self.check_tool(tool_name)
        if tool_name == "memory_read":
            memories = memory_service.list_memories(ctx.user_id, approved_only=False, limit=25)
            if not memories:
                return AgentResult(self.agent_id, "No saved personal memories found yet.")
            lines = [f"- [{m['category']}] {m['key']}: {m['value']}" for m in memories]
            return AgentResult(
                self.agent_id,
                "Your saved memories:\n" + "\n".join(lines),
                metadata={"count": len(memories)},
            )
        if tool_name == "task_plan":
            return AgentResult(
                self.agent_id,
                f"Structured plan created for: {ctx.goal[:180]}",
            )
        return self.ask_llm(
            ctx,
            "Provide helpful, accurate, well-structured assistance. Never claim external actions occurred without tool confirmation.",
        )


class VoiceAgent(BaseAgent):
    agent_id = "voice"

    def run_step(self, ctx: AgentContext, tool_name: str, step_title: str) -> AgentResult:
        self.check_tool(tool_name)
        prefs = voice_manager.get_voice_preferences(ctx.user_id)
        summary = (
            f"TINA Voice is {'enabled' if prefs['voice_enabled'] else 'disabled'} "
            f"(profile: {prefs['voice_id']}, speed: {prefs['voice_speed']}x, "
            f"volume: {int(prefs['voice_volume'] * 100)}%, "
            f"auto-speak: {'on' if prefs['auto_speak'] else 'off'}, "
            f"wake word: {'on' if prefs['wake_word_enabled'] else 'off'}). "
            "Default voices are natural female English (en-IN-NeerjaExpressiveNeural) and Telugu (te-IN-ShrutiNeural). "
            "You can adjust these anytime in Settings -> TINA Voice settings."
        )
        return AgentResult(self.agent_id, summary, metadata={"preferences": prefs})


class ResearchAgent(BaseAgent):
    agent_id = "research"

    def run_step(self, ctx: AgentContext, tool_name: str, step_title: str) -> AgentResult:
        self.check_tool(tool_name)
        sources: List[Dict[str, str]] = []
        lines: List[str] = []

        if tool_name in ("search_books", "search_academic", "search_news"):
            try:
                if tool_name == "search_news":
                    data = news_service.get_news_updates(query=ctx.goal[:100], limit=4)
                    for art in data.get("articles", []):
                        lines.append(f"- {art['title']} ({art.get('published_at', '')[:10]}) [{art['source']}]: {art['url']}")
                        sources.append({"title": art["title"], "url": art["url"], "provider": art["source"]})
                else:
                    data = books_service.search_books_and_papers(ctx.goal[:120], limit=4)
                    for item in data.get("items", []):
                        lines.append(f"- [{item['kind']}] {item['title']} by {item['authors']} ({item.get('year', '')}) [{item['source']}]: {item['url']}")
                        sources.append({"title": item["title"], "url": item["url"], "provider": item["source"]})
            except ExternalAPIError:
                lines.append("External research feeds were temporarily unreachable; proceeding with structured guidance.")

        if tool_name == "cite":
            return AgentResult(
                self.agent_id,
                "Research synthesis prepared with source verification reminder. "
                "Verify dates, claims, and exact citations directly against primary publications; "
                "uncertainty is stated explicitly when sources are unavailable.",
                sources=sources,
            )

        return AgentResult(
            self.agent_id,
            "\n".join(lines) if lines else "No matching external sources returned; try refining the topic keywords.",
            sources=sources[:6],
        )


class CodingAgent(BaseAgent):
    agent_id = "coding"

    def run_step(self, ctx: AgentContext, tool_name: str, step_title: str) -> AgentResult:
        self.check_tool(tool_name)
        if tool_name == "search_programming":
            sources: List[Dict[str, str]] = []
            lines: List[str] = []
            try:
                data = programming_service.search_programming_resources(ctx.goal[:100], include_contests=False)
                for res in data.get("resources", [])[:4]:
                    lines.append(f"- {res['title']} [{res['source']}]: {res['summary']} ({res['url']})")
                    sources.append({"title": res["title"], "url": res["url"], "provider": res["source"]})
            except ExternalAPIError:
                pass
            return AgentResult(
                self.agent_id,
                "\n".join(lines) if lines else "Programming reference lookup returned no extra items; continuing with code analysis.",
                sources=sources,
            )
        return self.ask_llm(
            ctx,
            "Act as a senior software engineer helping review, debug, explain, test, or architect code. "
            "Never execute code or claim code was run. Require user approval before file edits, package installs, commits, or pushes.",
        )


class EducationAgent(BaseAgent):
    agent_id = "education"

    def run_step(self, ctx: AgentContext, tool_name: str, step_title: str) -> AgentResult:
        self.check_tool(tool_name)
        if tool_name in ("search_academic", "search_weather", "math_eval", "search_media"):
            routed = api_manager.fetch_context_for_chat(ctx.goal, ai_client=ctx.ai_client, model=ctx.model)
            return AgentResult(
                self.agent_id,
                routed.get("context") or "Ready to explain step by step using core academic principles.",
                sources=routed.get("sources", []),
            )
        return self.ask_llm(
            ctx,
            "Explain concepts clearly step by step for B.Tech, science, engineering, and agriculture students. "
            "Show formulas, units, and verification checks for numerical questions. Support English and Telugu naturally.",
        )


class CareerAgent(BaseAgent):
    agent_id = "career"

    def run_step(self, ctx: AgentContext, tool_name: str, step_title: str) -> AgentResult:
        self.check_tool(tool_name)
        if tool_name == "search_jobs":
            sources: List[Dict[str, str]] = []
            lines: List[str] = []
            try:
                data = career_service.search_jobs(query=ctx.goal[:80], location="India", limit=5)
                for job in data.get("jobs", []):
                    lines.append(f"- {job['title']} at {job['company']} ({job['location']}) [{job['source']}]: {job['url']}")
                    sources.append({"title": f"{job['title']} — {job['company']}", "url": job["url"], "provider": job["source"]})
            except ExternalAPIError:
                pass
            return AgentResult(
                self.agent_id,
                "\n".join(lines) if lines else "No live listings matched right now; check the Career Navigator roadmaps and official portals.",
                sources=sources,
            )
        return self.ask_llm(
            ctx,
            "Give realistic career guidance, ordered skill roadmaps, resume feedback, and interview prep. "
            "Never guarantee jobs, placements, or salaries.",
        )


class BrowserAgent(BaseAgent):
    agent_id = "browser"

    def run_step(self, ctx: AgentContext, tool_name: str, step_title: str) -> AgentResult:
        self.check_tool(tool_name)
        from services.automation import browser_agent

        url = str(ctx.params.get("url") or "").strip()
        if url:
            try:
                safe_url = browser_agent.validate_public_url(url, resolve_dns=False)
            except browser_agent.UnsafeURLError as exc:
                return AgentResult(
                    self.agent_id,
                    f"Blocked unsafe URL: {exc}",
                    metadata={"blocked": True},
                )
            host = urlparse(safe_url).hostname or safe_url
            return AgentResult(
                self.agent_id,
                f"Validated URL safely ({host}). Use POST /api/automation/summarize to fetch and summarize this page.",
                metadata={"url": safe_url, "hostname": host},
            )
        return AgentResult(
            self.agent_id,
            "Provide an https:// link to inspect, summarize, or monitor safely.",
        )


class DesktopAgent(BaseAgent):
    agent_id = "desktop"

    def run_step(self, ctx: AgentContext, tool_name: str, step_title: str) -> AgentResult:
        self.check_tool(tool_name)
        from services.automation import desktop_bridge

        paired = [d for d in desktop_bridge.list_devices(ctx.user_id) if d["status"] == "paired"]
        if not paired:
            return AgentResult(
                self.agent_id,
                "No Windows 11 desktop companion is paired yet. Pair a device in TINA first to run approved desktop actions. "
                "Arbitrary terminal commands are never executed.",
                metadata={"companion_paired": False},
            )
        names = ", ".join(d["device_name"] for d in paired)
        return AgentResult(
            self.agent_id,
            f"Paired companion ready ({names}). Sensitive desktop operations still require explicit approval before dispatch.",
            metadata={"companion_paired": True, "devices_count": len(paired)},
        )


class ProductivityAgent(BaseAgent):
    agent_id = "productivity"

    def run_step(self, ctx: AgentContext, tool_name: str, step_title: str) -> AgentResult:
        self.check_tool(tool_name)
        conn = get_db()
        notes_count = conn.execute("SELECT COUNT(*) FROM notes WHERE user_id = ?", (ctx.user_id,)).fetchone()[0]
        hack_count = conn.execute("SELECT COUNT(*) FROM hackathons WHERE user_id = ?", (ctx.user_id,)).fetchone()[0]
        open_tasks = conn.execute("SELECT COUNT(*) FROM user_tasks WHERE user_id = ? AND completed = 0", (ctx.user_id,)).fetchone()[0]
        reminders = conn.execute("SELECT COUNT(*) FROM user_reminders WHERE user_id = ? AND status = 'active'", (ctx.user_id,)).fetchone()[0]
        drafts = conn.execute("SELECT COUNT(*) FROM email_drafts WHERE user_id = ?", (ctx.user_id,)).fetchone()[0]
        meta = {
            "notes_count": notes_count,
            "hackathons_count": hack_count,
            "open_tasks": open_tasks,
            "active_reminders": reminders,
            "email_drafts": drafts,
        }
        if tool_name == "task_plan":
            return AgentResult(
                self.agent_id,
                f"Workspace checked: {open_tasks} open task(s), {reminders} reminder(s), {drafts} draft(s), "
                f"{notes_count} note(s), {hack_count} hackathon plan(s). "
                "External emails and calendar mutations always stay as drafts until explicitly approved.",
                metadata=meta,
            )
        return AgentResult(
            self.agent_id,
            f"Productivity summary: {open_tasks} open task(s), {reminders} active reminder(s), "
            f"{drafts} email draft(s), {notes_count} saved note(s), {hack_count} hackathon plan(s).",
            metadata=meta,
        )


class DocumentAgent(BaseAgent):
    agent_id = "document"

    def run_step(self, ctx: AgentContext, tool_name: str, step_title: str) -> AgentResult:
        self.check_tool(tool_name)
        if tool_name == "search_media":
            sources: List[Dict[str, str]] = []
            lines: List[str] = []
            try:
                data = media_service.search_educational_media(ctx.goal[:100], limit=4)
                for item in data.get("items", []):
                    lines.append(f"- [{item['kind']}] {item['title']} ({item['license']}) [{item['source']}]: {item['url']}")
                    sources.append({"title": item["title"], "url": item["url"], "provider": item["source"]})
            except ExternalAPIError:
                pass
            return AgentResult(
                self.agent_id,
                "\n".join(lines) if lines else "No media items matched; try a more specific topic.",
                sources=sources,
            )
        return self.ask_llm(
            ctx,
            "Help structure, summarize, and explain documents, PDFs, reports, and visual diagrams clearly.",
        )


class PresentationAgent(BaseAgent):
    agent_id = "presentation"

    def run_step(self, ctx: AgentContext, tool_name: str, step_title: str) -> AgentResult:
        self.check_tool(tool_name)
        if tool_name == "notes_generate":
            return self.ask_llm(
                ctx,
                "Generate a crisp slide-by-slide outline (title + 3 concise bullet points + speaker note per slide). "
                "Keep slides easy to present aloud.",
            )
        return AgentResult(
            self.agent_id,
            "Slide deck specification prepared. Direct .pptx file export arrives in Phase 8.",
        )


class SystemMonitoringAgent(BaseAgent):
    agent_id = "monitoring"

    def run_step(self, ctx: AgentContext, tool_name: str, step_title: str) -> AgentResult:
        self.check_tool(tool_name)
        if tool_name == "iot_status_read":
            return AgentResult(
                self.agent_id,
                "No smart home or IoT devices are registered yet. Physical device control always requires authentication and explicit approval (Phase 10).",
                metadata={"devices_count": 0},
            )
        from services.automation import desktop_bridge

        paired = [d for d in desktop_bridge.list_devices(ctx.user_id) if d["status"] == "paired"]
        if not paired:
            return AgentResult(
                self.agent_id,
                "System Monitoring Agent active. No local Windows 11 desktop companion is paired yet, "
                "so zero local hardware telemetry is collected.",
                metadata={"companion_paired": False},
            )
        dev = paired[0]
        snap = dev.get("last_snapshot") or {}
        if not snap:
            return AgentResult(
                self.agent_id,
                f"Companion '{dev['device_name']}' is paired, waiting for its first health snapshot.",
                metadata={"companion_paired": True},
            )
        details = [f"{k}={v}" for k, v in snap.items()]
        return AgentResult(
            self.agent_id,
            f"Latest health snapshot from {dev['device_name']}: " + ", ".join(details),
            metadata={"companion_paired": True, "snapshot": snap},
        )


AGENT_INSTANCES: Dict[str, BaseAgent] = {
    "main_jarvis": MainJarvisAgent(),
    "voice": VoiceAgent(),
    "research": ResearchAgent(),
    "coding": CodingAgent(),
    "education": EducationAgent(),
    "career": CareerAgent(),
    "browser": BrowserAgent(),
    "desktop": DesktopAgent(),
    "productivity": ProductivityAgent(),
    "document": DocumentAgent(),
    "presentation": PresentationAgent(),
    "monitoring": SystemMonitoringAgent(),
}


def get_agent_instance(agent_id: str) -> BaseAgent:
    return AGENT_INSTANCES.get(str(agent_id or "").strip().lower(), AGENT_INSTANCES["main_jarvis"])
