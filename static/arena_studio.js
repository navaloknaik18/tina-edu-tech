(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

  const MAX_REF_BYTES = 5 * 1024 * 1024;
  const ALLOWED_REF_TYPES = ["image/jpeg", "image/png", "image/webp"];

  const arenaState = {
    status: null,
    csrf: "",
    activeMode: "chat",
    imageRefFile: null,
    videoRefFile: null,
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  async function ensureCsrf() {
    if (arenaState.csrf) return arenaState.csrf;
    const res = await fetch("/api/auth/me", { credentials: "same-origin" });
    const data = await res.json().catch(() => ({}));
    arenaState.csrf = data.csrf_token || "";
    return arenaState.csrf;
  }

  async function fetchJson(url, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = new Headers(options.headers || {});
    if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
      const token = await ensureCsrf();
      if (token) headers.set("X-CSRF-Token", token);
    }
    const response = await fetch(url, { ...options, method, headers, credentials: "same-origin" });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || data.success === false) {
      const err = new Error(data.error || `Request failed (${response.status}).`);
      err.status = response.status;
      err.code = data.code || "";
      err.payload = data;
      throw err;
    }
    return data;
  }

  function safeArenaMediaUrl(url) {
    return typeof url === "string" && /^\/api\/arena\/media\/\d+(\?download=1)?$/.test(url) ? url : "";
  }

  function updateModelSelect(selectEl, models, fallbackLabel) {
    if (!selectEl) return;
    selectEl.replaceChildren();
    if (!models || !models.length) {
      const opt = el("option", "", fallbackLabel);
      opt.value = "";
      selectEl.append(opt);
      selectEl.disabled = true;
      return;
    }
    models.forEach((modelId) => {
      const opt = el("option", "", modelId);
      opt.value = modelId;
      selectEl.append(opt);
    });
    selectEl.disabled = false;
  }

  function setRefPreview(previewEl, file, onClear) {
    if (!previewEl) return;
    previewEl.replaceChildren();
    if (!file) {
      previewEl.hidden = true;
      return;
    }
    previewEl.hidden = false;
    const label = el("span", "", `Selected: ${file.name} (${Math.max(1, Math.round(file.size / 1024))} KB)`);
    const removeBtn = el("button", "arena-clear-ref", "Remove");
    removeBtn.type = "button";
    removeBtn.addEventListener("click", onClear);
    previewEl.append(label, removeBtn);
  }

  function validateRefFile(file) {
    if (!file) return null;
    if (!ALLOWED_REF_TYPES.includes(file.type)) {
      return "Unsupported image format. Please choose a JPG, PNG, or WebP image.";
    }
    if (file.size > MAX_REF_BYTES) {
      return "Image is too large. Please choose a file up to 5 MB.";
    }
    return null;
  }

  function applyArenaStatusToChat(status) {
    arenaState.status = status;
    const badge = $("#arenaStatusBadge");
    if (badge) {
      if (!status.configured) {
        badge.textContent = "Arena AI: Not configured";
        badge.className = "creative-provider-badge is-neutral";
      } else if (status.discovery_error) {
        badge.textContent = "Arena AI: Connection issue";
        badge.className = "creative-provider-badge is-warn";
      } else {
        badge.textContent = `Arena AI: ${status.model_count || 0} models discovered`;
        badge.className = "creative-provider-badge is-ok";
      }
    }

    const imgCap = status.capabilities?.image_generation || {};
    const vidCap = status.capabilities?.text_to_video || {};

    const imgPill = $("#arenaImageCapPill");
    const imgNotice = $("#arenaImageNotice");
    if (imgPill) {
      imgPill.textContent = imgCap.available ? "API available" : (status.configured ? "API unavailable" : "Key required");
      imgPill.className = `status-pill ${imgCap.available ? "status-available" : "status-neutral"}`;
    }
    if (imgNotice) {
      imgNotice.textContent = imgCap.available
        ? "Arena AI reports image-generation capability for the selected model."
        : (imgCap.reason || "Image generation is unavailable through Arena AI's documented public API.");
    }
    updateModelSelect($("#arenaImageModel"), imgCap.models, "No verified Arena image model");

    const vidPill = $("#arenaVideoCapPill");
    const vidNotice = $("#arenaVideoNotice");
    if (vidPill) {
      vidPill.textContent = vidCap.available ? "API available" : (status.configured ? "API unavailable" : "Key required");
      vidPill.className = `status-pill ${vidCap.available ? "status-available" : "status-neutral"}`;
    }
    if (vidNotice) {
      vidNotice.textContent = vidCap.available
        ? "Arena AI reports video-generation capability for the selected model."
        : (vidCap.reason || "Video generation is unavailable through Arena AI's documented public API.");
    }
    updateModelSelect($("#arenaVideoModel"), vidCap.models, "No verified Arena video model");
  }

  function applyArenaStatusToStudio(status) {
    const statusLine = $("#arenaStudioStatus");
    const capList = $("#arenaStudioCapList");
    if (!statusLine || !capList) return;

    if (!status.configured) {
      statusLine.textContent = "Not configured — set ARENA_API_KEY locally in .env to enable GET /v1/models discovery.";
    } else if (status.discovery_error) {
      statusLine.textContent = `Configured, discovery error: ${status.discovery_error}`;
    } else {
      statusLine.textContent = `Connected · ${status.model_count || 0} models discovered via GET /v1/models`;
    }

    capList.replaceChildren();
    const labels = [
      ["text_chat", "Text chat & routing"],
      ["image_input", "Image input (vision)"],
      ["image_generation", "Image generation"],
      ["image_editing", "Image editing"],
      ["text_to_video", "Text-to-video"],
      ["image_to_video", "Image-to-video"],
    ];
    labels.forEach(([key, label]) => {
      const info = status.capabilities?.[key] || {};
      const li = el("li", `arena-cap-item ${info.available ? "is-on" : "is-off"}`);
      li.append(
        el("span", "arena-cap-dot", info.available ? "✓" : "—"),
        el("span", "arena-cap-label", label),
        el("small", "arena-cap-state", info.available ? `${(info.models || []).length} model(s)` : "Unavailable")
      );
      capList.append(li);
    });
  }

  function switchCreativeMode(mode) {
    const next = ["chat", "image", "video"].includes(mode) ? mode : "chat";
    arenaState.activeMode = next;
    $$("[data-creative-mode]").forEach((btn) => {
      const active = btn.dataset.creativeMode === next;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", String(active));
    });
    const imgPanel = $("#arenaImagePanel");
    const vidPanel = $("#arenaVideoPanel");
    if (imgPanel) imgPanel.hidden = next !== "image";
    if (vidPanel) vidPanel.hidden = next !== "video";
  }

  function appendMediaToChat(kind, payload) {
    const list = $("#chatMessages");
    if (!list) return;
    const safeUrl = safeArenaMediaUrl(payload.media_url);
    const safeDl = safeArenaMediaUrl(payload.download_url);
    if (!safeUrl) return;

    const row = el("article", "message tina-message");
    row.append(el("span", "message-avatar", "✦"));
    const body = el("div", "message-content");
    body.append(el("b", "", "TINA · ARENA AI"));
    const fig = el("figure", "chat-generated-figure");
    if (kind === "video") {
      const video = document.createElement("video");
      video.src = safeUrl;
      video.controls = true;
      video.preload = "metadata";
      video.className = "arena-video-player";
      fig.append(video);
    } else {
      const img = document.createElement("img");
      img.src = safeUrl;
      img.alt = payload.prompt ? `Generated image: ${payload.prompt}` : "Generated Arena image";
      img.loading = "lazy";
      fig.append(img);
    }
    fig.append(el("figcaption", "", `Prompt: ${payload.prompt || ""}${payload.model ? ` · ${payload.model}` : ""}`));
    body.append(fig);
    if (safeDl) {
      const tools = el("div", "message-tools");
      const dl = el("a", "chat-tool-link", kind === "video" ? "Download video" : "Download image");
      dl.href = safeDl;
      dl.setAttribute("download", "");
      tools.append(dl);
      body.append(tools);
    }
    row.append(body);
    list.append(row);
    list.scrollTop = list.scrollHeight;
  }

  async function submitArenaMedia(kind) {
    const isVideo = kind === "video";
    const promptEl = $(isVideo ? "#arenaVideoPrompt" : "#arenaImagePrompt");
    const modelEl = $(isVideo ? "#arenaVideoModel" : "#arenaImageModel");
    const statusEl = $(isVideo ? "#arenaVideoActionStatus" : "#arenaImageActionStatus");
    const resultEl = $(isVideo ? "#arenaVideoResult" : "#arenaImageResult");
    const submitBtn = $(isVideo ? "#arenaVideoSubmit" : "#arenaImageSubmit");
    const refFile = isVideo ? arenaState.videoRefFile : arenaState.imageRefFile;

    const prompt = (promptEl?.value || "").trim();
    if (!prompt) {
      if (statusEl) statusEl.textContent = `Enter a ${kind} description first.`;
      return;
    }

    if (submitBtn) submitBtn.disabled = true;
    if (statusEl) statusEl.textContent = "Checking Arena AI API…";
    if (resultEl) {
      resultEl.hidden = true;
      resultEl.replaceChildren();
    }

    try {
      let data;
      const endpoint = isVideo ? "/api/arena/videos/generate" : "/api/arena/images/generate";
      if (refFile) {
        const form = new FormData();
        form.set("prompt", prompt);
        if (modelEl?.value) form.set("model", modelEl.value);
        form.set("image", refFile);
        data = await fetchJson(endpoint, { method: "POST", body: form });
      } else {
        data = await fetchJson(endpoint, {
          method: "POST",
          body: JSON.stringify({ prompt, model: modelEl?.value || "" }),
        });
      }

      if (statusEl) statusEl.textContent = "Generated via Arena AI.";
      if (resultEl) {
        const safeUrl = safeArenaMediaUrl(data.media_url);
        const safeDl = safeArenaMediaUrl(data.download_url);
        if (safeUrl) {
          resultEl.hidden = false;
          if (isVideo) {
            const vid = document.createElement("video");
            vid.src = safeUrl;
            vid.controls = true;
            vid.className = "arena-video-player";
            resultEl.append(vid);
          } else {
            const img = document.createElement("img");
            img.src = safeUrl;
            img.alt = data.prompt || "Arena generated image";
            resultEl.append(img);
          }
          if (safeDl) {
            const dl = el("a", "text-link", isVideo ? "Download video" : "Download image");
            dl.href = safeDl;
            dl.setAttribute("download", "");
            resultEl.append(dl);
          }
          appendMediaToChat(kind, data);
        }
      }
    } catch (err) {
      if (statusEl) statusEl.textContent = err.message;
      if (resultEl) {
        resultEl.hidden = false;
        resultEl.append(el("p", "arena-error-box", err.message));
      }
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  }

  async function loadArenaStatus({ refresh = false } = {}) {
    try {
      if (refresh) {
        const refreshed = await fetchJson("/api/arena/models?refresh=1");
        applyArenaStatusToChat(refreshed);
        applyArenaStatusToStudio(refreshed);
        return;
      }
      const status = await fetchJson("/api/arena/status");
      applyArenaStatusToChat(status);
      applyArenaStatusToStudio(status);
    } catch (err) {
      const fallback = {
        configured: false,
        discovery_error: err.message,
        model_count: 0,
        capabilities: {},
      };
      applyArenaStatusToChat(fallback);
      applyArenaStatusToStudio(fallback);
    }
  }

  function initArenaUI() {
    const hasChat = !!$(".creative-mode-bar");
    const hasStudio = !!$("#arenaStudioCard");
    if (!hasChat && !hasStudio) return;

    if (hasChat) {
      $$("[data-creative-mode]").forEach((btn) => {
        btn.addEventListener("click", () => switchCreativeMode(btn.dataset.creativeMode));
      });

      $("#arenaImageRef")?.addEventListener("change", (event) => {
        const file = event.target.files?.[0] || null;
        const validationError = validateRefFile(file);
        if (validationError) {
          event.target.value = "";
          if ($("#arenaImageActionStatus")) $("#arenaImageActionStatus").textContent = validationError;
          return;
        }
        arenaState.imageRefFile = file;
        setRefPreview($("#arenaImageRefPreview"), file, () => {
          arenaState.imageRefFile = null;
          if ($("#arenaImageRef")) $("#arenaImageRef").value = "";
          setRefPreview($("#arenaImageRefPreview"), null);
        });
      });

      $("#arenaVideoRef")?.addEventListener("change", (event) => {
        const file = event.target.files?.[0] || null;
        const validationError = validateRefFile(file);
        if (validationError) {
          event.target.value = "";
          if ($("#arenaVideoActionStatus")) $("#arenaVideoActionStatus").textContent = validationError;
          return;
        }
        arenaState.videoRefFile = file;
        setRefPreview($("#arenaVideoRefPreview"), file, () => {
          arenaState.videoRefFile = null;
          if ($("#arenaVideoRef")) $("#arenaVideoRef").value = "";
          setRefPreview($("#arenaVideoRefPreview"), null);
        });
      });

      $("#arenaImageSubmit")?.addEventListener("click", () => submitArenaMedia("image"));
      $("#arenaVideoSubmit")?.addEventListener("click", () => submitArenaMedia("video"));

      $("#arenaUseExistingImage")?.addEventListener("click", () => {
        const prompt = ($("#arenaImagePrompt")?.value || "").trim();
        switchCreativeMode("chat");
        const chatInput = $("#chatInput");
        if (chatInput && prompt) chatInput.value = prompt;
        const toggle = $("#chatImageGenToggle");
        if (toggle && toggle.getAttribute("aria-pressed") !== "true") toggle.click();
        chatInput?.focus();
      });
    }

    if (hasStudio) {
      $("#arenaRefreshModels")?.addEventListener("click", () => loadArenaStatus({ refresh: true }));
    }

    loadArenaStatus();
  }

  document.addEventListener("DOMContentLoaded", initArenaUI);
})();
