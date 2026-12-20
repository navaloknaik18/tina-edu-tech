(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  let csrf = "";

  async function ensureCsrf() {
    if (csrf) return csrf;
    const res = await fetch("/api/auth/me", { credentials: "same-origin" });
    if (res.ok) csrf = (await res.json()).csrf_token || "";
    return csrf;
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

  // ==================== 7 INTERACTIVE DSA VISUALIZERS ====================
  function renderVisualizer(kind) {
    const ctrl = $("#arenaVizControls");
    const canvas = $("#arenaVizCanvas");
    const note = $("#arenaVizNote");
    if (!ctrl || !canvas || !note) return;
    ctrl.innerHTML = "";
    canvas.innerHTML = "";

    if (kind === "sorting") {
      let arr = [38, 12, 47, 25, 9, 31];
      let i = 0; let j = 0;
      const draw = (hi = -1, hi2 = -1, sorted = false) => {
        canvas.innerHTML = "";
        arr.forEach((v, idx) => {
          const b = el("div", `viz-bar ${sorted ? "done" : (idx === hi || idx === hi2 ? "active" : "")}`, String(v));
          b.style.height = `${Math.max(28, v * 2.4)}px`;
          canvas.append(b);
        });
      };
      const stepBtn = el("button", "button button-primary", "Step Bubble Sort");
      const resetBtn = el("button", "button button-secondary", "Reset");
      stepBtn.onclick = () => {
        if (i >= arr.length - 1) { draw(-1, -1, true); note.textContent = "Sorted! Time: O(N^2), Space: O(1)."; return; }
        let swapped = false;
        if (arr[j] > arr[j + 1]) { [arr[j], arr[j + 1]] = [arr[j + 1], arr[j]]; swapped = true; }
        draw(j, j + 1, false);
        note.textContent = swapped ? `Swapped positions ${j} and ${j + 1}.` : `Compared positions ${j} and ${j + 1} (in order).`;
        j += 1;
        if (j >= arr.length - 1 - i) { j = 0; i += 1; }
      };
      resetBtn.onclick = () => { arr = [38, 12, 47, 25, 9, 31]; i = 0; j = 0; draw(); note.textContent = "Click Step to watch Bubble Sort compare & swap neighbors."; };
      ctrl.append(stepBtn, resetBtn);
      draw();
      note.textContent = "Click Step to watch Bubble Sort compare & swap neighbors.";
    } else if (kind === "binary_search") {
      const arr = [2, 5, 9, 14, 21, 29, 36, 42];
      const target = 29;
      let lo = 0; let hi = arr.length - 1;
      const draw = (mid = -1, found = false) => {
        canvas.innerHTML = "";
        arr.forEach((v, idx) => {
          const cls = idx === mid ? (found ? "viz-node active" : "viz-node") : "viz-node";
          const n = el("div", cls, `${v}`);
          if (idx < lo || idx > hi) n.style.opacity = "0.35";
          canvas.append(n);
        });
      };
      const stepBtn = el("button", "button button-primary", `Step (find ${target})`);
      const resetBtn = el("button", "button button-secondary", "Reset");
      stepBtn.onclick = () => {
        if (lo > hi) { note.textContent = "Target not found."; return; }
        const mid = lo + Math.floor((hi - lo) / 2);
        if (arr[mid] === target) { draw(mid, true); note.textContent = `Found ${target} at index ${mid} in O(log N)!`; lo = hi + 1; return; }
        draw(mid, false);
        note.textContent = `lo=${lo}, hi=${hi}, mid=${mid} (${arr[mid]}). ` + (arr[mid] < target ? "Move lo right." : "Move hi left.");
        if (arr[mid] < target) lo = mid + 1; else hi = mid - 1;
      };
      resetBtn.onclick = () => { lo = 0; hi = arr.length - 1; draw(); note.textContent = `Sorted array ready. Searching for ${target}.`; };
      ctrl.append(stepBtn, resetBtn);
      draw();
      note.textContent = `Sorted array ready. Searching for ${target}.`;
    } else if (kind === "stack_queue") {
      const items = [10, 20];
      let nextVal = 30;
      const draw = () => {
        canvas.innerHTML = "";
        if (!items.length) canvas.append(el("span", "muted", "(empty)"));
        items.forEach((v, idx) => {
          canvas.append(el("div", `viz-node ${idx === 0 || idx === items.length - 1 ? "active" : ""}`, String(v)));
        });
      };
      const pushBtn = el("button", "button button-primary", "Push / Enqueue");
      const popBtn = el("button", "button button-secondary", "Pop (LIFO)");
      const deqBtn = el("button", "button button-secondary", "Dequeue (FIFO)");
      pushBtn.onclick = () => { items.push(nextVal); note.textContent = `Added ${nextVal} to back.`; nextVal += 10; draw(); };
      popBtn.onclick = () => { const v = items.pop(); note.textContent = v !== undefined ? `Stack pop (LIFO) removed ${v}.` : "Empty!"; draw(); };
      deqBtn.onclick = () => { const v = items.shift(); note.textContent = v !== undefined ? `Queue dequeue (FIFO) removed ${v}.` : "Empty!"; draw(); };
      ctrl.append(pushBtn, popBtn, deqBtn);
      draw();
      note.textContent = "Compare LIFO (Pop from end) vs FIFO (Dequeue from front).";
    } else if (kind === "linked_list") {
      const nodes = [10, 20, 30];
      let val = 40;
      const draw = () => {
        canvas.innerHTML = "";
        nodes.forEach(v => {
          canvas.append(el("div", "viz-node", String(v)), el("span", "viz-arrow", "→"));
        });
        canvas.append(el("div", "viz-node", "NULL"));
      };
      const headBtn = el("button", "button button-primary", "Insert Head O(1)");
      const tailBtn = el("button", "button button-secondary", "Append Tail");
      const rmBtn = el("button", "button button-secondary", "Remove Head O(1)");
      headBtn.onclick = () => { nodes.unshift(val); note.textContent = `Inserted ${val} at HEAD in O(1).`; val += 10; draw(); };
      tailBtn.onclick = () => { nodes.push(val); note.textContent = `Appended ${val} at tail.`; val += 10; draw(); };
      rmBtn.onclick = () => { const v = nodes.shift(); note.textContent = v !== undefined ? `Removed HEAD ${v}.` : "List is empty."; draw(); };
      ctrl.append(headBtn, tailBtn, rmBtn);
      draw();
      note.textContent = "Each node holds a value and pointer to the next node.";
    } else if (kind === "tree_traversal") {
      const orders = {
        Inorder: [4, 2, 5, 1, 3],
        Preorder: [1, 2, 4, 5, 3],
        Postorder: [4, 5, 2, 3, 1],
        BFS: [1, 2, 3, 4, 5],
      };
      const show = name => {
        canvas.innerHTML = "";
        orders[name].forEach((v, idx) => {
          canvas.append(el("div", `viz-node ${idx === 0 ? "active" : ""}`, String(v)));
          if (idx < orders[name].length - 1) canvas.append(el("span", "viz-arrow", "→"));
        });
        note.textContent = `${name} traversal on tree [1 -> (2 -> 4,5), 3]: ${orders[name].join(", ")}`;
      };
      Object.keys(orders).forEach(name => {
        const b = el("button", "button button-secondary", name);
        b.onclick = () => show(name);
        ctrl.append(b);
      });
      show("Inorder");
    } else if (kind === "graph_traversal") {
      const orders = {
        BFS: ["A", "B", "C", "D", "E"],
        DFS: ["A", "B", "D", "C", "E"],
      };
      const show = name => {
        canvas.innerHTML = "";
        orders[name].forEach((v, idx) => {
          canvas.append(el("div", "viz-node active", v));
          if (idx < orders[name].length - 1) canvas.append(el("span", "viz-arrow", "→"));
        });
        note.textContent = `${name} from A on A-B-D, A-C-E, B-E: ${orders[name].join(" → ")}`;
      };
      ["BFS", "DFS"].forEach(n => {
        const b = el("button", "button button-primary", `Run ${n}`);
        b.onclick = () => show(n);
        ctrl.append(b);
      });
      show("BFS");
    } else if (kind === "recursion") {
      const frames = ["fact(4) -> 4 * ?", "fact(3) -> 3 * ?", "fact(2) -> 2 * ?", "fact(1) = 1 (base case)"];
      let step = 1;
      const draw = () => {
        canvas.innerHTML = "";
        frames.slice(0, step).forEach((f, idx) => {
          canvas.append(el("div", `viz-node ${idx === step - 1 ? "active" : ""}`, f));
        });
      };
      const pushBtn = el("button", "button button-primary", "Push Call Frame");
      const popBtn = el("button", "button button-secondary", "Unwind Stack");
      pushBtn.onclick = () => { step = Math.min(frames.length, step + 1); draw(); note.textContent = `Call stack depth: ${step}.`; };
      popBtn.onclick = () => { step = Math.max(1, step - 1); draw(); note.textContent = `Unwound to depth ${step}.`; };
      ctrl.append(pushBtn, popBtn);
      draw();
      note.textContent = "Each recursive call adds a frame until the base case returns 1.";
    }
  }

  async function loadDsaTopics(diff = "all") {
    const grid = $("#arenaDsaGrid");
    if (!grid) return;
    try {
      const data = await api(`/api/coding/dsa/topics?difficulty=${encodeURIComponent(diff)}`);
      grid.innerHTML = "";
      (data.topics || []).forEach(t => {
        const card = el("div", "cp-roadmap-card");
        const top = el("div", "cp-meta-row");
        top.append(el("span", "eyebrow", t.difficulty), el("span", "cp-status-chip", t.prereqs?.length ? `Prereq: ${t.prereqs[0]}` : "Start"));
        card.append(top, el("b", "", t.title), el("small", "muted", t.explanation));
        if (t.code_example) card.append(el("pre", "arena-code-mini", t.code_example));
        const btns = el("div", "cp-actions");
        if (t.visualizer) {
          const vBtn = el("button", "button button-secondary", "Visualize");
          vBtn.onclick = () => {
            $("#arenaVizSelect").value = t.visualizer;
            renderVisualizer(t.visualizer);
            $("#arenaVizCanvas").scrollIntoView({ behavior: "smooth", block: "nearest" });
          };
          btns.append(vBtn);
        }
        if (t.problem_ids?.length) {
          const pBtn = el("button", "button button-primary", "Practice");
          pBtn.onclick = () => window.tinaCodingWorkspace?.openProblem("practice", t.problem_ids[0]);
          btns.append(pBtn);
        }
        card.append(btns);
        grid.append(card);
      });
    } catch (_) {
      grid.append(el("p", "muted", "Could not load DSA topics."));
    }
  }

  async function loadContests() {
    const tplBox = $("#arenaContestTemplates");
    const histBox = $("#arenaContestHistory");
    if (!tplBox || !histBox) return;
    try {
      const [tData, cData] = await Promise.all([api("/api/coding/contests/templates"), api("/api/coding/contests")]);
      tplBox.innerHTML = "";
      (tData.templates || []).forEach(tpl => {
        const card = el("div", "cp-roadmap-card");
        card.append(
          el("span", "eyebrow", `${tpl.language.toUpperCase()} · ${tpl.difficulty} · ${tpl.duration_minutes} MIN`),
          el("b", "", tpl.title),
          el("small", "muted", `${tpl.problem_ids.length} problem(s) · ${tpl.points_per_problem} pts each`),
        );
        const startBtn = el("button", "button button-primary", "Start Contest");
        startBtn.onclick = async () => {
          try {
            const started = await api("/api/coding/contests/start", {
              method: "POST",
              body: JSON.stringify({ template_id: tpl.id }),
            });
            showActiveContest(started.contest);
            loadContests();
          } catch (err) {
            histBox.textContent = err.message;
          }
        };
        card.append(startBtn);
        tplBox.append(card);
      });

      histBox.innerHTML = "";
      const list = cData.contests || [];
      if (!list.length) histBox.append(el("p", "muted", "No practice contests started yet."));
      else list.slice(0, 10).forEach(c => {
        const row = el("div", `cp-tc-row ${c.status === "completed" ? "pass" : ""}`);
        row.append(el("span", "cp-tc-badge", `${c.score}/${c.max_score}`), el("div", "", `${c.title} (${c.status})`));
        histBox.append(row);
      });
    } catch (_) {
      /* ignore */
    }
  }

  function showActiveContest(c) {
    const box = $("#arenaActiveContest");
    if (!box || !c) return;
    box.hidden = false;
    box.innerHTML = "";
    box.append(
      el("b", "", `Active Contest: ${c.title} (${c.score}/${c.max_score} pts)`),
      el("small", "muted", `Ends at: ${c.ends_at}`),
    );
    const row = el("div", "cp-actions");
    (c.problems || []).forEach(p => {
      const b = el("button", "button button-secondary", `Open: ${p.title}`);
      b.onclick = () => window.tinaCodingWorkspace?.openProblem(p.mode, p.id);
      row.append(b);
    });
    const fin = el("button", "button button-primary", "Finish Contest");
    fin.onclick = async () => {
      await api(`/api/coding/contests/${c.id}/finish`, { method: "POST", body: "{}" });
      box.hidden = true;
      loadContests();
    };
    row.append(fin);
    box.append(row);
  }

  async function loadInterviewReadiness(lang = "python") {
    try {
      const data = await api(`/api/coding/interview/readiness?language=${encodeURIComponent(lang)}`);
      $("#arenaIntTitle").textContent = `${data.interview_problems_solved} solved · ${data.roadmap_readiness.readiness_percentage}% ready`;
      $("#arenaIntNote").textContent = data.note;
      const list = $("#arenaIntList");
      list.innerHTML = "";
      (data.topics || []).slice(0, 6).forEach(t => {
        list.append(el("div", `cp-tc-row ${t.ready ? "pass" : ""}`, `${t.title} (${t.difficulty}) — ${t.interview_solved} interview solved`));
      });
    } catch (_) {
      /* ignore */
    }
  }

  async function loadArena(lang = "python") {
    renderVisualizer($("#arenaVizSelect")?.value || "sorting");
    await Promise.all([
      loadDsaTopics($("#arenaDsaFilter")?.value || "all"),
      loadContests(),
      loadInterviewReadiness(lang),
    ]);
  }

  window.tinaCodingArena = { loadArena };

  document.addEventListener("DOMContentLoaded", () => {
    $("#arenaVizSelect")?.addEventListener("change", e => renderVisualizer(e.target.value));
    $("#arenaDsaFilter")?.addEventListener("change", e => loadDsaTopics(e.target.value));
  });
})();
