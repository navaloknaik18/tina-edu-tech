(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

  const state = {
    csrf: "",
    languages: [],
    runners: null,
    dailyChallenge: null,
    mode: "practice",
    language: "python",
    problems: [],
    selected: null,
    runnerCases: [],
    hintLevel: 0,
    lastStdout: "",
    lastStderr: "",
    lastPassed: 0,
    lastTotal: 0,
    pyodide: null,
    pyodidePromise: null,
    sqlJsPromise: null,
    progress: null,
  };

  async function ensureCsrf() {
    if (state.csrf) return state.csrf;
    const res = await fetch("/api/auth/me", { credentials: "same-origin" });
    if (res.ok) {
      const d = await res.json();
      state.csrf = d.csrf_token || "";
    }
    return state.csrf;
  }

  async function api(url, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = new Headers(options.headers || {});
    if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    if (!["GET", "HEAD", "OPTIONS"].includes(method)) headers.set("X-CSRF-Token", await ensureCsrf());
    const res = await fetch(url, { credentials: "same-origin", ...options, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data.success === false) throw new Error(data.error || `Request failed (${res.status})`);
    return data;
  }

  function el(tag, cls = "", text = "") {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }

  // ---- Lightweight XSS-safe syntax highlighter ----
  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  const KW_SETS = {
    python: /\b(def|return|if|elif|else|for|while|in|and|or|not|import|from|as|class|try|except|finally|with|pass|break|continue|True|False|None|lambda|yield|range|print|input|int|str|list|dict|set|len|sum)\b/g,
    javascript: /\b(function|const|let|var|return|if|else|for|while|of|in|new|class|try|catch|finally|true|false|null|undefined|async|await|break|continue|console)\b/g,
    sql: /\b(SELECT|FROM|WHERE|GROUP BY|ORDER BY|HAVING|JOIN|LEFT JOIN|INNER JOIN|ON|AS|AND|OR|NOT|IS|NULL|INSERT|INTO|VALUES|CREATE|TABLE|INTEGER|TEXT|PRIMARY|KEY|ASC|DESC|ROUND|AVG|COUNT|SUM|MAX|MIN|LIMIT)\b/gi,
    c: /\b(int|char|float|double|void|long|short|const|return|if|else|for|while|do|switch|case|break|continue|struct|include|sizeof|printf|scanf)\b/g,
    cpp: /\b(int|char|float|double|void|bool|auto|const|return|if|else|for|while|do|switch|case|break|continue|class|struct|namespace|using|std|vector|string|include|cout|cin|endl|true|false)\b/g,
    java: /\b(public|private|protected|class|static|void|int|double|float|boolean|char|String|return|if|else|for|while|new|import|try|catch|finally|true|false|null|System|Scanner)\b/g,
  };

  function highlightCode(code, lang) {
    const src = escapeHtml(code || "");
    const kwRegex = KW_SETS[lang] || KW_SETS.python;
    const isHashComment = lang === "python";
    const isSqlComment = lang === "sql";

    const lines = src.split("\n").map(line => {
      let commentPart = "";
      let codePart = line;
      if (isHashComment) {
        const idx = line.indexOf("#");
        if (idx >= 0) { codePart = line.slice(0, idx); commentPart = line.slice(idx); }
      } else if (isSqlComment) {
        const idx = line.indexOf("--");
        if (idx >= 0) { codePart = line.slice(0, idx); commentPart = line.slice(idx); }
      } else {
        const idx = line.indexOf("//");
        if (idx >= 0) { codePart = line.slice(0, idx); commentPart = line.slice(idx); }
      }
      codePart = codePart
        .replace(/(&quot;[^&]*&quot;|'[^']*'|"[^"]*")/g, '<span class="tok-str">$1</span>')
        .replace(/\b(\d+(?:\.\d+)?)\b/g, '<span class="tok-num">$1</span>')
        .replace(kwRegex, '<span class="tok-kw">$&</span>');
      if (commentPart) commentPart = `<span class="tok-com">${commentPart}</span>`;
      return codePart + commentPart;
    });
    return lines.join("\n") + "\n";
  }

  function syncEditorHighlight() {
    const input = $("#cpCodeInput");
    const pre = $("#cpCodeHighlight");
    if (!input || !pre) return;
    pre.innerHTML = highlightCode(input.value, state.language);
    pre.scrollTop = input.scrollTop;
    pre.scrollLeft = input.scrollLeft;
  }

  // ---- Isolated Browser Runners (Zero Flask execution!) ----
  function runJsInWorker(code, stdinText, timeoutMs = 2500) {
    return new Promise(resolve => {
      const start = performance.now();
      const workerCode = `
        self.onmessage = function(ev) {
          const { code, input } = ev.data;
          const logs = [];
          const safeConsole = {
            log: (...args) => logs.push(args.map(a => typeof a === 'object' ? JSON.stringify(a) : String(a)).join(' ')),
            error: (...args) => logs.push(args.map(String).join(' ')),
          };
          try {
            const fn = new Function('input', 'console', '"use strict";\\n' + code);
            fn(String(input || ''), safeConsole);
            self.postMessage({ stdout: logs.join('\\n'), stderr: '' });
          } catch (err) {
            self.postMessage({ stdout: logs.join('\\n'), stderr: err ? (err.name + ': ' + err.message) : 'Runtime error' });
          }
        };
      `;
      const blob = new Blob([workerCode], { type: "application/javascript" });
      const url = URL.createObjectURL(blob);
      const worker = new Worker(url);
      let settled = false;
      const done = payload => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        worker.terminate();
        URL.revokeObjectURL(url);
        resolve({ ...payload, runtime_ms: Math.round(performance.now() - start), source: "browser_worker" });
      };
      const timer = setTimeout(() => done({ stdout: "", stderr: "Time Limit Exceeded (>2.5s)." }), timeoutMs);
      worker.onmessage = e => done(e.data);
      worker.onerror = e => done({ stdout: "", stderr: e.message || "Worker execution error." });
      worker.postMessage({ code, input: stdinText });
    });
  }

  function loadScriptOnce(src) {
    return new Promise((resolve, reject) => {
      const existing = document.querySelector(`script[data-tina-cdn="${src}"]`);
      if (existing) { existing.addEventListener("load", resolve); existing.addEventListener("error", reject); return; }
      const s = document.createElement("script");
      s.src = src;
      s.async = true;
      s.dataset.tinaCdn = src;
      s.onload = resolve;
      s.onerror = () => reject(new Error("Could not load isolated browser runtime (check internet connection)."));
      document.head.appendChild(s);
    });
  }

  async function ensurePyodide() {
    if (state.pyodide) return state.pyodide;
    if (!state.pyodidePromise) {
      state.pyodidePromise = (async () => {
        setStatus("Loading Python WASM sandbox (Pyodide)…");
        await loadScriptOnce("https://cdn.jsdelivr.net/pyodide/v0.26.4/full/pyodide.js");
        const py = await window.loadPyodide({ indexURL: "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/" });
        state.pyodide = py;
        return py;
      })();
    }
    return state.pyodidePromise;
  }

  async function runPythonInPyodide(code, stdinText) {
    const start = performance.now();
    try {
      const py = await ensurePyodide();
      py.globals.set("__tina_code__", code);
      py.globals.set("__tina_stdin__", String(stdinText || ""));
      await py.runPythonAsync(`
import sys, io, traceback
_out, _err = io.StringIO(), io.StringIO()
_orig_out, _orig_err, _orig_in = sys.stdout, sys.stderr, sys.stdin
sys.stdout, sys.stderr, sys.stdin = _out, _err, io.StringIO(__tina_stdin__)
try:
    exec(compile(__tina_code__, "<student>", "exec"), {})
except Exception:
    traceback.print_exc()
finally:
    sys.stdout, sys.stderr, sys.stdin = _orig_out, _orig_err, _orig_in
__tina_out__ = _out.getvalue()
__tina_err__ = _err.getvalue()
`);
      return {
        stdout: String(py.globals.get("__tina_out__") || ""),
        stderr: String(py.globals.get("__tina_err__") || ""),
        runtime_ms: Math.round(performance.now() - start),
        source: "browser_pyodide",
      };
    } catch (err) {
      return {
        stdout: "",
        stderr: err?.message || "Python sandbox unavailable (offline or blocked CDN).",
        runtime_ms: Math.round(performance.now() - start),
        source: "browser_pyodide_error",
      };
    }
  }

  async function ensureSqlJs() {
    if (!state.sqlJsPromise) {
      state.sqlJsPromise = (async () => {
        setStatus("Loading SQLite WASM sandbox (sql.js)…");
        await loadScriptOnce("https://cdnjs.cloudflare.com/ajax/libs/sql.js/1.10.3/sql-wasm.js");
        return await window.initSqlJs({ locateFile: f => `https://cdnjs.cloudflare.com/ajax/libs/sql.js/1.10.3/${f}` });
      })();
    }
    return state.sqlJsPromise;
  }

  async function runSqlInBrowser(code, seedSql = "") {
    const start = performance.now();
    try {
      const SQL = await ensureSqlJs();
      const db = new SQL.Database();
      try {
        if (seedSql) db.run(seedSql);
        const res = db.exec(code);
        const lines = [];
        res.forEach(set => {
          set.values.forEach(row => lines.push(row.map(v => (v === null ? "NULL" : String(v))).join(" | ")));
        });
        return { stdout: lines.join("\n"), stderr: "", runtime_ms: Math.round(performance.now() - start), source: "browser_sqljs" };
      } finally {
        db.close();
      }
    } catch (err) {
      return { stdout: "", stderr: err?.message || "SQL execution error.", runtime_ms: Math.round(performance.now() - start), source: "browser_sqljs" };
    }
  }

  async function executeSingle(lang, code, stdinText, sqlSeed = "") {
    if (lang === "javascript") return runJsInWorker(code, stdinText);
    if (lang === "python") return runPythonInPyodide(code, stdinText);
    if (lang === "sql") return runSqlInBrowser(code, sqlSeed);
    // C / C++ / Java -> remote isolated sandbox endpoint
    const data = await api("/api/coding/execute", {
      method: "POST",
      body: JSON.stringify({ language: lang, code, stdin: stdinText }),
    });
    if (!data.executed && data.error) {
      return { stdout: "", stderr: data.error, runtime_ms: 0, source: "remote_unavailable" };
    }
    return { stdout: data.stdout || "", stderr: data.stderr || "", runtime_ms: data.runtime_ms || 0, source: "remote_sandbox" };
  }

  // ---- UI Rendering ----
  function setStatus(text) {
    const node = $("#cpExecStatus");
    if (node) node.textContent = text;
  }

  function renderStats(prog) {
    if (!prog) return;
    $("#cpStatSolved").textContent = String(prog.problems_solved || 0);
    $("#cpStatAttempts").textContent = String(prog.total_attempts || 0);
    $("#cpStatAccuracy").textContent = `${prog.accuracy_percentage || 0}%`;
    $("#cpStatLevel").textContent = prog.adaptive_difficulty || "Beginner";
    $("#cpStatDays").textContent = String(prog.active_days_count || 0);
  }

  function renderLanguages() {
    const bar = $("#cpLangBar");
    if (!bar) return;
    const badge = $("#cpRunnerBadge");
    bar.innerHTML = "";
    state.languages.forEach(lang => {
      const btn = el("button", `cp-lang-pill ${lang.id === state.language ? "active" : ""}`, lang.name);
      btn.type = "button";
      btn.dataset.lang = lang.id;
      btn.addEventListener("click", () => {
        state.language = lang.id;
        renderLanguages();
        updateRunnerBadge();
        if (state.mode === "roadmap") renderRoadmapView();
        else if (state.mode === "progress") renderProgressDashboard();
        else loadProblems();
      });
      bar.append(btn);
    });
    bar.append(badge);
    updateRunnerBadge();
  }

  function updateRunnerBadge() {
    const badge = $("#cpRunnerBadge");
    const lang = state.languages.find(l => l.id === state.language);
    if (!badge || !lang) return;
    if (lang.runner_type === "remote_sandbox" && !state.runners?.remote_sandbox?.available) {
      badge.textContent = `${lang.name}: AI Mentor active (remote compiler optional)`;
    } else {
      badge.textContent = `${lang.name}: ${lang.runner_label}`;
    }
    $("#cpEditorLangLabel").textContent = `(${lang.name})`;
  }

  function renderProblemList() {
    const list = $("#cpProblemList");
    if (!list) return;
    list.innerHTML = "";
    $("#cpProblemCount").textContent = String(state.problems.length);
    if (!state.problems.length) {
      list.append(el("p", "muted", "No problems for this language & mode yet. Try Practice or Ask Mentor to generate one!"));
      return;
    }
    state.problems.forEach(p => {
      const btn = el("button", `cp-problem-btn ${state.selected?.id === p.id ? "active" : ""}`);
      btn.type = "button";
      const meta = el("div", "cp-meta-row");
      meta.append(el("span", "", `${p.level} · ${p.topic}`));
      if (p.solved) meta.append(el("span", "cp-solved-tag", "✓ Solved"));
      btn.append(el("b", "", p.title), meta);
      btn.addEventListener("click", () => selectProblem(p.id));
      list.append(btn);
    });
  }

  async function loadProblems() {
    if (state.mode === "progress") return;
    try {
      const data = await api(`/api/coding/problems?language=${encodeURIComponent(state.language)}&mode=${encodeURIComponent(state.mode)}`);
      state.problems = data.problems || [];
      renderProblemList();
      if (state.problems.length) {
        await selectProblem(state.problems[0].id);
      } else {
        const lang = state.languages.find(l => l.id === state.language);
        state.selected = null;
        state.runnerCases = [];
        $("#cpProblemTitle").textContent = `${lang?.name || state.language} Playground`;
        $("#cpProblemMeta").textContent = `${state.mode.toUpperCase()} MODE`;
        $("#cpProblemDesc").textContent = "Experiment freely or click 'New Exercise' in TINA Coding Mentor.";
        $("#cpLessonBox").hidden = true;
        $("#cpMilestonesBox").hidden = true;
        $("#cpFollowupsBox").hidden = true;
        $("#cpCodeInput").value = lang?.default_code || "";
        syncEditorHighlight();
      }
    } catch (err) {
      setStatus(err.message);
    }
  }

  async function selectProblem(problemId) {
    try {
      const data = await api(`/api/coding/problems/${encodeURIComponent(problemId)}`);
      const p = data.problem;
      state.selected = p;
      state.runnerCases = data.runner_cases || [];
      state.language = p.language;
      state.hintLevel = 0;
      $("#cpHintCounter").textContent = `Hint 0 / ${p.hints_count || 0}`;
      $("#cpProblemMeta").textContent = `${p.language.toUpperCase()} · ${p.mode.toUpperCase()} · ${p.topic}`;
      $("#cpProblemTitle").textContent = p.title;
      $("#cpProblemLevel").textContent = p.level;
      $("#cpProblemDesc").textContent = p.description;
      $("#cpCodeInput").value = p.starter_code || "";
      $("#cpStdin").value = p.test_cases?.[0]?.input || "";
      $("#cpStdout").textContent = "Run your code to see output here.";
      $("#cpStderr").textContent = "No errors.";
      $("#cpTestResults").innerHTML = '<p class="muted">Click Submit &amp; Evaluate to verify against test cases.</p>';
      syncEditorHighlight();
      renderProblemList();
      updateRunnerBadge();

      // Learn mode box
      const lessonBox = $("#cpLessonBox");
      if (p.lesson) {
        lessonBox.innerHTML = "";
        lessonBox.append(el("b", "", "Concept"), el("p", "", p.lesson.concept));
        const pre = el("pre", "", p.lesson.example);
        lessonBox.append(pre, el("small", "muted", `Check-in: ${p.lesson.checkpoint}`));
        lessonBox.hidden = false;
      } else {
        lessonBox.hidden = true;
      }

      // Interview followups
      const fuBox = $("#cpFollowupsBox");
      if (p.interview_followups?.length) {
        fuBox.innerHTML = "";
        fuBox.append(el("b", "", "Interview Follow-up Questions"));
        p.interview_followups.forEach(q => fuBox.append(el("p", "muted", `• ${q}`)));
        fuBox.hidden = false;
      } else {
        fuBox.hidden = true;
      }

      // Project milestones
      const mBox = $("#cpMilestonesBox");
      if (p.mode === "project" && p.milestones?.length) {
        const done = new Set(data.milestones?.completed_indices || []);
        mBox.innerHTML = "";
        mBox.append(el("b", "", "Project Milestones"));
        p.milestones.forEach((label, idx) => {
          const row = el("label", "checklist-row");
          const cb = document.createElement("input");
          cb.type = "checkbox";
          cb.checked = done.has(idx);
          cb.addEventListener("change", async () => {
            try {
              const r = await api(`/api/coding/projects/${encodeURIComponent(p.id)}/milestones`, {
                method: "POST",
                body: JSON.stringify({ milestone_index: idx, completed: cb.checked }),
              });
              state.progress = r.progress;
              renderStats(r.progress);
            } catch (err) {
              cb.checked = !cb.checked;
              setStatus(err.message);
            }
          });
          row.append(cb, el("span", "", label));
          mBox.append(row);
        });
        mBox.hidden = false;
      } else {
        mBox.hidden = true;
      }
    } catch (err) {
      setStatus(err.message);
    }
  }

  async function handleRun() {
    const code = $("#cpCodeInput").value;
    const stdin = $("#cpStdin").value;
    setStatus("Running in isolated sandbox…");
    const res = await executeSingle(state.language, code, stdin, state.selected?.sql_seed || "");
    state.lastStdout = res.stdout || "";
    state.lastStderr = res.stderr || "";
    $("#cpStdout").textContent = res.stdout || "(no output)";
    $("#cpStderr").textContent = res.stderr || "No errors.";
    setStatus(res.stderr ? `Finished with error (${res.runtime_ms} ms)` : `Completed (${res.runtime_ms} ms · ${res.source})`);
  }

  async function handleSubmit() {
    if (!state.selected) { setStatus("Pick a problem first."); return; }
    const code = $("#cpCodeInput").value;
    const langObj = state.languages.find(l => l.id === state.language);
    setStatus("Evaluating test cases…");

    const testResults = [];
    let lastStdout = "";
    let lastStderr = "";
    let totalMs = 0;

    if (langObj?.runner_type !== "remote_sandbox" && state.runnerCases.length) {
      for (const tc of state.runnerCases) {
        const out = await executeSingle(state.language, code, tc.input || "", state.selected?.sql_seed || "");
        testResults.push({ id: tc.id, stdout: out.stdout, stderr: out.stderr });
        totalMs += out.runtime_ms || 0;
        if (!lastStdout) lastStdout = out.stdout;
        if (!lastStderr && out.stderr) lastStderr = out.stderr;
      }
    } else if (langObj?.runner_type !== "remote_sandbox") {
      const out = await executeSingle(state.language, code, $("#cpStdin").value, state.selected?.sql_seed || "");
      lastStdout = out.stdout;
      lastStderr = out.stderr;
      totalMs = out.runtime_ms || 0;
    }

    try {
      const data = await api("/api/coding/submissions", {
        method: "POST",
        body: JSON.stringify({
          problem_id: state.selected.id,
          code,
          stdin: $("#cpStdin").value,
          stdout: lastStdout,
          stderr: lastStderr,
          runtime_ms: totalMs,
          execution_source: langObj?.runner_type || "browser",
          test_results: testResults,
        }),
      });

      const ev = data.evaluation;
      state.lastStdout = lastStdout;
      state.lastStderr = lastStderr;
      state.lastPassed = ev.passed_count;
      state.lastTotal = ev.total_count;
      state.progress = data.progress;
      renderStats(data.progress);
      renderTestResults(ev);
      $("#cpStdout").textContent = lastStdout || "(no output)";
      $("#cpStderr").textContent = lastStderr || "No errors.";
      setStatus(ev.total_count ? `Passed ${ev.passed_count}/${ev.total_count} (${ev.status})` : `Submission recorded (${ev.status})`);

      // Refresh solved indicator
      state.problems = state.problems.map(p => (p.id === state.selected.id && ev.status === "solved" ? { ...p, solved: true } : p));
      renderProblemList();
      askMentor("evaluate");
    } catch (err) {
      setStatus(err.message);
    }
  }

  function renderTestResults(ev) {
    const box = $("#cpTestResults");
    if (!box) return;
    box.innerHTML = "";
    if (!ev.details?.length) {
      box.append(el("p", "muted", "No automated test cases attached (use milestones or Mentor Review)."));
      return;
    }
    ev.details.forEach(tc => {
      const row = el("div", `cp-tc-row ${tc.passed ? "pass" : "fail"}`);
      row.append(el("span", "cp-tc-badge", tc.passed ? "PASS" : "FAIL"));
      const info = el("div");
      info.append(el("b", "", tc.hidden ? `${tc.id} (hidden)` : tc.id));
      if (!tc.passed && tc.error) info.append(el("div", "muted", `Error: ${tc.error}`));
      else if (!tc.hidden) info.append(el("div", "muted", `Expected: ${tc.expected} · Got: ${tc.actual || "(empty)"}`));
      row.append(info);
      box.append(row);
    });
  }

  async function askMentor(action, customQuestion = "") {
    if (action === "hint") {
      state.hintLevel = Math.min(state.hintLevel + 1, Math.max(1, state.selected?.hints_count || 3));
      $("#cpHintCounter").textContent = `Hint ${state.hintLevel} / ${state.selected?.hints_count || 0}`;
    }
    const replyBox = $("#cpMentorReply");
    replyBox.textContent = "TINA Coding Mentor is thinking…";
    try {
      const data = await api("/api/coding/mentor", {
        method: "POST",
        body: JSON.stringify({
          action,
          language: state.language,
          problem_id: state.selected?.id || "",
          code: $("#cpCodeInput").value,
          question: customQuestion,
          hint_level: state.hintLevel || 1,
          stdout: state.lastStdout,
          stderr: state.lastStderr,
          passed_count: state.lastPassed,
          total_count: state.lastTotal,
        }),
      });
      replyBox.textContent = data.reply;
    } catch (err) {
      replyBox.textContent = err.message;
    }
  }

  async function renderProgressDashboard() {
    try {
      const [pData, sData] = await Promise.all([api("/api/coding/progress"), api("/api/coding/submissions")]);
      const p = pData.progress;
      state.progress = p;
      renderStats(p);

      const bars = $("#cpLangBars");
      bars.innerHTML = "";
      (p.by_language || []).forEach(lang => {
        const row = el("div", "cp-bar-row");
        const head = el("div", "cp-bar-head");
        head.append(el("span", "", lang.name), el("span", "muted", `${lang.solved}/${lang.total_problems} (${lang.percentage}%)`));
        const track = el("div", "cp-bar-track");
        const fill = el("div", "cp-bar-fill");
        fill.style.width = `${lang.percentage}%`;
        track.append(fill);
        row.append(head, track);
        bars.append(row);
      });

      const weak = $("#cpWeakTopics");
      weak.innerHTML = "";
      weak.append(el("b", "", "Topics needing practice"));
      if (!p.weak_topics?.length) {
        weak.append(el("p", "muted", "No weak topics flagged yet — keep solving!"));
      } else {
        p.weak_topics.forEach(w => weak.append(el("p", "muted", `• ${w.topic}: ${w.solved} solved in ${w.attempts} attempt(s)`)));
      }

      const ach = $("#cpAchievements");
      ach.innerHTML = "";
      ach.append(el("b", "", "Achievements"), document.createElement("br"));
      if (!p.achievements?.length) ach.append(el("p", "muted", "Solve your first problem to earn badges!"));
      else p.achievements.forEach(a => { const c = el("span", "cp-badge-chip", `★ ${a.title}`); c.title = a.description; ach.append(c); });

      const rec = $("#cpRecommended");
      rec.innerHTML = "";
      if (p.recommended_next) {
        rec.append(el("b", "", "Recommended next: "));
        const link = el("button", "button button-secondary", `${p.recommended_next.title} (${p.recommended_next.language})`);
        link.type = "button";
        link.addEventListener("click", () => {
          state.mode = p.recommended_next.mode;
          state.language = p.recommended_next.language;
          switchModeTab(state.mode);
          selectProblem(p.recommended_next.id);
        });
        rec.append(link);
      }

      const subs = $("#cpSubmissionsList");
      subs.innerHTML = "";
      const list = sData.submissions || [];
      if (!list.length) subs.append(el("p", "muted", "No submissions yet."));
      else list.slice(0, 15).forEach(s => {
        subs.append(el("div", "cp-tc-row " + (s.status === "solved" ? "pass" : "fail"),
          `${s.language.toUpperCase()} · ${s.problem_id} · ${s.status.toUpperCase()} (${s.passed_count}/${s.total_count}) · ${s.runtime_ms} ms`
        ));
      });
    } catch (err) {
      setStatus(err.message);
    }
  }

  let activeAssessmentTopic = null;

  async function openAssessment(topicId) {
    const panel = $("#cpAssessmentPanel");
    const form = $("#cpAssessForm");
    const resultBox = $("#cpAssessResult");
    resultBox.innerHTML = "";
    try {
      const data = await api(`/api/coding/assessments/${encodeURIComponent(state.language)}/${encodeURIComponent(topicId)}`);
      activeAssessmentTopic = topicId;
      $("#cpAssessTitle").textContent = `${data.topic_title} — Assessment`;
      form.innerHTML = "";
      (data.questions || []).forEach((q, idx) => {
        const card = el("div", "cp-assess-q");
        card.append(el("b", "", `${idx + 1}. ${q.prompt}`));
        (q.options || []).forEach((opt, oi) => {
          const label = el("label", "cp-assess-opt");
          const radio = document.createElement("input");
          radio.type = "radio";
          radio.name = q.id;
          radio.value = String(oi);
          label.append(radio, el("span", "", opt));
          card.append(label);
        });
        form.append(card);
      });
      panel.hidden = false;
      panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (err) {
      setStatus(err.message);
    }
  }

  async function submitAssessmentForm() {
    if (!activeAssessmentTopic) return;
    const answers = {};
    $$("#cpAssessForm input[type=radio]:checked").forEach(r => { answers[r.name] = Number(r.value); });
    const resultBox = $("#cpAssessResult");
    resultBox.innerHTML = "";
    try {
      const data = await api(`/api/coding/assessments/${encodeURIComponent(state.language)}/${encodeURIComponent(activeAssessmentTopic)}/submit`, {
        method: "POST",
        body: JSON.stringify({ answers }),
      });
      const a = data.assessment;
      resultBox.append(el("div", `cp-tc-row ${a.passed ? "pass" : "fail"}`, `Score: ${a.score_pct}% (${a.correct_count}/${a.total_count}) — ${a.passed ? "Passed!" : "Keep practicing!"}`));
      (a.feedback || []).forEach(fb => {
        resultBox.append(el("p", "muted", `${fb.correct ? "✓" : "✗"} ${fb.explanation}`));
      });
      renderRoadmapData(data.roadmap);
    } catch (err) {
      resultBox.append(el("p", "muted", err.message));
    }
  }

  function renderRoadmapData(rm) {
    if (!rm) return;
    $("#cpRoadmapHeading").textContent = `${rm.language.toUpperCase()} adaptive learning path`;
    $("#cpRoadmapPct").textContent = `${rm.overall_progress_pct}%`;
    const r = rm.readiness;
    $("#cpReadinessTitle").textContent = `${r.current_tier} → ${r.next_tier} (${r.readiness_percentage}%)`;
    $("#cpReadinessBar").style.width = `${r.readiness_percentage}%`;
    $("#cpReadinessSummary").textContent = r.summary;

    const grid = $("#cpRoadmapGrid");
    grid.innerHTML = "";
    (rm.topics || []).forEach(t => {
      const card = el("div", "cp-roadmap-card");
      card.dataset.status = t.effective_status;
      card.dataset.locked = t.unlocked ? "false" : "true";
      const top = el("div", "cp-meta-row");
      top.append(el("span", "eyebrow", `LEVEL ${t.level} · ${t.level_title}`), el("span", "cp-status-chip", t.effective_status.replace("_", " ")));
      card.append(top, el("b", "", t.title), el("small", "muted", (t.concepts || []).join(" · ")));
      const barTrack = el("div", "cp-bar-track");
      const barFill = el("div", "cp-bar-fill");
      barFill.style.width = `${t.mastery_score}%`;
      barTrack.append(barFill);
      card.append(barTrack, el("small", "muted", `Mastery ${t.mastery_score}% · Confidence ${t.confidence}% · Attempts ${t.attempts}`));
      if (t.last_error_signature) card.append(el("small", "muted", `Frequent issue: ${t.last_error_signature} (${t.error_repeat_count}×)`));
      if (t.due_revision) card.append(el("small", "", "⏰ Due for spaced-repetition review"));
      const btns = el("div", "cp-actions");
      if (t.linked_problems?.length) {
        const p = t.linked_problems[0];
        const openBtn = el("button", "button button-secondary", "Practice topic");
        openBtn.type = "button";
        openBtn.addEventListener("click", () => {
          switchModeTab(p.mode);
          selectProblem(p.id);
        });
        btns.append(openBtn);
      }
      if (t.has_assessment) {
        const aBtn = el("button", "button button-primary", "Short quiz");
        aBtn.type = "button";
        aBtn.addEventListener("click", () => openAssessment(t.id));
        btns.append(aBtn);
      }
      card.append(btns);
      grid.append(card);
    });
  }

  async function renderRoadmapView() {
    try {
      const [rmData, recData] = await Promise.all([
        api(`/api/coding/roadmap?language=${encodeURIComponent(state.language)}`),
        api(`/api/coding/recommendations?language=${encodeURIComponent(state.language)}`),
      ]);
      renderRoadmapData(rmData.roadmap);
      const list = $("#cpRecsList");
      list.innerHTML = "";
      (recData.recommendations || []).slice(0, 4).forEach(rec => {
        list.append(el("div", "cp-tc-row pass", `${rec.title} — ${rec.rationale}`));
      });
    } catch (err) {
      setStatus(err.message);
    }
  }

  async function refreshRecommendations() {
    const btn = $("#cpGenRecsBtn");
    btn.disabled = true;
    $("#cpCoachSummary").textContent = "Analyzing your recorded attempts…";
    try {
      const data = await api("/api/coding/recommendations", {
        method: "POST",
        body: JSON.stringify({ language: state.language }),
      });
      $("#cpCoachSummary").textContent = data.coach_summary;
      const list = $("#cpRecsList");
      list.innerHTML = "";
      (data.recommendations || []).forEach(rec => {
        const row = el("div", "cp-tc-row pass");
        row.append(el("span", "cp-tc-badge", rec.recommended_difficulty), el("div", "", `${rec.title} — ${rec.rationale}`));
        list.append(row);
      });
    } catch (err) {
      $("#cpCoachSummary").textContent = err.message;
    } finally {
      btn.disabled = false;
    }
  }

  async function generateStudyPlan() {
    const mins = Number($("#cpPlanMinutes")?.value || 45);
    const box = $("#cpStudyPlanList");
    box.innerHTML = "";
    try {
      const data = await api("/api/coding/study-plan", {
        method: "POST",
        body: JSON.stringify({ language: state.language, minutes_per_day: mins }),
      });
      (data.plan.schedule || []).forEach(item => {
        box.append(el("div", "cp-tc-row", `${item.day} (${item.minutes} min) — ${item.focus}: ${item.activity}`));
      });
    } catch (err) {
      box.append(el("p", "muted", err.message));
    }
  }

  function switchModeTab(mode) {
    state.mode = mode;
    $$("#cpModeTabs .cp-tab").forEach(b => b.classList.toggle("active", b.dataset.mode === mode));
    const isProgress = mode === "progress";
    const isRoadmap = mode === "roadmap";
    const isArena = mode === "arena";
    $("#cpWorkspace").hidden = isProgress || isRoadmap || isArena;
    $("#cpProgressView").hidden = !isProgress;
    $("#cpRoadmapView").hidden = !isRoadmap;
    if ($("#cpArenaView")) $("#cpArenaView").hidden = !isArena;
    if (isProgress) renderProgressDashboard();
    else if (isRoadmap) renderRoadmapView();
    else if (isArena) window.tinaCodingArena?.loadArena(state.language);
    else loadProblems();
  }

  window.tinaCodingWorkspace = {
    openProblem: (mode, problemId) => {
      switchModeTab(mode);
      selectProblem(problemId);
    },
    getLanguage: () => state.language,
  };

  async function init() {
    if (!$("#cpWorkspace")) return;
    const editor = $("#cpCodeInput");
    editor.addEventListener("input", syncEditorHighlight);
    editor.addEventListener("scroll", syncEditorHighlight);
    editor.addEventListener("keydown", e => {
      if (e.key === "Tab") {
        e.preventDefault();
        const start = editor.selectionStart;
        editor.value = editor.value.slice(0, start) + "    " + editor.value.slice(editor.selectionEnd);
        editor.selectionStart = editor.selectionEnd = start + 4;
        syncEditorHighlight();
      }
    });

    $$("#cpModeTabs .cp-tab").forEach(btn => btn.addEventListener("click", () => switchModeTab(btn.dataset.mode)));
    $("#cpRunBtn").addEventListener("click", handleRun);
    $("#cpSubmitBtn").addEventListener("click", handleSubmit);
    $("#cpResetBtn").addEventListener("click", () => {
      const lang = state.languages.find(l => l.id === state.language);
      $("#cpCodeInput").value = state.selected?.starter_code || lang?.default_code || "";
      syncEditorHighlight();
    });
    $("#cpDailyBtn").addEventListener("click", () => {
      if (!state.dailyChallenge) return;
      state.language = state.dailyChallenge.language;
      renderLanguages();
      switchModeTab(state.dailyChallenge.mode);
      selectProblem(state.dailyChallenge.id);
    });
    $$("[data-mentor]").forEach(btn => btn.addEventListener("click", () => askMentor(btn.dataset.mentor)));
    $("#cpMentorForm").addEventListener("submit", e => {
      e.preventDefault();
      const q = $("#cpMentorInput").value.trim();
      if (!q) return;
      $("#cpMentorInput").value = "";
      askMentor("chat", q);
    });
    $("#cpGenRecsBtn")?.addEventListener("click", refreshRecommendations);
    $("#cpStudyPlanBtn")?.addEventListener("click", generateStudyPlan);
    $("#cpAssessClose")?.addEventListener("click", () => { $("#cpAssessmentPanel").hidden = true; });
    $("#cpAssessSubmit")?.addEventListener("click", submitAssessmentForm);
    $("#cpReviewBtn")?.addEventListener("click", async () => {
      const box = $("#cpMentorReply");
      box.textContent = "Running AI Code Reviewer…";
      try {
        const data = await api("/api/coding/review", {
          method: "POST",
          body: JSON.stringify({
            language: state.language,
            code: $("#cpCodeInput").value,
            stderr: state.lastStderr,
            passed_count: state.lastPassed,
            total_count: state.lastTotal,
          }),
        });
        const r = data.review;
        box.textContent = `${r.summary}\n\n• Readability: ${r.readability_score}/100\n• ${r.estimated_time_complexity}\n• ${r.estimated_space_complexity}\n• Best practices: ${(r.best_practices || []).join(" | ")}`;
      } catch (err) {
        box.textContent = err.message;
      }
    });

    try {
      const [meta, progData] = await Promise.all([api("/api/coding/meta"), api("/api/coding/progress")]);
      state.languages = meta.languages || [];
      state.runners = meta.runners;
      state.dailyChallenge = meta.daily_challenge;
      state.progress = progData.progress;
      renderStats(state.progress);
      renderLanguages();
      await loadProblems();
    } catch (err) {
      setStatus(err.message);
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
