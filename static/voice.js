(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);

  const FEMALE_NAME_HINTS = [
    "neerja", "shruti", "swara", "pallavi", "ava", "aria", "jenny", "sonia",
    "samantha", "karen", "moira", "tessa", "victoria", "veena", "heera",
    "kalpana", "lekha", "ananya", "kanya", "zira", "hazel", "susan",
    "fiona", "serena", "female", "natural",
  ];

  const state = {
    csrf: "",
    mode: "idle", // idle | listening | processing | speaking | paused
    neuralAvailable: false,
    prefs: {
      voice_enabled: true,
      voice_id: "auto",
      voice_speed: 1.0,
      voice_volume: 1.0,
      auto_speak: false,
      wake_word_enabled: false,
      preferred_language: "English",
    },
    voicesCatalog: [],
    audio: null,
    audioUrl: null,
    recognition: null,
    wakeRecognition: null,
    wakeActive: false,
    continuousMode: false,
    continuousSubmit: null,
    lastSpokenText: "",
    onTranscriptCallback: null,
  };

  function detectLangLocale(text, fallbackLang = "English") {
    if (/[\u0C00-\u0C7F]/.test(text || "")) return "te-IN";
    if (/[\u0900-\u097F]/.test(text || "")) return "hi-IN";
    if (/[\u0B80-\u0BFF]/.test(text || "")) return "ta-IN";
    const pref = String(fallbackLang || "English").toLowerCase();
    if (pref.includes("telugu") || pref === "te" || pref === "te-in") return "te-IN";
    if (pref.includes("hindi") || pref === "hi" || pref === "hi-in") return "hi-IN";
    if (pref.includes("tamil") || pref === "ta" || pref === "ta-in") return "ta-IN";
    return "en-IN";
  }

  function cleanMathForSpeech(expr) {
    return String(expr || "")
      .replace(/\\frac\{([^}]+)\}\{([^}]+)\}/g, " $1 over $2 ")
      .replace(/\\(?:frac|sqrt|times|cdot|div|pm|leq|geq|neq|approx|sum|int|alpha|beta|gamma|delta|theta|pi|sigma|lambda|omega|text|mathrm|mathbf)\b/g, " ")
      .replace(/[{}^_]/g, " ");
  }

  function sanitizeClientText(text) {
    return String(text || "")
      .replace(/```[\s\S]*?```/g, " code example omitted for speech ")
      .replace(/^\s*\|?\s*:?-{2,}:?(?:\s*\|\s*:?-{2,}:?)+\s*\|?\s*$/gm, " ")
      .replace(/^\s*([-*_])\1{2,}\s*$/gm, " ")
      .replace(/\$\$([\s\S]*?)\$\$/g, (_, expr) => ` ${cleanMathForSpeech(expr)} `)
      .replace(/(?<!\\)\$(?!\s|\d+(?:\.\d+)?\s)([^$\n]{1,120})(?<!\s)\$/g, (_, expr) => ` ${cleanMathForSpeech(expr)} `)
      .replace(/\[([^\]]+)\]\([^\)]+\)/g, "$1")
      .replace(/\[\s*\d+(?:\s*,\s*\d+)*\s*\]/g, " ")
      .replace(/`([^`]+)`/g, "$1")
      .replace(/https?:\/\/\S+/g, " ")
      .replace(/\s*\|\s*/g, ", ")
      .replace(/[*_~#>\\{}^]+/g, " ")
      .replace(/(?:,\s*){2,}/g, ", ")
      .replace(/\s+/g, " ")
      .replace(/^[\s,]+|[\s,]+$/g, "")
      .slice(0, 1800);
  }

  async function ensureCsrf() {
    if (state.csrf) return state.csrf;
    try {
      const res = await fetch("/api/auth/me", { credentials: "same-origin" });
      if (res.ok) {
        const data = await res.json();
        state.csrf = data.csrf_token || "";
      }
    } catch (_) {
      /* ignore */
    }
    return state.csrf;
  }

  async function refreshPreferences() {
    try {
      const res = await fetch("/api/voice/status", { credentials: "same-origin" });
      if (!res.ok) return state.prefs;
      const data = await res.json();
      state.neuralAvailable = Boolean(data.neural_tts_available);
      state.prefs = { ...state.prefs, ...(data.preferences || {}) };
      state.voicesCatalog = data.voices || [];
      updateHud();
      if (state.prefs.voice_enabled && state.prefs.wake_word_enabled && !state.wakeActive) {
        startWakeWord();
      } else if ((!state.prefs.voice_enabled || !state.prefs.wake_word_enabled) && state.wakeActive) {
        stopWakeWord();
      }
    } catch (_) {
      /* graceful offline */
    }
    return state.prefs;
  }

  function ensureHud() {
    let hud = $("#tinaVoiceHud");
    if (hud) return hud;
    hud = document.createElement("div");
    hud.id = "tinaVoiceHud";
    hud.className = "tina-voice-hud";
    hud.hidden = true;
    hud.setAttribute("role", "status");
    hud.setAttribute("aria-live", "polite");
    hud.innerHTML = `
      <span class="tina-voice-orb" aria-hidden="true"><span></span><span></span><span></span></span>
      <span class="tina-voice-label" id="tinaVoiceLabel">TINA Voice ready</span>
      <button type="button" class="tina-voice-btn" id="tinaVoicePause" aria-label="Pause or resume voice">Pause</button>
      <button type="button" class="tina-voice-btn" id="tinaVoiceStop" aria-label="Stop voice">Stop</button>
    `;
    document.body.appendChild(hud);

    $("#tinaVoicePause")?.addEventListener("click", () => {
      if (state.mode === "speaking") pause();
      else if (state.mode === "paused") resume();
    });
    $("#tinaVoiceStop")?.addEventListener("click", () => stop());
    return hud;
  }

  function setMode(mode, labelText = "") {
    state.mode = mode;
    document.body.dataset.voiceState = mode;
    updateHud(labelText);
  }

  function updateHud(customLabel = "") {
    const hud = ensureHud();
    const label = $("#tinaVoiceLabel", hud);
    const pauseBtn = $("#tinaVoicePause", hud);
    if (state.mode === "idle") {
      hud.hidden = true;
      hud.dataset.mode = "idle";
      return;
    }
    hud.hidden = false;
    hud.dataset.mode = state.mode;
    const defaults = {
      listening: "Listening…",
      processing: "Thinking…",
      speaking: "TINA is speaking",
      paused: "Voice paused",
    };
    if (label) label.textContent = customLabel || defaults[state.mode] || "TINA Voice";
    if (pauseBtn) {
      pauseBtn.hidden = !(state.mode === "speaking" || state.mode === "paused");
      pauseBtn.textContent = state.mode === "paused" ? "Resume" : "Pause";
    }
  }

  function pickFemaleBrowserVoice(locale) {
    if (!("speechSynthesis" in window)) return null;
    const voices = window.speechSynthesis.getVoices() || [];
    if (!voices.length) return null;
    const langPrefix = String(locale || "en-IN").toLowerCase().split("-")[0];

    const scored = voices.map(v => {
      const name = String(v.name || "").toLowerCase();
      const vlang = String(v.lang || "").toLowerCase();
      let score = 0;
      if (vlang === String(locale).toLowerCase()) score += 40;
      else if (vlang.startsWith(langPrefix)) score += 25;
      else if (langPrefix === "en" && vlang.startsWith("en")) score += 20;
      if (FEMALE_NAME_HINTS.some(h => name.includes(h))) score += 30;
      if (name.includes("online") || name.includes("natural") || name.includes("neural")) score += 15;
      if (/\b(male|david|mark|george|ravi|mohan|prabhat|hemant|valluvar)\b/.test(name)) score -= 25;
      return { voice: v, score };
    });
    scored.sort((a, b) => b.score - a.score);
    return scored[0]?.voice || null;
  }

  function cleanupAudio() {
    if (state.audio) {
      try {
        state.audio.pause();
        state.audio.src = "";
      } catch (_) {
        /* ignore */
      }
      state.audio = null;
    }
    if (state.audioUrl) {
      URL.revokeObjectURL(state.audioUrl);
      state.audioUrl = null;
    }
  }

  function stop() {
    cleanupAudio();
    if ("speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch (_) {
        /* ignore */
      }
    }
    stopListening();
    setMode("idle");
  }

  function interrupt() {
    cleanupAudio();
    if ("speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch (_) {
        /* ignore */
      }
    }
    if (state.mode === "speaking" || state.mode === "paused") {
      setMode("idle");
    }
  }

  function pause() {
    if (state.audio && !state.audio.paused) {
      state.audio.pause();
      setMode("paused");
      return;
    }
    if ("speechSynthesis" in window && window.speechSynthesis.speaking) {
      window.speechSynthesis.pause();
      setMode("paused");
    }
  }

  function resume() {
    if (state.audio && state.audio.paused) {
      state.audio.play().catch(() => {});
      setMode("speaking");
      return;
    }
    if ("speechSynthesis" in window && window.speechSynthesis.paused) {
      window.speechSynthesis.resume();
      setMode("speaking");
    }
  }

  function speakWithBrowser(text, locale, onComplete) {
    if (!("speechSynthesis" in window)) {
      setMode("idle");
      return false;
    }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    const chosen = pickFemaleBrowserVoice(locale);
    if (chosen) utterance.voice = chosen;
    utterance.lang = locale;
    utterance.rate = Math.max(0.7, Math.min(1.6, Number(state.prefs.voice_speed) || 1.0));
    utterance.volume = Math.max(0.0, Math.min(1.0, Number(state.prefs.voice_volume) ?? 1.0));
    utterance.pitch = 1.04; // warm natural female inflection without sounding artificial
    utterance.onstart = () => setMode("speaking");
    utterance.onend = () => {
      setMode("idle");
      if (typeof onComplete === "function") onComplete();
    };
    utterance.onerror = () => setMode("idle");
    setMode("speaking");
    window.speechSynthesis.speak(utterance);
    return true;
  }

  async function speak(rawText, options = {}) {
    if (!state.prefs.voice_enabled && !options.force) return false;
    const text = sanitizeClientText(rawText);
    if (!text) return false;
    interrupt();
    state.lastSpokenText = text;
    const locale = detectLangLocale(text, options.language || state.prefs.preferred_language);
    const onComplete = typeof options.onComplete === "function" ? options.onComplete : null;

    if (state.neuralAvailable) {
      try {
        setMode("processing", "Preparing TINA’s voice…");
        const csrf = await ensureCsrf();
        const res = await fetch("/api/voice/synthesize", {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": csrf,
          },
          body: JSON.stringify({
            text,
            voice_id: options.voice_id || state.prefs.voice_id || "auto",
            language: options.language || state.prefs.preferred_language,
            speed: options.speed ?? state.prefs.voice_speed,
            volume: options.volume ?? state.prefs.voice_volume,
          }),
        });
        if (res.ok && res.headers.get("content-type")?.includes("audio")) {
          const blob = await res.blob();
          const url = URL.createObjectURL(blob);
          const audio = new Audio(url);
          audio.volume = Math.max(0.0, Math.min(1.0, Number(state.prefs.voice_volume) ?? 1.0));
          state.audio = audio;
          state.audioUrl = url;
          audio.onended = () => {
            cleanupAudio();
            setMode("idle");
            if (onComplete) onComplete();
          };
          audio.onerror = () => {
            cleanupAudio();
            speakWithBrowser(text, locale, onComplete);
          };
          setMode("speaking");
          await audio.play();
          return true;
        }
      } catch (_) {
        /* fallback gracefully below */
      }
    }
    return speakWithBrowser(text, locale, onComplete);
  }

  function stopListening() {
    if (state.recognition) {
      try {
        state.recognition.stop();
      } catch (_) {
        /* ignore */
      }
      state.recognition = null;
    }
    if (state.mode === "listening") setMode("idle");
  }

  function listen({ onTranscript, onError, targetInput } = {}) {
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) {
      onError?.("Voice input isn’t supported in this browser. You can type your message instead.");
      return false;
    }
    // Barge-in: interrupt TINA if she is speaking when the user activates the mic
    interrupt();
    stopListening();

    const recognition = new Recognition();
    recognition.lang = detectLangLocale("", state.prefs.preferred_language);
    recognition.interimResults = true;
    recognition.continuous = false;
    state.recognition = recognition;
    setMode("listening", "Listening… speak now");

    let finalText = "";
    recognition.onresult = event => {
      let interim = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const transcript = event.results[i][0].transcript;
        if (event.results[i].isFinal) finalText += ` ${transcript}`;
        else interim += transcript;
      }
      const combined = `${finalText} ${interim}`.trim();
      if (targetInput && combined) {
        targetInput.value = combined;
      }
      if (interim) updateHud(`Listening: ${interim.slice(0, 48)}`);
    };
    recognition.onerror = () => {
      state.recognition = null;
      setMode("idle");
      onError?.("Voice input could not start. Check your browser’s microphone permissions.");
    };
    recognition.onend = () => {
      state.recognition = null;
      const result = finalText.trim();
      setMode("idle");
      if (result) {
        if (typeof onTranscript === "function") onTranscript(result);
        else if (targetInput) targetInput.focus();
      }
    };
    try {
      recognition.start();
      return true;
    } catch (_) {
      state.recognition = null;
      setMode("idle");
      return false;
    }
  }

  function startWakeWord() {
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition || state.wakeActive) return false;
    const rec = new Recognition();
    rec.continuous = true;
    rec.interimResults = true;
    rec.lang = "en-IN";
    state.wakeRecognition = rec;
    state.wakeActive = true;

    rec.onresult = event => {
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const phrase = String(event.results[i][0].transcript || "").toLowerCase();
        if (/\b(hey tina|ok tina|hi tina)\b/.test(phrase)) {
          interrupt();
          const input = $("#chatInput");
          if (input) input.focus();
          setMode("listening", "Hey! I’m listening…");
          setTimeout(() => {
            if (state.mode === "listening") setMode("idle");
          }, 3000);
          break;
        }
      }
    };
    rec.onerror = () => {
      state.wakeActive = false;
      state.wakeRecognition = null;
    };
    rec.onend = () => {
      if (state.wakeActive && state.prefs.wake_word_enabled && state.prefs.voice_enabled) {
        try {
          rec.start();
        } catch (_) {
          state.wakeActive = false;
        }
      } else {
        state.wakeActive = false;
      }
    };
    try {
      rec.start();
      return true;
    } catch (_) {
      state.wakeActive = false;
      state.wakeRecognition = null;
      return false;
    }
  }

  function stopWakeWord() {
    state.wakeActive = false;
    if (state.wakeRecognition) {
      try {
        state.wakeRecognition.stop();
      } catch (_) {
        /* ignore */
      }
      state.wakeRecognition = null;
    }
  }

  async function initVoiceSettingsPanel() {
    const form = $("#jarvisVoiceForm");
    if (!form) return;
    const status = $("#jarvisVoiceStatus");
    const select = $("#voiceIdSelect");
    const badge = $("#voiceProviderBadge");

    await refreshPreferences();

    if (select && state.voicesCatalog.length) {
      select.innerHTML = "";
      state.voicesCatalog.forEach(v => {
        const opt = document.createElement("option");
        opt.value = v.id;
        opt.textContent = v.name;
        select.append(opt);
      });
    }

    if (badge) {
      badge.textContent = state.neuralAvailable
        ? "Neural female voices active (edge-tts)"
        : "Browser female voice fallback active (install optional edge-tts for neural voices)";
    }

    const syncForm = () => {
      if ($("#voiceEnabled")) $("#voiceEnabled").checked = Boolean(state.prefs.voice_enabled);
      if (select) select.value = state.prefs.voice_id || "auto";
      if ($("#voiceSpeed")) $("#voiceSpeed").value = String(state.prefs.voice_speed ?? 1.0);
      if ($("#voiceSpeedValue")) $("#voiceSpeedValue").textContent = `${Number(state.prefs.voice_speed ?? 1.0).toFixed(2)}×`;
      if ($("#voiceVolume")) $("#voiceVolume").value = String(state.prefs.voice_volume ?? 1.0);
      if ($("#voiceVolumeValue")) $("#voiceVolumeValue").textContent = `${Math.round(Number(state.prefs.voice_volume ?? 1.0) * 100)}%`;
      if ($("#voiceAutoSpeak")) $("#voiceAutoSpeak").checked = Boolean(state.prefs.auto_speak);
      if ($("#voiceWakeWord")) $("#voiceWakeWord").checked = Boolean(state.prefs.wake_word_enabled);
    };
    syncForm();

    $("#voiceSpeed")?.addEventListener("input", e => {
      if ($("#voiceSpeedValue")) $("#voiceSpeedValue").textContent = `${Number(e.target.value).toFixed(2)}×`;
    });
    $("#voiceVolume")?.addEventListener("input", e => {
      if ($("#voiceVolumeValue")) $("#voiceVolumeValue").textContent = `${Math.round(Number(e.target.value) * 100)}%`;
    });

    $("#voiceTestEnglish")?.addEventListener("click", () => {
      speak("Hi! I’m TINA, your personal assistant. I’m ready to help you learn, code, and organize your day.", {
        force: true,
        language: "English",
      });
    });
    $("#voiceTestTelugu")?.addEventListener("click", () => {
      speak("నమస్కారం! నేను టీనా, మీ వ్యక్తిగత సహాయకురాలిని. ఈరోజు మీకు ఎలా సహాయపడగలను?", {
        force: true,
        language: "Telugu",
      });
    });

    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (status) status.textContent = "Saving voice settings…";
      try {
        const csrf = await ensureCsrf();
        const res = await fetch("/api/voice/preferences", {
          method: "PUT",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
          body: JSON.stringify({
            voice_enabled: Boolean($("#voiceEnabled")?.checked),
            voice_id: select?.value || "auto",
            voice_speed: Number($("#voiceSpeed")?.value || 1.0),
            voice_volume: Number($("#voiceVolume")?.value || 1.0),
            auto_speak: Boolean($("#voiceAutoSpeak")?.checked),
            wake_word_enabled: Boolean($("#voiceWakeWord")?.checked),
          }),
        });
        const data = await res.json();
        if (!res.ok || data.success === false) throw new Error(data.error || "Could not save voice settings.");
        state.prefs = { ...state.prefs, ...(data.preferences || {}) };
        if (state.prefs.voice_enabled && state.prefs.wake_word_enabled) startWakeWord();
        else stopWakeWord();
        if (status) status.textContent = "Voice preferences saved.";
      } catch (err) {
        if (status) status.textContent = err.message;
      }
    });
  }

  function setContinuousMode(enabled, submitCallback = null) {
    state.continuousMode = Boolean(enabled);
    if (submitCallback) state.continuousSubmit = submitCallback;
    const btn = $("[data-voice-continuous]");
    if (btn) btn.setAttribute("aria-pressed", state.continuousMode ? "true" : "false");
    if (!state.continuousMode) {
      stop();
    }
    return state.continuousMode;
  }

  function afterReplySpoken() {
    if (!state.continuousMode || !state.prefs.voice_enabled) return;
    const input = $("#chatInput");
    listen({
      targetInput: input,
      onTranscript: text => {
        if (input) input.value = text;
        if (typeof state.continuousSubmit === "function") state.continuousSubmit(text);
      },
    });
  }

  function replay(rawText = "", options = {}) {
    const target = String(rawText || state.lastSpokenText || "").trim();
    if (!target) return Promise.resolve(false);
    return speak(target, { ...options, force: true });
  }

  window.tinaVoice = {
    speak,
    replay,
    pause,
    resume,
    stop,
    interrupt,
    listen,
    stopListening,
    startWakeWord,
    stopWakeWord,
    setContinuousMode,
    afterReplySpoken,
    refreshPreferences,
    setProcessing: (active, label = "Thinking…") => setMode(active ? "processing" : "idle", label),
    getState: () => ({
      mode: state.mode,
      continuousMode: state.continuousMode,
      neuralAvailable: state.neuralAvailable,
      lastSpokenText: state.lastSpokenText,
      prefs: { ...state.prefs },
    }),
  };

  document.addEventListener("DOMContentLoaded", () => {
    refreshPreferences();
    initVoiceSettingsPanel();
  });
})();
