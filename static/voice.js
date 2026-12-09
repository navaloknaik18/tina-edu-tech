/* =========================================================
   TINA VOICE ASSISTANT (Speech-to-Text & Multilingual TTS)
   ========================================================= */
(function (global) {
  "use strict";

  const LANG_MAP = {
    English: "en-IN",
    Telugu: "te-IN",
    Hindi: "hi-IN"
  };

  let recognition = null;
  let listening = false;
  let activeUtterance = null;
  let autoSpeakEnabled = localStorage.getItem("tina-auto-speak") === "1";

  function resolveLang(preferredLanguage) {
    return LANG_MAP[preferredLanguage] || "en-IN";
  }

  function stripMarkdownForSpeech(text) {
    return String(text || "")
      .replace(/```[\s\S]*?```/g, " Code block omitted. ")
      .replace(/`([^`]+)`/g, "$1")
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, "$1")
      .replace(/^#{1,6}\s+/gm, "")
      .replace(/[*_~>#|]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function supportsRecognition() {
    return Boolean(global.SpeechRecognition || global.webkitSpeechRecognition);
  }

  function supportsSynthesis() {
    return Boolean(global.speechSynthesis && global.SpeechSynthesisUtterance);
  }

  function stopSpeaking() {
    if (supportsSynthesis()) {
      global.speechSynthesis.cancel();
    }
    activeUtterance = null;
  }

  function speakText(text, preferredLanguage = "English", onStateChange = null) {
    if (!supportsSynthesis()) {
      return false;
    }

    stopSpeaking();
    const clean = stripMarkdownForSpeech(text);
    if (!clean) return false;

    const utterance = new global.SpeechSynthesisUtterance(clean);
    const targetLang = resolveLang(preferredLanguage);
    utterance.lang = targetLang;
    utterance.rate = 1.0;
    utterance.pitch = 1.0;

    const voices = global.speechSynthesis.getVoices();
    const matchedVoice =
      voices.find(v => v.lang.toLowerCase() === targetLang.toLowerCase()) ||
      voices.find(v => v.lang.toLowerCase().startsWith(targetLang.split("-")[0]));
    if (matchedVoice) {
      utterance.voice = matchedVoice;
    }

    utterance.onstart = () => onStateChange?.(true);
    utterance.onend = () => {
      activeUtterance = null;
      onStateChange?.(false);
    };
    utterance.onerror = () => {
      activeUtterance = null;
      onStateChange?.(false);
    };

    activeUtterance = utterance;
    global.speechSynthesis.speak(utterance);
    return true;
  }

  function stopListening() {
    if (recognition && listening) {
      try {
        recognition.stop();
      } catch {
        // Ignore stop errors if already ended
      }
    }
    listening = false;
  }

  function toggleListening({ preferredLanguage = "English", onTranscript, onStatus, onError }) {
    if (!supportsRecognition()) {
      onError?.("Voice input is not supported in this browser. Try Chrome or Edge.");
      return false;
    }

    if (listening) {
      stopListening();
      onStatus?.(false);
      return false;
    }

    // Interrupt TTS if TINA is currently speaking
    stopSpeaking();

    const SpeechRec = global.SpeechRecognition || global.webkitSpeechRecognition;
    recognition = new SpeechRec();
    recognition.lang = resolveLang(preferredLanguage);
    recognition.interimResults = true;
    recognition.continuous = false;

    recognition.onstart = () => {
      listening = true;
      onStatus?.(true);
    };

    recognition.onresult = event => {
      let transcript = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        transcript += event.results[i][0].transcript;
      }
      const isFinal = event.results[event.results.length - 1]?.isFinal;
      onTranscript?.(transcript.trim(), Boolean(isFinal));
    };

    recognition.onerror = event => {
      listening = false;
      onStatus?.(false);
      if (event.error !== "aborted") {
        onError?.(`Voice input error: ${event.error}`);
      }
    };

    recognition.onend = () => {
      listening = false;
      onStatus?.(false);
    };

    recognition.start();
    return true;
  }

  function isAutoSpeakEnabled() {
    return autoSpeakEnabled;
  }

  function setAutoSpeakEnabled(enabled) {
    autoSpeakEnabled = Boolean(enabled);
    localStorage.setItem("tina-auto-speak", autoSpeakEnabled ? "1" : "0");
    if (!autoSpeakEnabled) stopSpeaking();
    return autoSpeakEnabled;
  }

  global.TINAVoice = {
    supportsRecognition,
    supportsSynthesis,
    toggleListening,
    stopListening,
    speakText,
    stopSpeaking,
    isAutoSpeakEnabled,
    setAutoSpeakEnabled,
    isSpeaking: () => Boolean(activeUtterance) || (supportsSynthesis() && global.speechSynthesis.speaking)
  };
})(window);
