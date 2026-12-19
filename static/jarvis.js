(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);

  const state = {
    csrf: "",
  };

  async function ensureCsrf() {
    if (state.csrf) return state.csrf;
    try {
      const res = await fetch("/api/auth/me", { credentials: "same-origin" });
      if (res.ok) {
        const data = await res.json();
        state.csrf = data.csrf_token || "";
      }
    } catch (_) {
      /* ignore network hiccups */
    }
    return state.csrf;
  }

  async function api(url, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = new Headers(options.headers || {});
    if (options.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
      headers.set("X-CSRF-Token", await ensureCsrf());
    }
    const res = await fetch(url, { credentials: "same-origin", ...options, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data.success === false) {
      throw new Error(data.error || `Request failed (${res.status})`);
    }
    return data;
  }

  function el(tag, className = "", text = "") {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  async function renderNotifications(panel) {
    if (!panel) return;
    panel.innerHTML = "";
    panel.append(el("p", "small-note", "Loading JARVIS updates…"));
    try {
      const [notifData, apprData] = await Promise.all([
        api("/api/jarvis/notifications"),
        api("/api/jarvis/approvals?status=pending"),
      ]);
      panel.innerHTML = "";
      const approvals = apprData.approvals || [];
      const notifications = notifData.notifications || [];

      const header = el("div", "panel-heading");
      header.append(el("b", "", "JARVIS updates"));
      if (notifications.some(n => !n.is_read)) {
        const markBtn = el("button", "text-link", "Mark read");
        markBtn.type = "button";
        markBtn.addEventListener("click", async () => {
          try {
            await api("/api/jarvis/notifications/read", { method: "POST", body: "{}" });
            renderNotifications(panel);
          } catch (_) {
            /* ignore */
          }
        });
        header.append(markBtn);
      }
      panel.append(header);

      if (approvals.length) {
        const title = el("p", "eyebrow", "APPROVALS REQUIRED");
        panel.append(title);
        approvals.slice(0, 5).forEach(item => {
          const card = el("div", "jarvis-popover-item");
          card.append(el("p", "", item.summary));
          const actions = el("div", "button-row");
          const approve = el("button", "button button-primary", "Approve");
          approve.type = "button";
          approve.addEventListener("click", async () => {
            try {
              await api(`/api/jarvis/approvals/${item.id}/decision`, {
                method: "POST",
                body: JSON.stringify({ decision: "approved" }),
              });
              renderNotifications(panel);
            } catch (err) {
              panel.append(el("p", "small-note", err.message));
            }
          });
          const deny = el("button", "button button-secondary", "Deny");
          deny.type = "button";
          deny.addEventListener("click", async () => {
            try {
              await api(`/api/jarvis/approvals/${item.id}/decision`, {
                method: "POST",
                body: JSON.stringify({ decision: "denied" }),
              });
              renderNotifications(panel);
            } catch (err) {
              panel.append(el("p", "small-note", err.message));
            }
          });
          actions.append(approve, deny);
          card.append(actions);
          panel.append(card);
        });
      }

      if (!notifications.length && !approvals.length) {
        panel.append(el("p", "small-note", "All caught up. No pending approvals or notifications."));
        return;
      }

      notifications.slice(0, 8).forEach(item => {
        const row = el("div", "jarvis-popover-item");
        row.append(el("b", "", item.title), el("p", "small-note", item.message));
        panel.append(row);
      });
    } catch (err) {
      panel.innerHTML = "";
      panel.append(el("p", "small-note", err.message || "Could not load updates."));
    }
  }

  async function initMemoryPanel() {
    const list = $("#jarvisMemoryList");
    const form = $("#jarvisMemoryForm");
    if (!list || !form) return;
    const status = $("#jarvisMemoryStatus");

    async function refreshMemories() {
      try {
        const data = await api("/api/jarvis/memories");
        list.innerHTML = "";
        const memories = data.memories || [];
        if (!memories.length) {
          list.append(el("p", "muted", "No saved memories yet. Add preferences, active projects, or workflows you want TINA to remember."));
          return;
        }
        memories.forEach(item => {
          const row = el("div", "jarvis-memory-row");
          const copy = el("div");
          copy.append(
            el("span", "eyebrow", item.category.toUpperCase()),
            el("b", "", ` ${item.key}`),
            el("p", "muted", item.value)
          );
          const del = el("button", "button button-secondary", "Delete");
          del.type = "button";
          del.addEventListener("click", async () => {
            try {
              await api(`/api/jarvis/memories/${item.id}`, { method: "DELETE" });
              refreshMemories();
            } catch (err) {
              if (status) status.textContent = err.message;
            }
          });
          row.append(copy, del);
          list.append(row);
        });
      } catch (err) {
        list.textContent = err.message || "Could not load memories.";
      }
    }

    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (status) status.textContent = "Saving…";
      try {
        await api("/api/jarvis/memories", {
          method: "POST",
          body: JSON.stringify({
            category: $("#memoryCategory")?.value || "preference",
            key: $("#memoryKey")?.value || "",
            value: $("#memoryValue")?.value || "",
            approved: true,
          }),
        });
        form.reset();
        if (status) status.textContent = "Memory saved.";
        refreshMemories();
      } catch (err) {
        if (status) status.textContent = err.message;
      }
    });

    refreshMemories();
  }

  async function initAgentStrip() {
    const strip = $("#jarvisAgentStrip");
    if (!strip) return;
    try {
      const data = await api("/api/jarvis/agents");
      const agents = data.agents || [];
      if (!agents.length) return;
      strip.innerHTML = "";
      const label = el("span", "eyebrow", "ACTIVE AGENTS");
      strip.append(label);
      agents.forEach(agent => {
        const pill = el("span", "jarvis-agent-pill", agent.name.replace(" Agent", ""));
        pill.title = `${agent.name} — ${agent.description} (Tools: ${(agent.allowed_tools || []).join(", ")})`;
        pill.dataset.agentId = agent.id;
        strip.append(pill);
      });
      strip.hidden = false;
    } catch (_) {
      /* keep UI clean if offline */
    }
  }

  window.tinaJarvis = { renderNotifications };

  document.addEventListener("DOMContentLoaded", () => {
    initMemoryPanel();
    initAgentStrip();
  });
})();
