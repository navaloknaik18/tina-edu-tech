(() => {
  "use strict";
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const state = { csrf: "", auth: null, currentChatId: null, chatTitle: "New chat", chatHistory: [], selectedImage: null, imageGenMode: false, refiningPrompt: "", notes: [], exercises: [], selectedExercise: null, labCatalog: null, studioStatus: null, hackathons: [] };
  let csrfPromise;
  let toastTimer;

  function toast(message) {
    const node = $("#toast");
    if (!node) return;
    node.textContent = message;
    node.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => node.classList.remove("show"), 3200);
  }
  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }
  function formatDate(value) {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? "Saved" : date.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  }
  async function getCSRF() {
    if (state.csrf) return state.csrf;
    if (!csrfPromise) csrfPromise = fetch("/api/auth/me", { credentials: "same-origin" }).then(async response => {
      const data = await response.json();
      if (!response.ok || !data.success) throw new Error(data.error || "Could not start a secure session.");
      state.csrf = data.csrf_token || "";
      state.auth = data;
      updateUserUI(data);
      return state.csrf;
    }).finally(() => { csrfPromise = null; });
    return csrfPromise;
  }
  async function api(path, options = {}) {
    const headers = new Headers(options.headers || {});
    const method = (options.method || "GET").toUpperCase();
    if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
      const token = await getCSRF();
      headers.set("X-CSRF-Token", token);
    }
    const response = await fetch(path, { ...options, method, headers, credentials: "same-origin" });
    let data;
    try { data = await response.json(); } catch { data = {}; }
    if (!response.ok || data.success === false) throw new Error(data.error || `Request failed (${response.status}).`);
    return data;
  }
  function updateUserUI(auth) {
    if (!auth) return;
    const user = auth.user || {};
    const name = user.name || "Student";
    const initials = name.trim().split(/\s+/).slice(0, 2).map(part => part[0]).join("").toUpperCase() || "ST";
    $$('[data-user-name]').forEach(node => { node.textContent = name; });
    $$('[data-user-initials]').forEach(node => { node.textContent = initials; });
    $$('[data-user-status]').forEach(node => { node.textContent = auth.is_authenticated ? "Google account" : "Local profile"; });
    const greet = $("[data-greeting-name]"); if (greet) greet.textContent = `, ${name}`;
    const email = $("[data-profile-email]"); if (email) email.textContent = user.email || "Local profile";
    const account = $("[data-profile-account]"); if (account) account.textContent = auth.is_authenticated ? (user.email || "Google account") : "Local student profile";
    const memory = $("#profileMemoryStatus"); if (memory) memory.textContent = auth.settings?.memory_enabled ? "On (you chose this)" : "Off by default";
    const logout = $("[data-logout]"); if (logout) logout.hidden = !auth.is_authenticated;
    if (auth.settings?.theme) setTheme(auth.settings.theme, false);
  }
  function setTheme(mode, persist = true) {
    const useLight = mode === "light" || (mode === "system" && matchMedia("(prefers-color-scheme: light)").matches);
    document.body.classList.toggle("light-mode", useLight);
    if (persist) localStorage.setItem("tina-theme", mode);
  }
  function initGlobalShell() {
    const storedTheme = localStorage.getItem("tina-theme");
    setTheme(storedTheme || "dark", false);
    const sidebar = $("#sidebar");
    const overlay = $("[data-sidebar-close]");
    $("[data-sidebar-toggle]")?.addEventListener("click", () => { sidebar?.classList.add("open"); if (overlay) overlay.hidden = false; });
    overlay?.addEventListener("click", () => { sidebar?.classList.remove("open"); overlay.hidden = true; });
    $("[data-theme-toggle]")?.addEventListener("click", () => {
      const next = document.body.classList.contains("light-mode") ? "dark" : "light";
      setTheme(next);
    });
    $("[data-notifications]")?.addEventListener("click", () => {
      const panel = $("#globalPopover");
      if (!panel) return;
      panel.hidden = !panel.hidden;
      if (!panel.hidden) {
        if (window.tinaJarvis?.renderNotifications) {
          window.tinaJarvis.renderNotifications(panel);
        } else {
          panel.textContent = "Notifications will appear here when a notifications service is connected.";
        }
      }
    });
    document.addEventListener("click", event => {
      const panel = $("#globalPopover");
      if (panel && !event.target.closest("[data-notifications]") && !event.target.closest("#globalPopover")) panel.hidden = true;
    });
    const search = $("#globalSearch");
    search?.addEventListener("keydown", event => {
      if (event.key === "Enter" && search.value.trim()) {
        const query = search.value.trim().toLowerCase();
        const routes = [["career", "/careers"], ["roadmap", "/careers"], ["note", "/notes"], ["program", "/programming-lab"], ["code", "/programming-lab"], ["physics", "/labs/physics"], ["chemistry", "/labs/chemistry"], ["project", "/projects"], ["hackathon", "/hackathons"], ["job", "/jobs"], ["intern", "/jobs"], ["resource", "/resources"], ["progress", "/progress"], ["studio", "/studio"], ["assistant", "/assistant"], ["chat", "/assistant"], ["learn", "/learning"]];
        const match = routes.find(([word]) => query.includes(word));
        if (match) location.href = match[1]; else { location.href = `/learning?q=${encodeURIComponent(search.value.trim())}`; }
      }
    });
    document.addEventListener("keydown", event => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") { event.preventDefault(); search?.focus(); }
    });
    getCSRF().catch(() => {});
  }
  function escapeHtml(value) {
    return String(value || "").replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
  }
  function highlightEscapedCode(escapedCode, lang) {
    const safeLang = String(lang || "").toLowerCase();
    const isSql = safeLang === "sql";
    const isPy = safeLang === "py" || safeLang === "python";
    const pattern = new RegExp(
      isSql
        ? "(--[^\\n]*|&#39;(?:\\\\.|[^&#\\n]|&(?!#39;))*&#39;|&quot;(?:\\\\.|&(?!quot;)|[^&])*&quot;|\\b(?:SELECT|FROM|WHERE|JOIN|INNER|LEFT|RIGHT|ON|GROUP|BY|ORDER|ASC|DESC|INSERT|INTO|VALUES|UPDATE|SET|DELETE|CREATE|TABLE|DROP|ALTER|LIMIT|AS|AND|OR|NOT|NULL|TRUE|FALSE|COUNT|SUM|AVG|MAX|MIN|DISTINCT|HAVING|UNION)\\b|\\b\\d+(?:\\.\\d+)?\\b)"
        : isPy
          ? "(#[^\\n]*|&#39;(?:\\\\.|&(?!#39;)|[^&\\n])*&#39;|&quot;(?:\\\\.|&(?!quot;)|[^&\\n])*&quot;|\\b(?:def|class|return|if|elif|else|for|while|break|continue|pass|import|from|as|try|except|finally|raise|with|lambda|yield|async|await|and|or|not|in|is|None|True|False)\\b|\\b\\d+(?:\\.\\d+)?\\b)"
          : "(\\/\\*[\\s\\S]*?\\*\\/|\\/\\/[^\\n]*|#[^\\n]*|&#39;(?:\\\\.|&(?!#39;)|[^&\\n])*&#39;|&quot;(?:\\\\.|&(?!quot;)|[^&\\n])*&quot;|\\b(?:function|const|let|var|return|if|else|for|while|do|switch|case|break|continue|class|new|import|export|from|try|catch|finally|throw|async|await|true|false|null|undefined|void|int|float|double|char|bool|boolean|public|private|static|struct|include|using|namespace|printf|cout|cin)\\b|\\b\\d+(?:\\.\\d+)?\\b)",
      isSql ? "gi" : "g"
    );
    return escapedCode.replace(pattern, match => {
      if (match.startsWith("//") || match.startsWith("/*") || match.startsWith("--") || match.startsWith("#")) return `<span class="tok-com">${match}</span>`;
      if (match.startsWith("&quot;") || match.startsWith("&#39;")) return `<span class="tok-str">${match}</span>`;
      if (/^\d/.test(match)) return `<span class="tok-num">${match}</span>`;
      return `<span class="tok-kw">${match}</span>`;
    });
  }
  function formatInlineMarkdown(escapedText) {
    const tokens = [];
    const stash = html => {
      const id = `\u0000${tokens.length}\u0000`;
      tokens.push(html);
      return id;
    };
    let out = String(escapedText || "");
    out = out.replace(/`([^`\n]+)`/g, (_, code) => stash(`<code>${code}</code>`));
    out = out.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, label, url) => stash(`<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`));
    out = out.replace(/(?<!\\)\$(?!\s|\d+(?:\.\d+)?\s)(?!\d+(?:\.\d+)?\$)([^$\n]{1,120})(?<!\s)\$/g, (_, expr) => stash(`<span class="chat-math-inline">${expr}</span>`));
    out = out.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
    out = out.replace(/\*([^*\n]+)\*/g, "<em>$1</em>");
    return out.replace(/\u0000(\d+)\u0000/g, (_, idx) => tokens[Number(idx)] || "");
  }
  function renderMarkdownBlocks(escapedPart) {
    const lines = escapedPart.split("\n");
    const out = [];
    const isTableSep = line => /^\s*\|?\s*:?-{2,}:?(?:\s*\|\s*:?-{2,}:?)+\s*\|?\s*$/.test(line);
    const splitCells = line => line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map(cell => cell.trim());

    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      if (!line.trim()) { i += 1; continue; }

      // Display math block $$...$$
      if (line.trim().startsWith("$$")) {
        let mathLines = [];
        const rest = line.trim().slice(2);
        if (rest.includes("$$")) {
          const endIdx = rest.indexOf("$$");
          mathLines.push(rest.slice(0, endIdx).trim());
        } else {
          if (rest.trim()) mathLines.push(rest);
          i += 1;
          while (i < lines.length && !lines[i].includes("$$")) {
            mathLines.push(lines[i]);
            i += 1;
          }
          if (i < lines.length) {
            const closing = lines[i].split("$$")[0].trim();
            if (closing) mathLines.push(closing);
          }
        }
        out.push(`<div class="chat-math-block">${mathLines.join("<br>")}</div>`);
        i += 1;
        continue;
      }

      // Horizontal rule
      if (/^\s*([-*_])\1{2,}\s*$/.test(line)) {
        out.push('<hr class="chat-hr">');
        i += 1;
        continue;
      }

      // Headings (# through ####)
      const hMatch = line.match(/^(#{1,4})\s+(.+)$/);
      if (hMatch) {
        const tag = hMatch[1].length <= 2 ? "h3" : "h4";
        out.push(`<${tag} class="chat-md-h chat-md-h${hMatch[1].length}">${formatInlineMarkdown(hMatch[2])}</${tag}>`);
        i += 1;
        continue;
      }

      // Markdown table
      if (line.includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1])) {
        const headers = splitCells(line);
        i += 2;
        const rows = [];
        while (i < lines.length && lines[i].includes("|") && lines[i].trim()) {
          rows.push(splitCells(lines[i]));
          i += 1;
        }
        const thead = `<thead><tr>${headers.map(h => `<th>${formatInlineMarkdown(h)}</th>`).join("")}</tr></thead>`;
        const tbody = `<tbody>${rows.map(r => `<tr>${headers.map((_, ci) => `<td>${formatInlineMarkdown(r[ci] || "")}</td>`).join("")}</tr>`).join("")}</tbody>`;
        out.push(`<div class="chat-table-wrap"><table class="chat-table">${thead}${tbody}</table></div>`);
        continue;
      }

      // Blockquote (">" is already escaped to "&gt;")
      if (/^\s*&gt;\s?/.test(line)) {
        const qLines = [];
        while (i < lines.length && /^\s*&gt;\s?/.test(lines[i])) {
          qLines.push(lines[i].replace(/^\s*&gt;\s?/, ""));
          i += 1;
        }
        out.push(`<blockquote class="chat-quote">${qLines.map(formatInlineMarkdown).join("<br>")}</blockquote>`);
        continue;
      }

      // Unordered list
      if (/^\s*[-*+]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
          items.push(lines[i].replace(/^\s*[-*+]\s+/, ""));
          i += 1;
        }
        out.push(`<ul class="chat-list">${items.map(it => `<li>${formatInlineMarkdown(it)}</li>`).join("")}</ul>`);
        continue;
      }

      // Ordered list
      if (/^\s*\d+\.\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
          items.push(lines[i].replace(/^\s*\d+\.\s+/, ""));
          i += 1;
        }
        out.push(`<ol class="chat-list">${items.map(it => `<li>${formatInlineMarkdown(it)}</li>`).join("")}</ol>`);
        continue;
      }

      // Regular paragraph
      const pLines = [];
      while (
        i < lines.length &&
        lines[i].trim() &&
        !lines[i].trim().startsWith("$$") &&
        !/^\s*([-*_])\1{2,}\s*$/.test(lines[i]) &&
        !/^(#{1,4})\s+/.test(lines[i]) &&
        !/^\s*&gt;\s?/.test(lines[i]) &&
        !/^\s*[-*+]\s+/.test(lines[i]) &&
        !/^\s*\d+\.\s+/.test(lines[i]) &&
        !(lines[i].includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1]))
      ) {
        pLines.push(lines[i]);
        i += 1;
      }
      out.push(`<p>${pLines.map(formatInlineMarkdown).join("<br>")}</p>`);
    }
    return out.join("");
  }
  function safeMarkdown(input) {
    const escaped = escapeHtml(input).replace(/\r\n/g, "\n");
    const chunks = escaped.split(/```([^\n`]*)\n?([\s\S]*?)```/g);
    let html = "";
    for (let i = 0; i < chunks.length; i += 3) {
      html += renderMarkdownBlocks(chunks[i] || "");
      if (i + 2 < chunks.length) {
        const lang = (chunks[i + 1] || "").trim().toLowerCase().replace(/[^a-z0-9+#._-]/g, "");
        const rawCode = chunks[i + 2] || "";
        const label = lang || "code";
        html += `<div class="chat-code-block"><div class="chat-code-header"><span class="chat-code-lang">${label}</span><button type="button" class="chat-copy-code-btn" data-copy-code aria-label="Copy ${label} code">Copy</button></div><pre><code class="language-${label}">${highlightEscapedCode(rawCode, lang)}</code></pre></div>`;
      }
    }
    return html;
  }
  function safeHref(url) {
    return typeof url === "string" && url.startsWith("https://") ? url : "#";
  }
  function safeImageSrc(url) {
    return typeof url === "string" && /^\/api\/chat\/images\/\d+$/.test(url) ? url : "";
  }
  function appendAssistantExtras(body, content, opts = {}) {
    const sources = Array.isArray(opts.sources) ? opts.sources : [];
    const imageUrl = safeImageSrc(opts.imageUrl || opts.image_url);
    const imagePrompt = opts.imagePrompt || opts.image_prompt || "";
    const imageProvider = opts.imageProvider || opts.image_provider || "";
    if (imageUrl) {
      const fig = element("figure", "chat-generated-figure");
      const img = document.createElement("img");
      img.src = imageUrl;
      img.alt = imagePrompt ? `Generated educational illustration: ${imagePrompt}` : "Generated educational image";
      img.loading = "lazy";
      const cap = element("figcaption", "", `Prompt: ${imagePrompt}${imageProvider ? ` · ${imageProvider}` : ""}`);
      fig.append(img, cap);
      body.append(fig);
    }
    if (sources.length) {
      const refBox = element("div", "small-note chat-sources");
      refBox.append("Sources: ");
      sources.forEach((src, index) => {
        if (!src?.url || !src.url.startsWith("https://")) return;
        if (index > 0) refBox.append(" · ");
        const link = element("a", "text-link", src.title || src.provider || "Reference");
        link.href = safeHref(src.url); link.target = "_blank"; link.rel = "noopener noreferrer";
        refBox.append(link);
      });
      body.append(refBox);
    }
    if (!opts.transient) {
      const tools = element("div", "message-tools");
      const copy = element("button", "", "Copy"); copy.type = "button"; copy.dataset.copyReply = ""; copy.dataset.copyText = content;
      const listen = element("button", "", "Listen"); listen.type = "button"; listen.dataset.listenReply = ""; listen.dataset.copyText = content;
      const replay = element("button", "", "Replay"); replay.type = "button"; replay.dataset.replayReply = ""; replay.dataset.copyText = content;
      const regen = element("button", "", "Regenerate"); regen.type = "button"; regen.dataset.regenerate = "";
      tools.append(copy, listen, replay, regen);
      if (imageUrl && imagePrompt) {
        const again = element("button", "", "Generate again"); again.type = "button"; again.dataset.imageAgain = imagePrompt;
        const refine = element("button", "", "Refine image"); refine.type = "button"; refine.dataset.imageRefine = imagePrompt;
        const dl = element("a", "chat-tool-link", "Download"); dl.href = `${imageUrl}?download=1`; dl.download = "tina-generated-image.jpg";
        tools.append(again, refine, dl);
      }
      body.append(tools);
    }
  }
  function addChatMessage(role, content, meta = []) {
    const list = $("#chatMessages"); if (!list) return null;
    const opts = Array.isArray(meta) ? { sources: meta } : (meta || {});
    const row = element("article", `message ${role === "user" ? "user-message" : "tina-message"}`);
    if (role !== "user") row.append(element("span", "message-avatar", "✦"));
    const body = element("div", "message-content");
    const label = element("b", "", role === "user" ? "YOU" : "TINA");
    const text = element("div", "message-body");
    text.innerHTML = safeMarkdown(content);
    body.append(label, text);
    if (role !== "user") appendAssistantExtras(body, content, opts);
    row.append(body);
    row._bodyEl = body;
    row._textEl = text;
    list.append(row);
    list.scrollTop = list.scrollHeight;
    return row;
  }
  function renderChatHistory() {
    const list = $("#chatHistoryList"), status = $("#chatHistoryStatus"); if (!list) return;
    list.replaceChildren();
    api("/api/chats").then(data => {
      const chats = data.chats || [];
      if (status) status.textContent = chats.length ? `${chats.length} saved` : "No saved chats";
      if (!chats.length) { list.append(element("p", "small-note", "Your saved conversations will appear here.")); return; }
      chats.forEach(chat => {
        const row = element("div", `chat-history-item ${String(chat.id) === String(state.currentChatId) ? "active" : ""}`);
        const open = element("button", "chat-history-item", ""); open.type = "button"; open.textContent = chat.title || "New chat";
        open.addEventListener("click", () => loadChat(chat.id));
        const del = element("button", "", "×"); del.type = "button"; del.setAttribute("aria-label", `Delete chat ${chat.title || "New chat"}`);
        del.addEventListener("click", async () => { if (!confirm("Delete this saved chat?")) return; try { await api(`/api/chats/${encodeURIComponent(chat.id)}`, { method: "DELETE" }); if (String(state.currentChatId) === String(chat.id)) newChat(); renderChatHistory(); } catch (error) { toast(error.message); } });
        row.append(open, del); list.append(row);
      });
    }).catch(error => { if (status) status.textContent = error.message; });
  }
  function newChat() {
    state.currentChatId = null; state.chatTitle = "New chat"; state.chatHistory = []; state.refiningPrompt = "";
    setImageGenMode(false); updateAttachmentPreview();
    const list = $("#chatMessages"); if (list) { list.replaceChildren(); addChatMessage("assistant", "Hi! I’m here to help you learn. What are you curious about today?"); }
    renderChatHistory();
  }
  async function loadChat(id) {
    try {
      const data = await api(`/api/chats/${encodeURIComponent(id)}`);
      state.currentChatId = data.chat.id; state.chatTitle = data.chat.title || "New chat"; state.chatHistory = data.chat.messages || [];
      state.refiningPrompt = ""; updateAttachmentPreview();
      const list = $("#chatMessages"); list?.replaceChildren();
      state.chatHistory.forEach(item => addChatMessage(item.role, item.content, {
        sources: item.sources || [],
        imageUrl: item.image_url,
        imagePrompt: item.image_prompt,
        imageProvider: item.image_provider,
      }));
      renderChatHistory();
    } catch (error) { toast(error.message); }
  }
  async function saveChat() {
    if (!state.chatHistory.length) return;
    try {
      const title = state.chatHistory.find(message => message.role === "user")?.content?.slice(0, 58) || "New chat";
      const data = await api("/api/chats", { method: "POST", body: JSON.stringify({ id: state.currentChatId, title, messages: state.chatHistory }) });
      state.currentChatId = data.id; state.chatTitle = title; renderChatHistory();
    } catch (error) { toast(error.message); }
  }
  function setImageGenMode(active) {
    state.imageGenMode = !!active;
    const toggle = $("#chatImageGenToggle"), input = $("#chatInput");
    if (toggle) {
      toggle.classList.toggle("active", state.imageGenMode);
      toggle.setAttribute("aria-pressed", String(state.imageGenMode));
    }
    if (input) {
      input.placeholder = state.imageGenMode
        ? "Describe the educational image or diagram to generate…"
        : "Ask anything you’re learning…";
    }
  }
  function updateAttachmentPreview() {
    const preview = $("#chatAttachmentPreview");
    if (!preview) return;
    preview.replaceChildren();
    if (state.selectedImage) {
      preview.hidden = false;
      preview.append(`Attached: ${state.selectedImage.name} · `);
      const clear = element("button", "", "Remove"); clear.type = "button";
      clear.addEventListener("click", () => { state.selectedImage = null; if ($("#chatImage")) $("#chatImage").value = ""; updateAttachmentPreview(); });
      preview.append(clear);
    } else if (state.refiningPrompt) {
      preview.hidden = false;
      preview.append(`Refining image: “${state.refiningPrompt.slice(0, 90)}” · `);
      const cancel = element("button", "", "Cancel"); cancel.type = "button";
      cancel.addEventListener("click", () => { state.refiningPrompt = ""; setImageGenMode(false); updateAttachmentPreview(); });
      preview.append(cancel);
    } else {
      preview.hidden = true;
    }
  }
  function looksLikeImageRequest(text) {
    return /\b(?:generate|create|draw|illustrate|render|sketch|design|make|produce|visualize)\b(?:\s+[\w-]+){0,5}\s+\b(?:image|illustration|diagram|picture|artwork|3d\s*model(?:-style)?|visual|infographic|poster|chart|photo|sketch)\b/i.test(text);
  }
  function speakAnswerIfEnabled(answer) {
    if (!answer) return;
    if (window.tinaVoice?.getState?.().continuousMode) {
      window.tinaVoice.speak(answer, {
        onComplete: () => setTimeout(() => window.tinaVoice?.afterReplySpoken?.(), 350),
      });
    } else if (window.tinaVoice?.getState?.().prefs?.auto_speak) {
      window.tinaVoice.speak(answer);
    }
  }
  async function tryStreamChat(prompt, history) {
    const csrf = await getCSRF().catch(() => "");
    const headers = { "Content-Type": "application/json" };
    if (csrf) headers["X-CSRF-Token"] = csrf;
    const res = await fetch("/api/chat/stream", {
      method: "POST",
      credentials: "same-origin",
      headers,
      body: JSON.stringify({ message: prompt, history, mode: "auto" }),
    });
    const contentType = res.headers.get("content-type") || "";
    if (!res.ok) {
      if (contentType.includes("application/json")) {
        const data = await res.json().catch(() => ({}));
        const err = new Error(data.error || "TINA is unavailable right now.");
        err.handledStatus = res.status;
        throw err;
      }
      return { fallback: true };
    }
    if (!contentType.includes("text/event-stream") || !res.body) {
      return { fallback: true };
    }
    const bubble = addChatMessage("assistant", "", { transient: true });
    const list = $("#chatMessages");
    if (bubble?._textEl) bubble._textEl.classList.add("is-streaming");
    let accumulated = "";
    let sources = [];
    let finalReply = "";
    let streamError = "";

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    const handleEventBlock = block => {
      let eventName = "message";
      const dataLines = [];
      block.split("\n").forEach(rawLine => {
        const line = rawLine.replace(/\r$/, "");
        if (line.startsWith("event:")) eventName = line.slice(6).trim();
        else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
      });
      if (!dataLines.length) return;
      let payload;
      try { payload = JSON.parse(dataLines.join("\n")); } catch (_) { return; }
      if (eventName === "meta" && Array.isArray(payload.sources)) {
        sources = payload.sources;
      } else if (eventName === "token" && payload.token) {
        accumulated += payload.token;
        if (bubble?._textEl) {
          bubble._textEl.innerHTML = safeMarkdown(accumulated);
          if (list) list.scrollTop = list.scrollHeight;
        }
      } else if (eventName === "done") {
        finalReply = payload.reply || accumulated;
        if (Array.isArray(payload.sources)) sources = payload.sources;
      } else if (eventName === "error") {
        streamError = payload.error || "TINA could not complete this response.";
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() || "";
      blocks.forEach(handleEventBlock);
    }
    if (buffer.trim()) handleEventBlock(buffer);
    if (bubble?._textEl) bubble._textEl.classList.remove("is-streaming");

    if (streamError) {
      if (bubble?._textEl) bubble._textEl.innerHTML = safeMarkdown(accumulated ? `${accumulated}\n\n> **Note:** ${streamError}` : streamError);
      const err = new Error(streamError);
      err.alreadyRendered = true;
      throw err;
    }
    const answer = (finalReply || accumulated).trim();
    if (!answer) {
      bubble?.remove();
      return { fallback: true };
    }
    if (bubble?._textEl) bubble._textEl.innerHTML = safeMarkdown(answer);
    if (bubble?._bodyEl) appendAssistantExtras(bubble._bodyEl, answer, { sources });
    if (list) list.scrollTop = list.scrollHeight;
    return { streamed: true, answer, sources };
  }
  async function submitChat(text, imageFile, options = {}) {
    const regenerate = !!options.regenerate;
    const forceImage = !!options.forceImage;
    const explicitSeed = options.seed;
    const prompt = String(text || "").trim();
    if (!prompt && !imageFile) return;

    window.tinaVoice?.interrupt?.();
    const isImageReq = !imageFile && (forceImage || state.imageGenMode || !!state.refiningPrompt || looksLikeImageRequest(prompt));
    const send = $("#chatSend");
    if (send) { send.disabled = true; send.textContent = isImageReq ? "Generating…" : "Thinking…"; }

    if (imageFile && !regenerate) state.chatHistory.push({ role: "user", content: prompt || "Please explain this image." });
    else if (!regenerate) state.chatHistory.push({ role: "user", content: prompt });
    if (!regenerate) addChatMessage("user", prompt || "Please explain this image.");

    const progressBubble = isImageReq
      ? addChatMessage("assistant", `Generating image for: “${prompt}”…`, { transient: true })
      : null;

    const history = state.chatHistory.slice(0, -1);
    try {
      if (!imageFile && !isImageReq) {
        try {
          const streamed = await tryStreamChat(prompt, history);
          if (streamed.streamed) {
            const entry = { role: "assistant", content: streamed.answer };
            if (streamed.sources.length) entry.sources = streamed.sources;
            state.chatHistory.push(entry);
            speakAnswerIfEnabled(streamed.answer);
            state.refiningPrompt = "";
            if (state.imageGenMode) setImageGenMode(false);
            updateAttachmentPreview();
            await saveChat();
            return;
          }
        } catch (streamErr) {
          if (streamErr.alreadyRendered) {
            if (!regenerate && state.chatHistory.at(-1)?.role === "user") state.chatHistory.pop();
            return;
          }
          if (streamErr.handledStatus && streamErr.handledStatus !== 404 && streamErr.handledStatus !== 405) {
            throw streamErr;
          }
        }
      }
      let response;
      if (imageFile) {
        const form = new FormData(); form.set("image", imageFile); form.set("question", prompt); form.set("history", JSON.stringify(history));
        response = await api("/api/solve-image", { method: "POST", body: form });
      } else if (forceImage || explicitSeed !== undefined) {
        response = await api("/api/chat/generate-image", {
          method: "POST",
          body: JSON.stringify({
            prompt,
            previous_prompt: options.previousPrompt || state.refiningPrompt || "",
            refinement: options.previousPrompt || state.refiningPrompt ? prompt : "",
            seed: explicitSeed,
          }),
        });
      } else {
        response = await api("/api/chat", {
          method: "POST",
          body: JSON.stringify({
            message: prompt,
            history,
            mode: state.imageGenMode || state.refiningPrompt ? "image" : "auto",
            previous_image_prompt: state.refiningPrompt || "",
          }),
        });
      }
      progressBubble?.remove();
      const answer = response.reply || response.answer || response.solution || response.explanation || "TINA didn’t return a response. Please try again.";
      const assistantEntry = { role: "assistant", content: answer };
      if (response.image_url) {
        assistantEntry.image_url = response.image_url;
        assistantEntry.image_prompt = response.image_prompt || prompt;
        assistantEntry.image_provider = response.image_provider || "";
      }
      if (Array.isArray(response.sources) && response.sources.length) {
        assistantEntry.sources = response.sources;
      }
      state.chatHistory.push(assistantEntry);
      addChatMessage("assistant", answer, {
        sources: response.sources || [],
        imageUrl: response.image_url,
        imagePrompt: response.image_prompt || (response.image_url ? prompt : ""),
        imageProvider: response.image_provider,
      });
      speakAnswerIfEnabled(answer);
      state.refiningPrompt = "";
      if (state.imageGenMode) setImageGenMode(false);
      updateAttachmentPreview();
      await saveChat();
    } catch (error) {
      progressBubble?.remove();
      addChatMessage("assistant", error.message || "TINA is unavailable right now. Please try again.");
      if (!regenerate && state.chatHistory.at(-1)?.role === "user") state.chatHistory.pop();
    } finally { if (send) { send.disabled = false; send.innerHTML = 'Send <span>↑</span>'; } }
  }
  function initAssistant() {
    if (!$("#chatForm")) return;
    renderChatHistory();
    const query = new URLSearchParams(location.search).get("q"); if (query) $("#chatInput").value = query;
    $("[data-chat-new]")?.addEventListener("click", newChat);
    $("#chatImageGenToggle")?.addEventListener("click", () => {
      setImageGenMode(!state.imageGenMode);
      $("#chatInput")?.focus();
    });
    $("#chatImage")?.addEventListener("change", event => {
      const file = event.target.files?.[0]; if (!file) return;
      if (file.size > 5 * 1024 * 1024 || !["image/jpeg", "image/png", "image/webp"].includes(file.type)) { toast("Choose a JPG, PNG, or WebP image under 5 MB."); event.target.value = ""; return; }
      state.selectedImage = file; state.refiningPrompt = ""; setImageGenMode(false); updateAttachmentPreview();
    });
    $("#chatForm")?.addEventListener("submit", event => {
      event.preventDefault(); const input = $("#chatInput"); const prompt = input.value.trim();
      if (!prompt && !state.selectedImage) return;
      const image = state.selectedImage; input.value = ""; state.selectedImage = null;
      if ($("#chatImage")) $("#chatImage").value = "";
      updateAttachmentPreview();
      submitChat(prompt, image);
    });
    $$("[data-prompt]").forEach(button => button.addEventListener("click", () => { $("#chatInput").value = button.dataset.prompt; $("#chatInput").focus(); }));
    $("[data-voice-continuous]")?.addEventListener("click", () => {
      if (!window.tinaVoice?.setContinuousMode) { toast("Voice mode isn’t ready in this browser."); return; }
      const next = !window.tinaVoice.getState().continuousMode;
      window.tinaVoice.setContinuousMode(next, text => { if (text) submitChat(text, null); });
      if (next) {
        toast("Continuous voice conversation enabled. Speak now or tap ∞ again to stop.");
        window.tinaVoice.listen({
          targetInput: $("#chatInput"),
          onTranscript: text => { if (text) submitChat(text, null); },
          onError: msg => toast(msg),
        });
      } else {
        toast("Continuous voice conversation stopped.");
      }
    });
    $("[data-voice-input]")?.addEventListener("click", () => {
      const input = $("#chatInput");
      if (window.tinaVoice?.listen) {
        window.tinaVoice.listen({
          targetInput: input,
          onError: msg => toast(msg),
        });
        return;
      }
      const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!Recognition) { toast("Voice input isn’t supported by this browser. You can type your question instead."); return; }
      const recognition = new Recognition(); recognition.lang = state.auth?.settings?.preferred_language || "en-US"; recognition.interimResults = false;
      recognition.onresult = event => { $("#chatInput").value = `${$("#chatInput").value} ${event.results[0][0].transcript}`.trim(); $("#chatInput").focus(); };
      recognition.onerror = () => toast("Voice input could not start. Check your browser’s microphone settings."); recognition.start();
    });
    $("#chatMessages")?.addEventListener("click", event => {
      const copyCode = event.target.closest("[data-copy-code]");
      if (copyCode) {
        const codeText = copyCode.closest(".chat-code-block")?.querySelector("code")?.textContent || "";
        navigator.clipboard?.writeText(codeText).then(() => {
          const prev = copyCode.textContent;
          copyCode.textContent = "Copied!";
          setTimeout(() => { copyCode.textContent = prev || "Copy"; }, 1400);
        }).catch(() => toast("Could not access the clipboard."));
        return;
      }
      const copy = event.target.closest("[data-copy-reply]"); if (copy) navigator.clipboard?.writeText(copy.dataset.copyText || "").then(() => toast("Copied to clipboard.")).catch(() => toast("Could not access the clipboard."));
      const listen = event.target.closest("[data-listen-reply]"); if (listen) { if (window.tinaVoice?.speak) { window.tinaVoice.speak(listen.dataset.copyText || "", { force: true }); return; } if (!("speechSynthesis" in window)) { toast("Speech playback isn’t supported in this browser."); return; } speechSynthesis.cancel(); const utterance = new SpeechSynthesisUtterance(listen.dataset.copyText || ""); utterance.lang = state.auth?.settings?.preferred_language || "en-US"; speechSynthesis.speak(utterance); }
      const replay = event.target.closest("[data-replay-reply]"); if (replay) { if (window.tinaVoice?.replay) { window.tinaVoice.replay(replay.dataset.copyText || ""); return; } if (window.tinaVoice?.speak) { window.tinaVoice.speak(replay.dataset.copyText || "", { force: true }); return; } toast("Speech playback isn’t supported in this browser."); }
      const again = event.target.closest("[data-image-again]");
      if (again) {
        submitChat(again.dataset.imageAgain, null, { forceImage: true, seed: Math.floor(Math.random() * 999999) + 1 });
        return;
      }
      const refine = event.target.closest("[data-image-refine]");
      if (refine) {
        state.refiningPrompt = refine.dataset.imageRefine || "";
        state.selectedImage = null;
        setImageGenMode(true);
        updateAttachmentPreview();
        const input = $("#chatInput");
        if (input) { input.placeholder = "Describe how to refine this image (e.g., add clear labels, 3D cutaway style)…"; input.focus(); }
        return;
      }
      if (event.target.closest("[data-regenerate]")) { const lastUserIndex = state.chatHistory.map(item => item.role).lastIndexOf("user"); if (lastUserIndex < 0) return; state.chatHistory = state.chatHistory.slice(0, lastUserIndex + 1); const prompt = state.chatHistory.at(-1).content; submitChat(prompt, null, { regenerate: true }); }
    });
  }

  async function initDashboard() {
    if (!$("#dashProgress")) return;
    try {
      const [progress, careers, notes, events] = await Promise.all([api("/api/progress"), api("/api/careers"), api("/api/notes"), api("/api/hackathons")]);
      const p = progress.progress || progress;
      $("#dashProgress").textContent = `${p.percentage || 0}%`;
      $("#dashProgressDetail").textContent = `${p.completed || 0} of ${p.total_tasks || 0} roadmap items marked complete`;
      $("#dashCareerCount").textContent = String((careers.careers || []).length);
      $("#dashNotesCount").textContent = String((notes.notes || []).length);
      $("#dashHackathonCount").textContent = String((events.hackathons || []).length);
      const recent = $("#dashRecent"); recent.replaceChildren();
      const items = p.completed_items || [];
      if (!items.length) { const empty = element("div", "empty-inline", "No roadmap items have been marked complete yet. Choose a path and mark the steps you finish."); const link = element("a", "text-link", "Explore roadmaps →"); link.href = "/careers"; empty.append(link); recent.append(empty); }
      else items.slice(0, 3).forEach(item => { const row = element("div", "recent-item"); row.append(element("span", "recent-dot", "✓")); const copy = element("div"); copy.append(element("b", "", item.title || item.item_id), element("small", "", `${item.career || "Career path"} · ${item.stage || "Learning step"}`)); const link = element("a", "", "Open"); link.href = `/careers/${encodeURIComponent(item.career_id || "")}`; row.append(copy, link); recent.append(row); });
    } catch (error) { toast(`Could not load your learning summary: ${error.message}`); }
  }
  async function initCareers() {
    const grid = $("#careerGrid"); if (!grid) return;
    try {
      const data = await api("/api/careers"); state.careers = data.careers || [];
      const filter = $("#careerFilter");
      const paint = () => {
        const q = filter.value.trim().toLowerCase(); const careers = state.careers.filter(c => `${c.title} ${c.description} ${(c.skills || []).join(" ")} ${c.category || ""}`.toLowerCase().includes(q));
        grid.replaceChildren(); $("#careerCount").textContent = `${careers.length} paths`;
        if (!careers.length) { grid.append(element("p", "empty-state", "No career paths match that search.")); return; }
        careers.forEach((career, index) => {
          const card = element("article", "career-card"); const top = element("div", "career-card-top"); top.append(element("span", "career-icon", ["✦", "⌘", "⚛", "↗", "◈"][index % 5]), element("span", "level-badge", `${(career.steps || []).length} STAGES`));
          card.append(top, element("p", "eyebrow", career.category || "CAREER PATH"), element("h2", "", career.title), element("p", "muted", career.description || "Explore skills and learning stages for this path."));
          const meta = element("div", "career-meta"); (career.skills || []).slice(0, 3).forEach(skill => meta.append(element("span", "", skill))); card.append(meta);
          const link = element("a", "text-link", "Explore roadmap ↗"); link.href = `/careers/${encodeURIComponent(career.id)}`; card.append(link); grid.append(card);
        });
      };
      filter.addEventListener("input", paint); paint();
    } catch (error) { grid.replaceChildren(element("p", "empty-state", `Career paths could not be loaded: ${error.message}`)); }
  }
  async function initCareerDetail() {
    const root = $("#careerDetail"); if (!root) return;
    try {
      const data = await api(`/api/careers/${encodeURIComponent(root.dataset.careerId)}`); const career = data.career;
      root.replaceChildren();
      const hero = element("section", "career-detail-hero"); hero.append(element("p", "eyebrow", "CAREER ROADMAP"), element("h1", "", career.title), element("p", "muted", career.description || "Explore this career path step by step."));
      const meta = element("div", "career-detail-meta"); (career.skills || []).forEach(skill => meta.append(element("span", "level-badge", skill))); hero.append(meta); root.append(hero);
      const columns = element("div", "dashboard-grid section-block"); const stages = element("section", "panel"); stages.append(element("p", "eyebrow", "LEARNING ROADMAP"), element("h2", "", "Build your foundation, step by step"));
      (career.steps || []).forEach((step, index) => { const stage = element("article", "roadmap-stage"); stage.append(element("h3", "", `Stage ${index + 1}: ${step.title || "Learning stage"}`)); (step.topics || []).forEach(topic => stage.append(element("p", "", `• ${typeof topic === "string" ? topic : topic.title || topic.name || "Learning topic"}`))); if (step.project) stage.append(element("div", "stage-project", `Project: ${step.project}`)); stages.append(stage); });
      const side = element("aside", "panel"); side.append(element("p", "eyebrow", "KEEP MOVING"), element("h2", "", "Learn at your own pace"), element("p", "muted", "Mark roadmap items as you finish them in the classic workspace. Your recorded progress will appear in My Progress.")); const cta = element("a", "button button-primary", "Open learning workspace ↗"); cta.href = "/classic"; const ask = element("a", "button button-secondary", "Ask TINA about this path"); ask.href = `/assistant?q=${encodeURIComponent(`Help me explore the ${career.title} career path and choose a first learning step.`)}`; side.append(cta, ask); columns.append(stages, side); root.append(columns);
    } catch (error) { root.replaceChildren(element("div", "empty-state", `This career roadmap could not be loaded: ${error.message}`)); }
  }
  async function initLearning() {
    const form = $("#videoSearchForm"); if (!form) return;
    const status = $("#videoSearchStatus"), button = $("#videoSearchButton"), academicBox = $("#academicSearchResults");
    let youtubeAvailable = false;
    try {
      const data = await api("/api/discovery/status");
      youtubeAvailable = !!data.available;
      status.textContent = youtubeAvailable
        ? `YouTube video search + free academic & NASA/Wikimedia discovery ready.`
        : `Free academic, NASA & Wikimedia media discovery ready. (YouTube video search requires YOUTUBE_API_KEY.)`;
      button.disabled = false;
    } catch (error) { status.textContent = error.message; button.disabled = false; }
    form.addEventListener("submit", async event => {
      event.preventDefault(); const query = $("#videoSearchInput").value.trim(); if (!query) return;
      button.disabled = true; status.textContent = "Searching learning resources and media…";
      $("#videoResults").replaceChildren();
      if (academicBox) { academicBox.replaceChildren(); academicBox.hidden = true; }
      try {
        const tasks = [
          api(`/api/integrations/academic?q=${encodeURIComponent(query)}`).catch(() => ({ items: [] })),
          api(`/api/integrations/media?q=${encodeURIComponent(query)}`).catch(() => ({ items: [] })),
        ];
        if (youtubeAvailable) tasks.push(api("/api/discovery/videos", { method: "POST", body: JSON.stringify({ q: query }) }).catch(() => ({ videos: [] })));
        const [acadData, mediaData, ytData] = await Promise.all(tasks);
        const videos = ytData?.videos || [];
        const mediaItems = mediaData?.items || [];
        const acadItems = acadData?.items || [];
        videos.forEach(video => {
          const card = element("article", "video-card"); const img = element("img"); img.src = safeHref(video.thumbnail); img.alt = ""; img.loading = "lazy";
          const content = element("div"); content.append(element("b", "", video.title), element("small", "", video.channel));
          const link = element("a", "text-link", "Watch on YouTube ↗"); link.href = safeHref(video.url); link.target = "_blank"; link.rel = "noopener noreferrer";
          card.append(img, content, link); $("#videoResults").append(card);
        });
        mediaItems.forEach(item => {
          const card = element("article", "video-card");
          if (item.thumbnail) { const img = element("img"); img.src = safeHref(item.thumbnail); img.alt = ""; img.loading = "lazy"; card.append(img); }
          const content = element("div"); content.append(element("b", "", item.title), element("small", "", `${item.source} · ${item.license || "Open media"}`));
          const link = element("a", "text-link", `Open ${item.kind || "media"} ↗`); link.href = safeHref(item.url); link.target = "_blank"; link.rel = "noopener noreferrer";
          card.append(content, link); $("#videoResults").append(card);
        });
        if (academicBox && acadItems.length) {
          academicBox.hidden = false;
          acadItems.forEach(res => {
            const card = element("a", "resource-card"); card.href = safeHref(res.url); card.target = "_blank"; card.rel = "noopener noreferrer";
            card.append(element("span", "eyebrow", `${res.subject || "ACADEMIC"} · ${res.source}`), element("b", "", res.title), element("small", "", res.description || ""), element("i", "", "Open reference ↗"));
            academicBox.append(card);
          });
        }
        const total = videos.length + mediaItems.length + acadItems.length;
        status.textContent = total ? `Found ${total} learning results for “${query}”.` : `No results returned for “${query}”. Try another topic.`;
      } catch (error) { status.textContent = error.message; }
      finally { button.disabled = false; }
    });
    const fromQuery = new URLSearchParams(location.search).get("q"); if (fromQuery) { $("#videoSearchInput").value = fromQuery; form.requestSubmit(); }
  }
  function clearNoteForm() { $("#noteId").value = ""; $("#noteTitle").value = ""; $("#noteSubject").value = ""; $("#noteBody").value = ""; $("#noteUpdatedAt").textContent = "New note"; $("[data-note-delete]").hidden = true; $("[data-note-explain]").disabled = true; renderNotesList(); }
  function renderNotesList() {
    const list = $("#notesList"); if (!list) return; list.replaceChildren();
    if (!state.notes.length) { list.append(element("p", "empty-state", "No notes yet. Create a note to keep something useful.")); return; }
    state.notes.forEach(note => { const row = element("div", `note-item ${String(note.id) === $("#noteId").value ? "active" : ""}`); const open = element("button", "note-item-main", ""); open.type = "button"; open.append(element("b", "", note.title), element("small", "", `${note.subject || "Study note"} · ${formatDate(note.updated_at)}`)); open.addEventListener("click", () => openNote(note.id)); const del = element("button", "note-delete-small", "×"); del.type = "button"; del.setAttribute("aria-label", `Delete note ${note.title}`); del.addEventListener("click", () => deleteNote(note.id)); row.append(open, del); list.append(row); });
  }
  async function loadNotes() { const status = $("#notesStatus"); try { const data = await api("/api/notes"); state.notes = data.notes || []; if (status) status.textContent = `${state.notes.length} saved`; renderNotesList(); } catch (error) { if (status) status.textContent = error.message; } }
  async function openNote(id) { try { const data = await api(`/api/notes/${encodeURIComponent(id)}`); const note = data.note; $("#noteId").value = note.id; $("#noteTitle").value = note.title; $("#noteSubject").value = note.subject || ""; $("#noteBody").value = note.body; $("#noteUpdatedAt").textContent = `Updated ${formatDate(note.updated_at)}`; $("[data-note-delete]").hidden = false; $("[data-note-explain]").disabled = false; renderNotesList(); } catch (error) { toast(error.message); } }
  async function deleteNote(id = $("#noteId")?.value) { if (!id || !confirm("Delete this note? This cannot be undone.")) return; try { await api(`/api/notes/${encodeURIComponent(id)}`, { method: "DELETE" }); state.notes = state.notes.filter(note => String(note.id) !== String(id)); clearNoteForm(); loadNotes(); toast("Note deleted."); } catch (error) { toast(error.message); } }
  function initNotes() {
    if (!$("#noteForm")) return; loadNotes(); $("[data-note-new]")?.addEventListener("click", clearNoteForm); $("[data-note-delete]")?.addEventListener("click", () => deleteNote());
    $("[data-note-explain]")?.addEventListener("click", () => { const body = $("#noteBody").value.trim(); if (!body) return; location.href = `/assistant?q=${encodeURIComponent(`Please explain these study notes in clear steps:\n\n${body.slice(0, 3000)}`)}`; });
    $("[data-note-generate]")?.addEventListener("click", async () => {
      const topic = $("#noteTitle").value.trim() || prompt("Enter a topic to generate study notes for:")?.trim() || "";
      if (!topic) return;
      const subject = $("#noteSubject").value.trim() || "General";
      const sourceText = $("#noteBody").value.trim();
      const btn = $("[data-note-generate]");
      if (btn) btn.disabled = true;
      toast("Generating study notes with TINA…");
      try {
        const data = await api("/api/notes/generate", {
          method: "POST",
          body: JSON.stringify({ topic, subject, source_text: sourceText }),
        });
        const note = data.note;
        state.notes = [note, ...state.notes.filter(item => String(item.id) !== String(note.id))];
        $("#noteId").value = note.id;
        $("#noteTitle").value = note.title;
        $("#noteSubject").value = note.subject || "";
        $("#noteBody").value = note.body;
        $("#noteUpdatedAt").textContent = `Updated ${formatDate(note.updated_at)}`;
        $("[data-note-delete]").hidden = false;
        $("[data-note-explain]").disabled = false;
        renderNotesList();
        toast("AI study notes generated and saved.");
      } catch (error) {
        toast(error.message);
      } finally {
        if (btn) btn.disabled = false;
      }
    });
    $("#noteForm")?.addEventListener("submit", async event => { event.preventDefault(); const id = $("#noteId").value; const payload = { title: $("#noteTitle").value, subject: $("#noteSubject").value, body: $("#noteBody").value }; try { const data = await api(id ? `/api/notes/${encodeURIComponent(id)}` : "/api/notes", { method: id ? "PUT" : "POST", body: JSON.stringify(payload) }); state.notes = [data.note, ...state.notes.filter(note => String(note.id) !== String(data.note.id))]; $("#noteId").value = data.note.id; $("#noteUpdatedAt").textContent = `Updated ${formatDate(data.note.updated_at)}`; $("[data-note-delete]").hidden = false; $("[data-note-explain]").disabled = false; renderNotesList(); toast("Note saved."); } catch (error) { toast(error.message); } });
  }

  async function loadProgrammingDocs(query, language = "") {
    const box = $("#codingDocsResults"); if (!box) return;
    box.replaceChildren(element("p", "small-note", "Loading programming documentation and contests…"));
    try {
      const data = await api(`/api/integrations/programming?q=${encodeURIComponent(query)}&language=${encodeURIComponent(language)}`);
      box.replaceChildren();
      (data.resources || []).forEach(res => {
        const row = element("div", "recent-item"); row.append(element("span", "recent-dot", "⌘"));
        const copy = element("div"); copy.append(element("b", "", res.title), element("small", "", `${res.source} · ${res.summary || ""}`));
        const link = element("a", "", "Open"); link.href = safeHref(res.url); link.target = "_blank"; link.rel = "noopener noreferrer";
        row.append(copy, link); box.append(row);
      });
      (data.contests || []).slice(0, 3).forEach(contest => {
        const row = element("div", "recent-item"); row.append(element("span", "recent-dot", "♢"));
        const copy = element("div"); copy.append(element("b", "", contest.title), element("small", "", `Codeforces · ${contest.start_time} (${contest.duration_minutes} min)`));
        const link = element("a", "", "Contest"); link.href = safeHref(contest.url); link.target = "_blank"; link.rel = "noopener noreferrer";
        row.append(copy, link); box.append(row);
      });
      if (!box.children.length) box.append(element("p", "small-note", "No documentation matched that query."));
    } catch (error) { box.replaceChildren(element("p", "small-note", error.message)); }
  }
  async function initProgramming() {
    const list = $("#codingExerciseList"); if (!list) return;
    const status = $("#codingStatus");
    try {
      const data = await api("/api/lab/exercises"); state.exercises = data.exercises || []; status.textContent = `${state.exercises.length} guided exercises · Run unavailable`;
      const languages = data.languages || []; const filter = $("#codingLanguageFilter"); languages.forEach(language => { const option = element("option", "", language); option.value = language; filter.append(option); });
      const paint = () => { list.replaceChildren(); const q = filter.value; state.exercises.filter(ex => q === "all" || ex.language === q).forEach(ex => { const button = element("button", `exercise-option ${state.selectedExercise?.id === ex.id ? "active" : ""}`, ""); button.type = "button"; button.append(element("b", "", ex.title), element("small", "", `${ex.language} · ${ex.level}`)); button.addEventListener("click", () => chooseExercise(ex)); list.append(button); }); };
      filter.addEventListener("change", paint); paint();
      $$("[data-coach]").forEach(button => button.addEventListener("click", () => coach(button.dataset.coach)));
      $("#saveCodeButton")?.addEventListener("click", saveCode);
      $("#codingDocsBtn")?.addEventListener("click", () => {
        const q = $("#codingDocsQuery")?.value.trim() || state.selectedExercise?.title || "python";
        loadProgrammingDocs(q, state.selectedExercise?.language || $("#codingLanguageFilter")?.value || "");
      });
      loadProgrammingDocs("", "");
    } catch (error) { status.textContent = error.message; }
  }
  async function chooseExercise(exercise) {
    state.selectedExercise = exercise; $("#codingExerciseLanguage").textContent = exercise.language; $("#codingExerciseLevel").textContent = exercise.level; $("#codingExerciseTitle").textContent = exercise.title; $("#codingExerciseDescription").textContent = exercise.description; $("#codingExerciseHint").hidden = true; $("#codingCoachReply").textContent = "Choose Hint, Explain an issue, or Review my approach.";
    $("#saveCodeButton").disabled = false; $$("[data-coach]").forEach(button => { button.disabled = false; });
    try { const data = await api(`/api/lab/exercises/${encodeURIComponent(exercise.id)}/work`); $("#codingEditor").value = data.code; } catch (error) { $("#codingEditor").value = exercise.starter_code || ""; toast(error.message); }
    $$(".exercise-option").forEach(button => button.classList.toggle("active", button.querySelector("b")?.textContent === exercise.title));
    if ($("#codingDocsQuery")) $("#codingDocsQuery").value = exercise.title;
    loadProgrammingDocs(exercise.title, exercise.language);
  }
  async function saveCode() { if (!state.selectedExercise) return; try { await api(`/api/lab/exercises/${encodeURIComponent(state.selectedExercise.id)}/work`, { method: "PUT", body: JSON.stringify({ code: $("#codingEditor").value }) }); $("#codingStatus").textContent = "Your work is saved to your TINA account."; toast("Code saved."); } catch (error) { toast(error.message); } }
  async function coach(action) { if (!state.selectedExercise) return; const reply = $("#codingCoachReply"); reply.textContent = "TINA is preparing a response…"; try { const data = await api("/api/lab/coach", { method: "POST", body: JSON.stringify({ exercise_id: state.selectedExercise.id, action, code: $("#codingEditor").value, question: $("#codingQuestion").value }) }); reply.textContent = data.reply; } catch (error) { reply.textContent = error.message; } }
  async function loadLabs() { try { state.labCatalog = await api("/api/labs/catalog"); } catch (error) { toast(error.message); } }
  async function initPhysics() {
    if (!$("#physicsSimulation")) return; await loadLabs(); const select = $("#physicsSimulation"), catalog = state.labCatalog?.physics || [];
    catalog.forEach(sim => { const option = element("option", "", sim.title); option.value = sim.id; select.append(option); });
    function render() { const sim = catalog.find(item => item.id === select.value); if (!sim) return; $("#physicsTitle").textContent = sim.title; $("#physicsDescription").textContent = sim.description; $("#physicsFormula").textContent = `Model: ${sim.formula}`; const fields = $("#physicsParameters"); fields.replaceChildren(); sim.fields.forEach(field => { const label = element("label", "field-label", field.label); const input = element("input"); input.type = "number"; input.id = `physics-${field.id}`; input.min = field.min; input.max = field.max; input.step = field.step; input.value = field.default; label.append(input); fields.append(label); }); $("#physicsResult").textContent = "Adjust values and run the simulation to see calculated results."; $("#markPhysicsExplored").disabled = true; $("[data-ask-physics]").disabled = true; if ($("#physicsRefResult")) { $("#physicsRefResult").hidden = true; $("#physicsRefResult").replaceChildren(); } }
    select.addEventListener("change", render); render();
    let lastResult;
    $("#runPhysicsSimulation")?.addEventListener("click", async () => { const sim = catalog.find(item => item.id === select.value); const parameters = Object.fromEntries(sim.fields.map(field => [field.id, Number($(`#physics-${field.id}`).value)])); try { const data = await api("/api/labs/physics/simulate", { method: "POST", body: JSON.stringify({ simulation_id: sim.id, parameters }) }); lastResult = data; $("#physicsResult").textContent = `${data.explanation}\n\n${Object.entries(data.results).map(([key, value]) => `${key.replaceAll("_", " ")}: ${value}`).join("\n")}`; $("#markPhysicsExplored").disabled = false; $("[data-ask-physics]").disabled = false; } catch (error) { $("#physicsResult").textContent = error.message; } });
    $("#markPhysicsExplored")?.addEventListener("click", async () => { try { await api("/api/labs/completions", { method: "POST", body: JSON.stringify({ module: "physics", activity_id: select.value }) }); toast("Exploration marked. This is student-reported activity."); } catch (error) { toast(error.message); } });
    $("[data-ask-physics]")?.addEventListener("click", () => { if (lastResult) location.href = `/assistant?q=${encodeURIComponent(`Explain this physics simulation result in student-friendly steps: ${JSON.stringify(lastResult)}`)}`; });
    $("#physicsRefBtn")?.addEventListener("click", async () => {
      const box = $("#physicsRefResult"); if (!box) return;
      const sim = catalog.find(item => item.id === select.value);
      box.hidden = false; box.replaceChildren(element("p", "small-note", "Loading physics references…"));
      try {
        const data = await api(`/api/integrations/academic?q=${encodeURIComponent(sim?.title || "physics")}&subject=physics`);
        box.replaceChildren();
        (data.items || []).forEach(item => {
          const row = element("div", "recent-item"); row.append(element("span", "recent-dot", "⚛"));
          const copy = element("div"); copy.append(element("b", "", item.title), element("small", "", item.description));
          const link = element("a", "", item.source || "Open"); link.href = safeHref(item.url); link.target = "_blank"; link.rel = "noopener noreferrer";
          row.append(copy, link); box.append(row);
        });
      } catch (error) { box.replaceChildren(element("p", "small-note", error.message)); }
    });
  }
  async function initChemistry() {
    if (!$("#atomPanel")) return; await loadLabs(); const catalog = state.labCatalog?.chemistry || {};
    $$("[data-chem-tab]").forEach(button => button.addEventListener("click", () => { const balance = button.dataset.chemTab === "balance"; $("#atomPanel").hidden = balance; $("#balancePanel").hidden = !balance; $$("[data-chem-tab]").forEach(tab => { const active = tab === button; tab.classList.toggle("active", active); tab.setAttribute("aria-pressed", String(active)); }); }));
    let atomResult;
    $("#exploreAtomButton")?.addEventListener("click", async () => { try { const data = await api("/api/labs/chemistry/atom", { method: "POST", body: JSON.stringify({ protons: Number($("#atomProtons").value), neutrons: Number($("#atomNeutrons").value), electrons: Number($("#atomElectrons").value) }) }); atomResult = data; $("#atomResult").textContent = `${data.element} · atomic number ${data.atomic_number} · mass number ${data.mass_number} · charge ${data.charge} (${data.classification}). ${data.explanation}`; $("[data-ask-atom]").disabled = false; } catch (error) { $("#atomResult").textContent = error.message; } });
    $("[data-ask-atom]")?.addEventListener("click", () => { if (atomResult) location.href = `/assistant?q=${encodeURIComponent(`Explain this atomic structure result: ${JSON.stringify(atomResult)}`)}`; });
    const reactionSelect = $("#reactionSelect"); (catalog.reactions || []).forEach(reaction => { const option = element("option", "", reaction.title); option.value = reaction.id; reactionSelect.append(option); });
    function renderReaction() { const reaction = (catalog.reactions || []).find(item => item.id === reactionSelect.value); if (!reaction) return; const split = reaction.equation.length === 4 ? 2 : 2; $("#reactionEquation").textContent = `${reaction.equation.slice(0, split).join(" + ")} → ${reaction.equation.slice(split).join(" + ")}`; const fields = $("#reactionCoefficientFields"); fields.replaceChildren(); reaction.equation.forEach((compound, index) => { const label = element("label", "field-label", `${compound} coefficient`); const input = element("input"); input.type = "number"; input.id = `coef-${index}`; input.min = "1"; input.max = "100"; input.step = "1"; input.value = "1"; label.append(input); fields.append(label); }); $("#reactionResult").textContent = "Enter coefficients and check your answer."; $("[data-ask-reaction]").disabled = true; }
    reactionSelect?.addEventListener("change", renderReaction); renderReaction(); let reactionResult;
    $("#checkReactionButton")?.addEventListener("click", async () => { const reaction = catalog.reactions.find(item => item.id === reactionSelect.value); const coefficients = reaction.equation.map((_, index) => Number($(`#coef-${index}`).value)); try { const data = await api("/api/labs/chemistry/balance", { method: "POST", body: JSON.stringify({ reaction_id: reaction.id, coefficients }) }); reactionResult = data; $("#reactionResult").textContent = data.feedback + (data.atoms_per_side ? `\nAtom counts: ${JSON.stringify(data.atoms_per_side)}` : ""); $("[data-ask-reaction]").disabled = false; } catch (error) { $("#reactionResult").textContent = error.message; } });
    $("[data-ask-reaction]")?.addEventListener("click", () => { if (reactionResult) location.href = `/assistant?q=${encodeURIComponent(`Help me understand my chemical equation balance result: ${JSON.stringify(reactionResult)}`)}`; });
    $("#chemLookupBtn")?.addEventListener("click", async () => {
      const q = $("#chemLookupInput")?.value.trim(); const out = $("#chemLookupResult");
      if (!q || !out) return;
      out.textContent = "Looking up compound in PubChem…";
      try {
        const data = await api(`/api/integrations/academic?q=${encodeURIComponent(q)}&subject=chemistry`);
        const lines = (data.items || []).map(item => `${item.title} [${item.source}]\n${item.description}\nReference: ${item.url}`);
        out.textContent = lines.length ? lines.join("\n\n") : "No compound data found.";
      } catch (error) { out.textContent = error.message; }
    });
  }

  function initProjects() {
    const grid = $("#projectGrid"); if (!grid) return;
    const input = $("#projectSearch"), difficulty = $("#projectDifficulty"), empty = $("#projectEmpty");
    const filter = () => { const q = input.value.toLowerCase().trim(), level = difficulty.value; let count = 0; $$(".project-card", grid).forEach(card => { const visible = (!q || `${card.dataset.title} ${card.dataset.tags}`.toLowerCase().includes(q)) && (level === "all" || card.dataset.level === level); card.hidden = !visible; if (visible) count++; }); empty.hidden = count > 0; };
    input.addEventListener("input", filter); difficulty.addEventListener("change", filter);
  }
  async function initStudio() {
    if (!$("#studioImageStatus")) return;
    try { state.studioStatus = await api("/api/studio/status"); const image = state.studioStatus.image; $("#studioImageStatus").textContent = image.available ? `Connected · ${image.provider}` : image.reason; $("#generateStudioImage").disabled = !image.available; $("#studioVideoStatus").textContent = state.studioStatus.video.reason; } catch (error) { $("#studioImageStatus").textContent = error.message; $("#studioVideoStatus").textContent = "Status unavailable"; }
    $("#generateStudioImage")?.addEventListener("click", async () => { const button = $("#generateStudioImage"), prompt = $("#studioImagePrompt").value.trim(); if (!prompt) { toast("Add an image description first."); return; } button.disabled = true; $("#studioGenerationStatus").textContent = "Generating your image…"; try { const data = await api("/api/studio/image", { method: "POST", body: JSON.stringify({ prompt }) }); const imageData = typeof data.image === "string" ? data.image : data.image?.url; $("#studioGeneratedImage").src = imageData?.startsWith("data:") || imageData?.startsWith("https:") ? imageData : `data:image/jpeg;base64,${imageData || ""}`; $("#studioImageCaption").textContent = `${prompt} · ${data.remaining_today} image requests remain in the last 24 hours.`; $("#downloadStudioImage").href = $("#studioGeneratedImage").src; $("#studioImageResult").hidden = false; $("#studioGenerationStatus").textContent = "Image ready."; } catch (error) { $("#studioGenerationStatus").textContent = error.message; } finally { button.disabled = !state.studioStatus?.image?.available; } });
  }

  async function initHackathons() {
    if (!$("#hackathonForm")) return;
    const sources = $("#hackathonSources"), list = $("#hackathonList");
    try { const data = await api("/api/hackathons/sources"); sources.replaceChildren(); (data.sources || []).forEach(source => { const card = element("a", "source-card"); card.href = source.url; card.target = "_blank"; card.rel = "noopener noreferrer"; card.append(element("b", "", source.name), element("small", "", source.description), element("i", "", "Open official site ↗")); sources.append(card); }); } catch (error) { sources.textContent = error.message; }
    async function refresh() {
      try { const data = await api("/api/hackathons"); state.hackathons = data.hackathons || []; list.replaceChildren(); if (!state.hackathons.length) { list.append(element("p", "empty-state", "No opportunities saved yet. Add an official event link to start a plan.")); return; }
        state.hackathons.forEach(item => {
          const card = element("article", "saved-opportunity"); card.append(element("h3", "", item.title)); if (item.deadline) card.append(element("p", "", `Deadline: ${item.deadline}`)); const link = element("a", "", "Open official event page ↗"); link.href = item.source_url; link.target = "_blank"; link.rel = "noopener noreferrer"; card.append(link); if (item.eligibility) card.append(element("p", "", `Eligibility notes: ${item.eligibility}`));
          const row = element("div", "button-row"); const select = element("select"); ["saved", "preparing", "submitted", "closed"].forEach(status => { const option = element("option", "", status[0].toUpperCase() + status.slice(1)); option.value = status; if (status === item.status) option.selected = true; select.append(option); }); select.setAttribute("aria-label", `Status for ${item.title}`); select.addEventListener("change", async () => { try { await api(`/api/hackathons/${item.id}`, { method: "PUT", body: JSON.stringify({ status: select.value }) }); toast("Event status updated."); } catch (error) { toast(error.message); } }); const del = element("button", "button button-danger", "Remove"); del.type = "button"; del.addEventListener("click", async () => { if (!confirm(`Remove “${item.title}” from your saved opportunities?`)) return; try { await api(`/api/hackathons/${item.id}`, { method: "DELETE" }); refresh(); } catch (error) { toast(error.message); } }); row.append(select, del); card.append(row);
          const checklist = element("div", "checklist"); (item.checklist || []).forEach((entry, index) => { const label = element("label", "checklist-row"); const checkbox = element("input"); checkbox.type = "checkbox"; checkbox.checked = !!entry.done; const text = element("span", "", entry.label); checkbox.addEventListener("change", async () => { const updated = item.checklist.map((task, i) => i === index ? { ...task, done: checkbox.checked } : task); try { await api(`/api/hackathons/${item.id}`, { method: "PUT", body: JSON.stringify({ checklist: updated }) }); } catch (error) { checkbox.checked = !checkbox.checked; toast(error.message); } }); label.append(checkbox, text); checklist.append(label); }); card.append(checklist); list.append(card);
        });
      } catch (error) { list.textContent = error.message; }
    }
    await refresh();
    $("#hackathonForm")?.addEventListener("submit", async event => { event.preventDefault(); const status = $("#hackathonFormStatus"); status.textContent = "Saving…"; try { await api("/api/hackathons", { method: "POST", body: JSON.stringify({ title: $("#hackathonTitle").value, source_url: $("#hackathonUrl").value, deadline: $("#hackathonDeadline").value, eligibility: $("#hackathonEligibility").value, theme: $("#hackathonTheme").value, problem_statement: $("#hackathonProblem").value }) }); event.target.reset(); status.textContent = "Opportunity saved."; await refresh(); } catch (error) { status.textContent = error.message; } });
  }
  async function initProgress() {
    if (!$("#progressPercent")) return;
    try {
      const data = await api("/api/progress"); const p = data.progress || data; const percentage = p.percentage || 0;
      $("#progressPercent").textContent = `${percentage}%`; $("#progressBar").style.width = `${percentage}%`; $("#progressSummaryText").textContent = `${p.completed || 0} of ${p.total_tasks || 0} roadmap items marked complete`; $("#progressCompleted").textContent = String(p.completed || 0);
      const labs = [...(p.labs?.physics || []), ...(p.labs?.chemistry || [])]; $("#progressLabs").textContent = String(labs.length);
      const careerRoot = $("#progressCareers"); careerRoot.replaceChildren(); Object.entries(p.by_career || {}).forEach(([id, career]) => { const row = element("div", "progress-career"); row.append(element("b", "", career.title || id), element("small", "", `${career.completed} / ${career.total} · ${career.percentage}%`)); const track = element("div", "progress-track"); const fill = element("span"); fill.style.width = `${career.percentage || 0}%`; track.append(fill); row.append(track); careerRoot.append(row); });
      const chart = $("#progressActivity"); chart.replaceChildren(); const days = p.activity?.week || []; const max = Math.max(1, ...days.map(day => day.completions || 0)); days.forEach(day => { const col = element("div", "activity-day"); const track = element("div", "activity-bar-track"); const bar = element("span", "activity-bar"); bar.style.height = `${Math.max(4, ((day.completions || 0) / max) * 100)}%`; bar.title = `${day.completions} completion${day.completions === 1 ? "" : "s"}`; track.append(bar); col.append(track, element("small", "", new Date(`${day.date}T00:00:00Z`).toLocaleDateString(undefined, { weekday: "short", timeZone: "UTC" }))); chart.append(col); });
      $("#progressTrackingSince").textContent = p.activity?.tracking_since ? `Tracking since ${formatDate(p.activity.tracking_since)} · times shown in UTC` : "Activity appears here after you complete and mark a roadmap item.";
      const items = $("#completedItems"); items.replaceChildren(); if (!(p.completed_items || []).length) items.append(element("p", "empty-state", "No roadmap items marked complete yet. Choose a roadmap and check off what you finish.")); else p.completed_items.forEach(item => { const row = element("div", "completed-item"); row.append(element("span", "", "✓"), element("b", "", `${item.career || "Career"} · ${item.stage || "Stage"} · ${item.title}`)); items.append(row); });
    } catch (error) { $("#progressSummaryText").textContent = error.message; }
  }
  async function initSettings() {
    const form = $("#settingsForm"); if (!form) return;
    try { const auth = await api("/api/auth/me"); state.auth = auth; updateUserUI(auth); const settings = auth.settings || {}; $("#settingName").value = auth.user?.name || ""; $("#settingTheme").value = settings.theme || "dark"; $("#settingEducation").value = settings.education_level || ""; $("#settingBranch").value = settings.branch || ""; $("#settingLanguage").value = settings.preferred_language || "English"; $("#settingGoals").value = settings.learning_goals || ""; $("#settingMemoryEnabled").checked = !!settings.memory_enabled; } catch (error) { $("#settingsStatus").textContent = error.message; }
    form.addEventListener("submit", async event => { event.preventDefault(); const status = $("#settingsStatus"); status.textContent = "Saving…"; const payload = { name: $("#settingName").value, theme: $("#settingTheme").value, education_level: $("#settingEducation").value, branch: $("#settingBranch").value, preferred_language: $("#settingLanguage").value, learning_goals: $("#settingGoals").value, memory_enabled: $("#settingMemoryEnabled").checked }; try { const data = await api("/api/auth/settings", { method: "PUT", body: JSON.stringify(payload) }); status.textContent = "Preferences saved."; state.auth.settings = data.settings; updateUserUI(state.auth); setTheme(data.settings.theme); toast("Preferences saved."); } catch (error) { status.textContent = error.message; } });
    $("[data-delete-account]")?.addEventListener("click", async () => { if (!confirm("Delete account / clear data? TINA notes, saved chats, and learning records for this profile will be permanently removed.")) return; try { const data = await api("/api/auth/account", { method: "DELETE" }); state.csrf = data.csrf_token || ""; toast("TINA data was cleared."); if (state.auth?.is_authenticated) location.href = "/"; } catch (error) { toast(error.message); } });
    $("[data-logout]")?.addEventListener("click", async () => { try { const data = await api("/api/auth/logout", { method: "POST" }); state.csrf = data.csrf_token || ""; location.href = "/"; } catch (error) { toast(error.message); } });
  }
  async function initJobs() {
    const grid = $("#jobsGrid"); if (!grid) return;
    const empty = $("#jobsEmptyFallback"), count = $("#jobsCount"), input = $("#jobSearchInput"), loc = $("#jobLocationSelect"), btn = $("#jobsSearchBtn");
    async function loadJobs() {
      const q = input?.value.trim() || "";
      const locationVal = loc?.value || "India";
      const remote = locationVal === "Remote" ? "1" : "0";
      if (count) count.textContent = "Loading opportunities…";
      try {
        const data = await api(`/api/integrations/careers/jobs?q=${encodeURIComponent(q)}&location=${encodeURIComponent(locationVal)}&remote=${remote}`);
        const jobs = data.jobs || [];
        grid.replaceChildren();
        if (!jobs.length) {
          grid.hidden = true; if (empty) empty.hidden = false;
          if (count) count.textContent = "0 listings found";
          return;
        }
        if (empty) empty.hidden = true;
        grid.hidden = false;
        if (count) count.textContent = `${jobs.length} live listings · ${(data.providers || []).join(", ")}`;
        jobs.forEach(job => {
          const card = element("article", "career-card");
          const top = element("div", "career-card-top");
          top.append(element("span", "career-icon", "◎"), element("span", "level-badge", job.remote ? "REMOTE" : job.source.toUpperCase()));
          card.append(top, element("p", "eyebrow", `${job.company} · ${job.source}`), element("h2", "", job.title), element("p", "muted", job.location || "See listing"));
          const meta = element("div", "career-meta");
          (job.tags || []).slice(0, 3).forEach(tag => meta.append(element("span", "", tag)));
          if (job.published_at) meta.append(element("span", "", formatDate(job.published_at)));
          card.append(meta);
          const link = element("a", "text-link", "View listing ↗"); link.href = safeHref(job.url); link.target = "_blank"; link.rel = "noopener noreferrer";
          card.append(link); grid.append(card);
        });
      } catch (error) {
        grid.hidden = true; if (empty) empty.hidden = false;
        if (count) count.textContent = error.message;
      }
    }
    btn?.addEventListener("click", loadJobs);
    input?.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); loadJobs(); } });
    loc?.addEventListener("change", loadJobs);
    loadJobs();
  }
  function initResources() {
    const input = $("#resourceSearch"); if (!input) return;
    const cards = $$("#resourceGrid .resource-card"), liveGrid = $("#liveResourceGrid"), liveStatus = $("#liveResourceStatus"), liveBtn = $("#resourceLiveSearchBtn"), staticGrid = $("#resourceGrid");
    let activeTab = "curated";
    const filterCurated = () => {
      const query = input.value.trim().toLowerCase(); let shown = 0;
      cards.forEach(card => { const visible = !query || `${card.dataset.search} ${card.textContent}`.toLowerCase().includes(query); card.hidden = !visible; if (visible) shown++; });
      $("#resourceCount").textContent = `${shown} resource${shown === 1 ? "" : "s"}`;
    };
    async function runLiveTab() {
      if (!liveGrid || !liveStatus) return;
      const q = input.value.trim();
      if (activeTab === "curated") {
        if (staticGrid) staticGrid.hidden = false;
        liveGrid.hidden = true; liveStatus.hidden = true;
        if (liveBtn) liveBtn.hidden = true;
        filterCurated(); return;
      }
      if (staticGrid) staticGrid.hidden = true;
      liveGrid.hidden = false; liveStatus.hidden = false;
      if (liveBtn) liveBtn.hidden = false;
      liveGrid.replaceChildren();
      if (activeTab === "weather" && !q) {
        liveStatus.textContent = "Enter a city name (e.g. Hyderabad, Bengaluru, Delhi) and click Search live APIs. TINA only fetches weather for a location you provide.";
        $("#resourceCount").textContent = "Location required";
        return;
      }
      if (activeTab !== "news" && !q) {
        const defaults = { academic: "Newton's laws", books: "machine learning", media: "solar system" };
        input.value = defaults[activeTab] || "science";
      }
      const query = input.value.trim();
      liveStatus.textContent = "Fetching live results…";
      try {
        if (activeTab === "academic") {
          const data = await api(`/api/integrations/academic?q=${encodeURIComponent(query)}`);
          (data.items || []).forEach(item => {
            const card = element("a", "resource-card"); card.href = safeHref(item.url); card.target = "_blank"; card.rel = "noopener noreferrer";
            card.append(element("span", "eyebrow", `${item.subject} · ${item.source}`), element("b", "", item.title), element("small", "", item.description || ""), element("i", "", "Open reference ↗"));
            liveGrid.append(card);
          });
        } else if (activeTab === "books") {
          const data = await api(`/api/integrations/books?q=${encodeURIComponent(query)}`);
          (data.items || []).forEach(item => {
            const card = element("a", "resource-card"); card.href = safeHref(item.url); card.target = "_blank"; card.rel = "noopener noreferrer";
            card.append(element("span", "eyebrow", `${item.kind.toUpperCase()} · ${item.source}${item.year ? ` · ${item.year}` : ""}`), element("b", "", item.title), element("small", "", `${item.authors} — ${item.summary}`), element("i", "", "Read / view ↗"));
            liveGrid.append(card);
          });
        } else if (activeTab === "news") {
          const data = await api(`/api/integrations/news?q=${encodeURIComponent(query)}`);
          (data.articles || []).forEach(art => {
            const card = element("a", "resource-card"); card.href = safeHref(art.url); card.target = "_blank"; card.rel = "noopener noreferrer";
            card.append(element("span", "eyebrow", `${art.category} · ${art.source}`), element("b", "", art.title), element("small", "", `${art.published_at ? formatDate(art.published_at) + " · " : ""}${art.summary || ""}`), element("i", "", "Read article ↗"));
            liveGrid.append(card);
          });
        } else if (activeTab === "weather") {
          const data = await api(`/api/integrations/weather?location=${encodeURIComponent(query)}`);
          const w = data.weather, aq = data.air_quality || {}, ag = data.agriculture || {};
          const wCard = element("article", "resource-card");
          wCard.append(element("span", "eyebrow", "WEATHER · OPEN-METEO"), element("b", "", data.location.name), element("small", "", `${w.condition} · ${w.temperature_c}°C (feels ${w.feels_like_c}°C) · Humidity ${w.humidity_pct}% · Wind ${w.wind_speed_kmh} km/h`), element("i", "", `Observed ${w.observed_at || "now"}`));
          liveGrid.append(wCard);
          const aqCard = element("article", "resource-card");
          aqCard.append(element("span", "eyebrow", "ENVIRONMENT & AGRICULTURE"), element("b", "", "Air Quality & Soil Metrics"), element("small", "", `AQI: ${aq.european_aqi ?? "N/A"} · PM2.5: ${aq.pm2_5 ?? "N/A"} · Soil Temp: ${ag.surface_soil_temp_c ?? "N/A"}°C · Soil Moisture: ${ag.surface_soil_moisture_m3_m3 ?? "N/A"} m³/m³ · Solar: ${ag.nasa_solar_irradiance_kwh_m2_day ?? "N/A"} kWh/m²/day`), element("i", "", "Open-Meteo + NASA POWER"));
          liveGrid.append(aqCard);
        } else if (activeTab === "media") {
          const data = await api(`/api/integrations/media?q=${encodeURIComponent(query)}`);
          (data.items || []).forEach(item => {
            const card = element("a", "video-card"); card.href = safeHref(item.url); card.target = "_blank"; card.rel = "noopener noreferrer";
            if (item.thumbnail) { const img = element("img"); img.src = safeHref(item.thumbnail); img.alt = ""; img.loading = "lazy"; card.append(img); }
            const content = element("div"); content.append(element("b", "", item.title), element("small", "", `${item.source} · ${item.license}`));
            card.append(content, element("span", "text-link", `Open ${item.kind} ↗`));
            liveGrid.append(card);
          });
        }
        const count = liveGrid.children.length;
        liveStatus.textContent = count ? `Loaded ${count} live results.` : "No live results found for that query.";
        $("#resourceCount").textContent = `${count} live result${count === 1 ? "" : "s"}`;
      } catch (error) { liveStatus.textContent = error.message; $("#resourceCount").textContent = "0 results"; }
    }
    $$("[data-res-tab]").forEach(btn => btn.addEventListener("click", () => {
      activeTab = btn.dataset.resTab;
      $$("[data-res-tab]").forEach(t => t.classList.toggle("active", t === btn));
      runLiveTab();
    }));
    input.addEventListener("input", () => { if (activeTab === "curated") filterCurated(); });
    input.addEventListener("keydown", e => { if (e.key === "Enter" && activeTab !== "curated") { e.preventDefault(); runLiveTab(); } });
    liveBtn?.addEventListener("click", runLiveTab);
  }

  document.addEventListener("DOMContentLoaded", () => {
    initGlobalShell();
    initDashboard(); initAssistant(); initCareers(); initCareerDetail(); initLearning(); initNotes(); initProgramming(); initPhysics(); initChemistry(); initProjects(); initStudio(); initHackathons(); initProgress(); initSettings(); initResources(); initJobs();
  });
})();
