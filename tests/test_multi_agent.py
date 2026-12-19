"""Phase 4 tests: All 12 specialized agents, least-privilege enforcement, SSRF checks, and orchestration."""

import pytest

from services.agents.base_agent import AgentContext
from services.agents.specialized import AGENT_INSTANCES, _safe_url_check, get_agent_instance
from services.jarvis import agent_registry


def test_all_12_agents_registered_with_instances():
    registry_ids = {a["id"] for a in agent_registry.list_agents()}
    instance_ids = set(AGENT_INSTANCES.keys())
    assert len(registry_ids) == 12
    assert registry_ids == instance_ids


def test_agent_detail_endpoint(client):
    ok = client.get("/api/jarvis/agents/coding")
    assert ok.status_code == 200
    agent = ok.get_json()["agent"]
    assert agent["id"] == "coding"
    assert "code_review" in agent["allowed_tools"]

    missing = client.get("/api/jarvis/agents/unknown_agent")
    assert missing.status_code == 404


def test_agent_rejects_unauthorized_tool_at_runtime(client):
    voice_agent = get_agent_instance("voice")
    ctx = AgentContext(user_id=1, goal="hack", intent="voice")
    with pytest.raises(PermissionError):
        voice_agent.run_step(ctx, "companion_open_app", "Unauthorized action")

    edu_agent = get_agent_instance("education")
    with pytest.raises(PermissionError):
        edu_agent.run_step(ctx, "email_draft", "Unauthorized email")


def test_browser_agent_ssrf_guard():
    assert _safe_url_check("https://example.com/page")["safe"] is True
    assert _safe_url_check("http://127.0.0.1:5000/api/auth/me")["safe"] is False
    assert _safe_url_check("http://localhost:8080")["safe"] is False
    assert _safe_url_check("http://169.254.169.254/latest/meta-data")["safe"] is False
    assert _safe_url_check("http://192.168.1.1/admin")["safe"] is False
    assert _safe_url_check("file:///etc/passwd")["safe"] is False


def test_orchestrate_voice_and_productivity_and_monitoring_agents(client):
    voice_res = client.post("/api/jarvis/orchestrate", json={"message": "What is my female voice speed?"})
    assert voice_res.status_code == 200
    v_data = voice_res.get_json()
    assert v_data["agent"]["id"] == "voice"
    assert v_data["task"]["status"] == "completed"
    assert "en-IN-NeerjaExpressiveNeural" in v_data["reply"]
    assert "te-IN-ShrutiNeural" in v_data["reply"]

    prod_res = client.post("/api/jarvis/orchestrate", json={"message": "Show my daily tasks and study plan"})
    assert prod_res.status_code == 200
    p_data = prod_res.get_json()
    assert p_data["agent"]["id"] == "productivity"
    assert p_data["task"]["status"] == "completed"
    assert "note(s)" in p_data["reply"]

    mon_res = client.post("/api/jarvis/orchestrate", json={"message": "Check my CPU usage and system health"})
    assert mon_res.status_code == 200
    m_data = mon_res.get_json()
    assert m_data["agent"]["id"] == "monitoring"
    assert m_data["task"]["status"] == "completed"
    assert "zero local hardware telemetry" in m_data["reply"].lower()


def test_orchestrate_communication_and_iot_pause_for_approval(client):
    comm = client.post("/api/jarvis/orchestrate", json={"message": "Draft email to professor about lab"})
    assert comm.status_code == 200
    c_data = comm.get_json()
    assert c_data["agent"]["id"] == "productivity"
    assert c_data["task"]["status"] == "awaiting_approval"
    assert len(c_data["approvals"]) == 1

    iot = client.post("/api/jarvis/orchestrate", json={"message": "Turn on the smart light"})
    assert iot.status_code == 200
    i_data = iot.get_json()
    assert i_data["agent"]["id"] == "monitoring"
    assert i_data["task"]["status"] == "awaiting_approval"
    assert len(i_data["approvals"]) == 1


def test_orchestrate_browser_blocks_private_url(client):
    res = client.post(
        "/api/jarvis/orchestrate",
        json={"message": "Summarize this website http://127.0.0.1:5000/secret"},
    )
    assert res.status_code == 200
    data = res.get_json()
    assert data["agent"]["id"] == "browser"
    assert "blocked unsafe url" in data["reply"].lower()


def test_assistant_page_contains_agent_strip(client):
    res = client.get("/assistant")
    assert res.status_code == 200
    assert b"jarvisAgentStrip" in res.data
    assert b"Ask TINA" in res.data
