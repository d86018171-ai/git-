/* DIVYAM – Interactive Three-Screen SPA Logic */
(() => {
  "use strict";

  const OPTION_LETTERS = ["A", "B", "C", "D"];

  const state = {
    inputMode: "pdf",         // 'pdf' | 'youtube'
    selectedFile: null,
    numQuestions: 8,
    difficulty: "medium",
    engine: "auto",
    activeQuiz: null,         // fetched from GET /quiz/{id} (no answers!)
    answers: {},              // { questionId: 0..3 | null }
    currentIndex: 0,
    showAll: false,
    timerSec: 0,
    timerHandle: null,
    lastNotice: null,
    lastResult: null,
    reviewFilter: "all",
    loadingInterval: null,
    maxPdfSizeMb: 15,
  };

  // DOM helpers
  const $ = (id) => document.getElementById(id);

  function showScreen(name) {
    const screens = ["screenCreate", "screenQuiz", "screenResult", "screenHistory", "screenAbout"];
    screens.forEach((id) => $(id).classList.add("hidden"));
    $("loadingCard").classList.add("hidden");

    if (name === "loading") {
      $("loadingCard").classList.remove("hidden");
    } else {
      const map = {
        create: "screenCreate",
        quiz: "screenQuiz",
        result: "screenResult",
        history: "screenHistory",
        about: "screenAbout",
      };
      if (map[name]) $(map[name]).classList.remove("hidden");
    }

    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === name);
    });
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function showAlert(message, type = "error") {
    const banner = $("alertBanner");
    banner.className = "alert" + (type === "error" ? "" : ` ${type}`);
    $("alertIcon").textContent = type === "success" ? "✓" : type === "info" ? "i" : "!";
    $("alertMessage").textContent = message;
    banner.classList.remove("hidden");
  }

  function hideAlert() {
    $("alertBanner").classList.add("hidden");
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str == null ? "" : String(str);
    return div.innerHTML;
  }

  function formatDuration(sec) {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }

  function formatBytes(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function formatDate(iso) {
    if (!iso) return "";
    try {
      return new Date(iso).toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
    } catch {
      return iso;
    }
  }

  async function apiFetch(url, options = {}) {
    const resp = await fetch(url, options);
    let data = null;
    try {
      data = await resp.json();
    } catch {
      data = null;
    }
    if (!resp.ok) {
      const msg = (data && (data.detail || data.message)) || `Request failed (${resp.status}).`;
      throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    }
    return data;
  }

  // Health & Status
  async function loadHealth() {
    const pill = $("engineStatus");
    const txt = $("engineStatusText");
    try {
      const info = await apiFetch("/health");
      state.maxPdfSizeMb = info.max_pdf_size_mb || 15;
      $("maxPdfLabel").textContent = String(state.maxPdfSizeMb);
      if (info.llm_configured) {
        pill.className = "engine-pill llm";
        txt.textContent = `LLM: ${info.llm_provider}`;
      } else {
        pill.className = "engine-pill online";
        txt.textContent = "Local NLP Ready";
      }
    } catch {
      pill.className = "engine-pill";
      txt.textContent = "Offline";
    }
  }

  async function refreshHistoryBadge() {
    try {
      const data = await apiFetch("/quizzes");
      $("historyCount").textContent = String((data.quizzes || []).length);
    } catch {
      /* ignore */
    }
  }

  // Loading Animation
  function startLoadingStages() {
    showScreen("loading");
    const messages = [
      "Extracting readable text from your source…",
      "Cleaning noise and chunking into 800-word passages…",
      "Generating MCQs with four options and explanations…",
      "Validating format, removing duplicates, and shuffling options…",
    ];
    let stage = 1;
    const render = () => {
      $("loadingStage").textContent = messages[stage - 1] || messages[0];
      document.querySelectorAll(".stage-item").forEach((el) => {
        const s = Number(el.dataset.stage);
        el.classList.toggle("done", s < stage);
        el.classList.toggle("active", s === stage);
      });
    };
    render();
    clearInterval(state.loadingInterval);
    state.loadingInterval = setInterval(() => {
      if (stage < 4) {
        stage += 1;
        render();
      }
    }, 650);
  }

  function stopLoadingStages() {
    clearInterval(state.loadingInterval);
    state.loadingInterval = null;
  }

  // Input Mode & File Upload
  function setInputMode(mode) {
    state.inputMode = mode;
    $("modePdfBtn").classList.toggle("active", mode === "pdf");
    $("modePdfBtn").setAttribute("aria-selected", String(mode === "pdf"));
    $("modeYtBtn").classList.toggle("active", mode === "youtube");
    $("modeYtBtn").setAttribute("aria-selected", String(mode === "youtube"));
    $("pdfPanel").classList.toggle("hidden", mode !== "pdf");
    $("ytPanel").classList.toggle("hidden", mode !== "youtube");
    hideAlert();
  }

  function setSelectedFile(file) {
    if (!file) {
      state.selectedFile = null;
      $("dropzoneEmpty").classList.remove("hidden");
      $("dropzoneSelected").classList.add("hidden");
      $("pdfInput").value = "";
      return;
    }
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      showAlert("Invalid file type. Please choose a PDF file ending in .pdf.");
      return;
    }
    if (file.size > state.maxPdfSizeMb * 1024 * 1024) {
      showAlert(`File exceeds ${state.maxPdfSizeMb} MB limit. Please upload a smaller PDF.`);
      return;
    }
    hideAlert();
    state.selectedFile = file;
    $("selectedFileName").textContent = file.name;
    $("selectedFileSize").textContent = formatBytes(file.size);
    $("dropzoneEmpty").classList.add("hidden");
    $("dropzoneSelected").classList.remove("hidden");
  }

  function setQuestionCount(val) {
    const num = Math.min(20, Math.max(3, Number(val) || 8));
    state.numQuestions = num;
    $("numQuestionsRange").value = String(num);
    $("numQuestionsVal").textContent = String(num);
    document.querySelectorAll("#countPills .pill").forEach((p) => {
      p.classList.toggle("active", Number(p.dataset.count) === num);
    });
  }

  // Generate Quiz Actions
  async function handleGenerate() {
    hideAlert();
    if (state.inputMode === "pdf") {
      if (!state.selectedFile) {
        showAlert("Please select a PDF file first, or click '1-Click Sample Quiz' to try the demo.");
        return;
      }
      startLoadingStages();
      try {
        const fd = new FormData();
        fd.append("file", state.selectedFile);
        fd.append("num_questions", String(state.numQuestions));
        fd.append("difficulty", state.difficulty);
        fd.append("engine", state.engine);
        const created = await apiFetch("/quiz/pdf", { method: "POST", body: fd });
        stopLoadingStages();
        await openQuizById(created.quiz_id, created.notice);
        refreshHistoryBadge();
      } catch (err) {
        stopLoadingStages();
        showScreen("create");
        showAlert(err.message);
      }
    } else {
      const url = $("ytUrlInput").value.trim();
      if (!url) {
        showAlert("Please paste a valid YouTube video URL.");
        return;
      }
      startLoadingStages();
      try {
        const created = await apiFetch("/quiz/youtube", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            url,
            num_questions: state.numQuestions,
            difficulty: state.difficulty,
            engine: state.engine,
          }),
        });
        stopLoadingStages();
        await openQuizById(created.quiz_id, created.notice);
        refreshHistoryBadge();
      } catch (err) {
        stopLoadingStages();
        showScreen("create");
        showAlert(err.message);
      }
    }
  }

  async function handleSampleDemo() {
    hideAlert();
    startLoadingStages();
    try {
      const created = await apiFetch("/quiz/sample", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          num_questions: state.numQuestions,
          difficulty: state.difficulty,
          engine: state.engine,
        }),
      });
      stopLoadingStages();
      await openQuizById(created.quiz_id, created.notice);
      refreshHistoryBadge();
    } catch (err) {
      stopLoadingStages();
      showScreen("create");
      showAlert(err.message);
    }
  }

  // Quiz Screen
  function startTimer() {
    stopTimer();
    state.timerSec = 0;
    $("quizTimer").textContent = "00:00";
    state.timerHandle = setInterval(() => {
      state.timerSec += 1;
      $("quizTimer").textContent = formatDuration(state.timerSec);
    }, 1000);
  }

  function stopTimer() {
    if (state.timerHandle) {
      clearInterval(state.timerHandle);
      state.timerHandle = null;
    }
  }

  async function openQuizById(quizId, notice = null) {
    hideAlert();
    try {
      const quiz = await apiFetch(`/quiz/${quizId}`);
      state.activeQuiz = quiz;
      state.answers = {};
      state.currentIndex = 0;
      state.showAll = false;
      state.lastNotice = notice;
      $("toggleViewBtn").textContent = "Show All";

      $("quizSourceTag").textContent = quiz.source_type === "youtube" ? "YouTube" : "PDF";
      $("quizDiffTag").textContent = quiz.difficulty;
      $("quizEngineTag").textContent = quiz.engine_used;
      $("quizTitle").textContent = quiz.title;

      const noticeEl = $("quizNotice");
      if (notice) {
        noticeEl.textContent = notice;
        noticeEl.classList.remove("hidden");
      } else {
        noticeEl.classList.add("hidden");
      }

      startTimer();
      showScreen("quiz");
      renderQuiz();
    } catch (err) {
      showAlert(err.message);
      showScreen("create");
    }
  }

  function renderQuiz() {
    const quiz = state.activeQuiz;
    if (!quiz) return;
    const total = quiz.questions.length;
    const answeredCount = Object.values(state.answers).filter((v) => v !== null && v !== undefined).length;
    const pct = total > 0 ? Math.round((answeredCount / total) * 100) : 0;

    $("progressLabel").textContent = state.showAll
      ? `Viewing all ${total} questions`
      : `Question ${state.currentIndex + 1} of ${total}`;
    $("answeredLabel").textContent = `${answeredCount} / ${total} answered`;
    $("progressFill").style.width = `${pct}%`;

    // Dots
    const dotsEl = $("questionDots");
    dotsEl.innerHTML = "";
    quiz.questions.forEach((q, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "q-dot";
      if (state.answers[String(q.id)] !== undefined && state.answers[String(q.id)] !== null) {
        btn.classList.add("answered");
      }
      if (!state.showAll && idx === state.currentIndex) {
        btn.classList.add("current");
      }
      btn.textContent = String(idx + 1);
      btn.addEventListener("click", () => {
        state.currentIndex = idx;
        if (state.showAll) {
          const target = document.getElementById(`qcard-${idx}`);
          if (target) target.scrollIntoView({ behavior: "smooth", block: "center" });
        } else {
          renderQuiz();
        }
      });
      dotsEl.appendChild(btn);
    });

    // Questions container
    const container = $("questionsContainer");
    container.innerHTML = "";
    const indices = state.showAll ? quiz.questions.map((_, i) => i) : [state.currentIndex];

    indices.forEach((idx) => {
      const q = quiz.questions[idx];
      const selected = state.answers[String(q.id)];

      const card = document.createElement("div");
      card.className = "card question-card";
      card.id = `qcard-${idx}`;

      const optionsHtml = q.options
        .map((opt, optIdx) => {
          const isSel = selected === optIdx;
          return `
            <button type="button" class="option-btn ${isSel ? "selected" : ""}" data-qid="${q.id}" data-opt="${optIdx}">
              <span class="opt-key">${OPTION_LETTERS[optIdx]}</span>
              <span>${escapeHtml(opt)}</span>
            </button>
          `;
        })
        .join("");

      card.innerHTML = `
        <div class="q-number">Question ${idx + 1} of ${total}</div>
        <h3 class="q-stem">${escapeHtml(q.question)}</h3>
        <div class="options-list">${optionsHtml}</div>
      `;

      card.querySelectorAll(".option-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          const qid = btn.dataset.qid;
          const optIdx = Number(btn.dataset.opt);
          // Clicking the same option again clears selection
          if (state.answers[qid] === optIdx) {
            delete state.answers[qid];
          } else {
            state.answers[qid] = optIdx;
          }
          renderQuiz();
        });
      });

      container.appendChild(card);
    });

    // Navigation buttons
    $("prevQBtn").disabled = state.showAll || state.currentIndex === 0;
    $("nextQBtn").disabled = state.showAll || state.currentIndex >= total - 1;
  }

  async function handleSubmitQuiz() {
    const quiz = state.activeQuiz;
    if (!quiz) return;
    const total = quiz.questions.length;
    const answeredCount = quiz.questions.filter(
      (q) => state.answers[String(q.id)] !== undefined && state.answers[String(q.id)] !== null
    ).length;
    const unanswered = total - answeredCount;

    if (unanswered > 0) {
      const ok = window.confirm(
        `You have ${unanswered} unanswered question(s). Blank answers will be counted as incorrect. Submit anyway?`
      );
      if (!ok) return;
    }

    const elapsedSec = state.timerSec;
    $("submitQuizBtn").disabled = true;
    try {
      const payload = { answers: {} };
      quiz.questions.forEach((q) => {
        const key = String(q.id);
        payload.answers[key] = state.answers[key] !== undefined ? state.answers[key] : null;
      });

      const result = await apiFetch(`/quiz/${quiz.id}/submit`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      stopTimer();
      result.elapsed_sec = elapsedSec;
      state.lastResult = result;
      state.reviewFilter = "all";
      renderResult(result);
      showScreen("result");
      refreshHistoryBadge();
    } catch (err) {
      showAlert(err.message);
    } finally {
      $("submitQuizBtn").disabled = false;
    }
  }

  // Result Screen
  function renderResult(res) {
    const score = Number(res.score) || 0;
    $("resultScorePct").textContent = `${Math.round(score)}%`;
    $("resultScoreFraction").textContent = `${res.correct_count} / ${res.total_questions}`;

    const circumference = 2 * Math.PI * 52; // 326.73
    const arc = $("scoreRingArc");
    arc.style.strokeDasharray = String(circumference);
    arc.style.stroke = score >= 75 ? "var(--green)" : score >= 45 ? "var(--primary)" : "var(--red)";
    setTimeout(() => {
      arc.style.strokeDashoffset = String(circumference * (1 - score / 100));
    }, 60);

    let headline = "Keep Practicing!";
    if (score === 100) headline = "Perfect Score! Outstanding!";
    else if (score >= 80) headline = "Excellent Performance!";
    else if (score >= 60) headline = "Good Job! Solid Understanding";
    else if (score >= 40) headline = "Fair Attempt – Review Weak Areas";

    $("resultHeadline").textContent = headline;
    $("resultQuizTitle").textContent = res.title;
    $("resSourceTag").textContent = res.source_type === "youtube" ? "YouTube" : "PDF";
    $("resDiffTag").textContent = res.difficulty;
    $("resEngineTag").textContent = res.engine_used;

    $("kpiCorrect").textContent = String(res.correct_count);
    $("kpiIncorrect").textContent = String(res.incorrect_count);
    $("kpiSkipped").textContent = String(res.skipped_count);
    $("kpiTime").textContent = formatDuration(res.elapsed_sec || 0);

    const m = res.metrics || {};
    $("metricWords").textContent = String(m.word_count ?? 0);
    $("metricChunks").textContent = String(m.chunk_count ?? 0);
    $("metricRaw").textContent = String(m.generated_raw ?? 0);
    $("metricValid").textContent = String(m.valid_count ?? 0);
    $("metricAcceptance").textContent = `${Math.round(m.acceptance_rate ?? 0)}%`;
    $("metricGenTime").textContent = `${Number(m.generation_time_sec ?? 0).toFixed(2)}s`;

    document.querySelectorAll("#reviewFilterPills .pill").forEach((p) => {
      p.classList.toggle("active", p.dataset.filter === state.reviewFilter);
    });
    renderReviewList();
  }

  function renderReviewList() {
    const res = state.lastResult;
    if (!res) return;
    const container = $("reviewContainer");
    container.innerHTML = "";

    const items = (res.review || []).map((item, idx) => ({ ...item, num: idx + 1 })).filter((item) => {
      if (state.reviewFilter === "correct") return item.is_correct;
      if (state.reviewFilter === "incorrect") return !item.is_correct && !item.skipped;
      if (state.reviewFilter === "skipped") return item.skipped;
      return true;
    });

    if (!items.length) {
      container.innerHTML = `<div class="card empty-state">No questions match the selected filter.</div>`;
      return;
    }

    items.forEach((item) => {
      const status = item.is_correct ? "correct" : item.skipped ? "skipped" : "incorrect";
      const statusLabel = item.is_correct ? "Correct" : item.skipped ? "Skipped (Not Correct)" : "Incorrect";

      const optsHtml = item.options
        .map((opt, idx) => {
          const isCorrectOpt = idx === item.correct_answer;
          const isSelectedOpt = idx === item.selected_answer;
          let cls = "review-opt";
          let badge = "";
          if (isCorrectOpt) {
            cls += " is-correct";
            badge = isSelectedOpt ? "✓ Your answer (Correct)" : "✓ Correct answer";
          } else if (isSelectedOpt) {
            cls += " is-wrong";
            badge = "✕ Your answer";
          }
          return `
            <div class="${cls}">
              <span><strong>(${OPTION_LETTERS[idx]})</strong> ${escapeHtml(opt)}</span>
              ${badge ? `<span class="review-opt-badge">${badge}</span>` : ""}
            </div>
          `;
        })
        .join("");

      const card = document.createElement("div");
      card.className = `card review-card ${status}`;
      card.innerHTML = `
        <span class="review-status ${status}">${statusLabel}</span>
        <div class="q-number">Question ${item.num}</div>
        <h4 class="q-stem">${escapeHtml(item.question)}</h4>
        <div>${optsHtml}</div>
        <div class="explanation-box">
          <strong>Explanation:</strong> ${escapeHtml(item.explanation)}
        </div>
      `;
      container.appendChild(card);
    });
  }

  // History Tab
  async function loadHistory() {
    const container = $("historyContainer");
    container.innerHTML = `<div class="card empty-state">Loading saved quizzes…</div>`;
    try {
      const data = await apiFetch("/quizzes");
      const quizzes = data.quizzes || [];
      $("historyCount").textContent = String(quizzes.length);

      if (!quizzes.length) {
        container.innerHTML = `
          <div class="card empty-state">
            <p style="margin-top:0;"><strong>No saved quizzes yet.</strong></p>
            <p>Upload a PDF, paste a YouTube link, or run the 1-click Computer Networks sample to get started.</p>
            <button type="button" class="btn btn-primary btn-sm" id="emptyCreateBtn">Create First Quiz</button>
          </div>
        `;
        $("emptyCreateBtn").addEventListener("click", () => showScreen("create"));
        return;
      }

      const list = document.createElement("div");
      list.className = "history-list";

      quizzes.forEach((q) => {
        const card = document.createElement("div");
        card.className = "card history-item";
        const bestText = q.best_score !== null && q.best_score !== undefined ? `${Math.round(q.best_score)}%` : "—";
        const srcTag = q.source_type === "youtube" ? "YouTube" : "PDF";

        card.innerHTML = `
          <div class="history-main">
            <div class="tag-row">
              <span class="tag tag-source">${srcTag}</span>
              <span class="tag tag-diff">${escapeHtml(q.difficulty)}</span>
              <span class="tag tag-engine">${escapeHtml(q.engine_used)}</span>
            </div>
            <h3 class="history-title">${escapeHtml(q.title)}</h3>
            <div class="history-meta">
              ${q.question_count} questions · ${q.word_count} words · ${q.chunk_count} chunk(s) · Created ${formatDate(q.created_at)}
            </div>
          </div>
          <div class="history-stats">
            <div class="history-score">
              <div class="history-score-val">${bestText}</div>
              <div class="history-score-lbl">Best (${q.attempt_count})</div>
            </div>
            <div class="history-actions">
              <button type="button" class="btn btn-primary btn-sm" data-action="retake" data-id="${q.id}">Attempt</button>
              <button type="button" class="btn btn-ghost btn-sm" data-action="attempts" data-id="${q.id}" data-title="${escapeHtml(q.title)}">Log</button>
              <button type="button" class="btn btn-danger btn-sm" data-action="delete" data-id="${q.id}">Delete</button>
            </div>
          </div>
        `;

        card.querySelector('[data-action="retake"]').addEventListener("click", () => openQuizById(q.id));
        card.querySelector('[data-action="attempts"]').addEventListener("click", () => openAttemptsModal(q.id, q.title));
        card.querySelector('[data-action="delete"]').addEventListener("click", () => handleDeleteQuiz(q.id, q.title));
        list.appendChild(card);
      });

      container.innerHTML = "";
      container.appendChild(list);
    } catch (err) {
      container.innerHTML = `<div class="card empty-state">Could not load history: ${escapeHtml(err.message)}</div>`;
    }
  }

  async function openAttemptsModal(quizId, title) {
    $("attemptsModalTitle").textContent = `Attempts · ${title}`;
    $("attemptsModalBody").innerHTML = "Loading…";
    $("attemptsModal").classList.remove("hidden");
    try {
      const data = await apiFetch(`/quiz/${quizId}/attempts`);
      const attempts = data.attempts || [];
      if (!attempts.length) {
        $("attemptsModalBody").innerHTML = `<p style="color:var(--text-muted);margin:0;">No attempts recorded for this quiz yet.</p>`;
        return;
      }
      const rows = attempts
        .map(
          (a, i) => `
          <tr>
            <td>#${attempts.length - i}</td>
            <td><strong>${Math.round(a.score)}%</strong> (${a.correct_count}/${a.total_questions})</td>
            <td>${formatDate(a.taken_at)}</td>
          </tr>`
        )
        .join("");
      $("attemptsModalBody").innerHTML = `
        <table class="simple-table">
          <thead><tr><th>Try</th><th>Score</th><th>Date</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      `;
    } catch (err) {
      $("attemptsModalBody").innerHTML = `<p style="color:var(--red);">${escapeHtml(err.message)}</p>`;
    }
  }

  async function handleDeleteQuiz(quizId, title) {
    if (!window.confirm(`Delete "${title}" and all its attempt history?`)) return;
    try {
      await apiFetch(`/quiz/${quizId}`, { method: "DELETE" });
      showAlert(`Deleted "${title}".`, "success");
      loadHistory();
    } catch (err) {
      showAlert(err.message);
    }
  }

  // Wire up Events
  function bindEvents() {
    $("brandHome").addEventListener("click", () => {
      stopTimer();
      showScreen("create");
    });

    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tab = btn.dataset.tab;
        if (tab !== "quiz") stopTimer();
        hideAlert();
        showScreen(tab);
        if (tab === "history") loadHistory();
      });
    });

    $("alertClose").addEventListener("click", hideAlert);
    $("modePdfBtn").addEventListener("click", () => setInputMode("pdf"));
    $("modeYtBtn").addEventListener("click", () => setInputMode("youtube"));

    // Dropzone
    const dropzone = $("dropzone");
    const pdfInput = $("pdfInput");
    dropzone.addEventListener("click", (e) => {
      if (e.target.closest("#clearFileBtn")) return;
      pdfInput.click();
    });
    dropzone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        pdfInput.click();
      }
    });
    pdfInput.addEventListener("change", () => {
      if (pdfInput.files && pdfInput.files[0]) {
        setSelectedFile(pdfInput.files[0]);
      }
    });
    $("clearFileBtn").addEventListener("click", (e) => {
      e.stopPropagation();
      setSelectedFile(null);
    });
    ["dragenter", "dragover"].forEach((evt) => {
      dropzone.addEventListener(evt, (e) => {
        e.preventDefault();
        dropzone.classList.add("dragover");
      });
    });
    ["dragleave", "drop"].forEach((evt) => {
      dropzone.addEventListener(evt, (e) => {
        e.preventDefault();
        dropzone.classList.remove("dragover");
      });
    });
    dropzone.addEventListener("drop", (e) => {
      const files = e.dataTransfer && e.dataTransfer.files;
      if (files && files[0]) setSelectedFile(files[0]);
    });

    // YouTube input clear toggle
    $("ytUrlInput").addEventListener("input", () => {
      $("clearUrlBtn").classList.toggle("hidden", !$("ytUrlInput").value.trim());
    });
    $("clearUrlBtn").addEventListener("click", () => {
      $("ytUrlInput").value = "";
      $("clearUrlBtn").classList.add("hidden");
      $("ytUrlInput").focus();
    });

    // Settings
    $("numQuestionsRange").addEventListener("input", (e) => setQuestionCount(e.target.value));
    document.querySelectorAll("#countPills .pill").forEach((pill) => {
      pill.addEventListener("click", () => setQuestionCount(pill.dataset.count));
    });
    document.querySelectorAll("#difficultyGroup .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.difficulty = btn.dataset.difficulty;
        document.querySelectorAll("#difficultyGroup .seg-btn").forEach((b) => {
          b.classList.toggle("active", b === btn);
        });
      });
    });
    $("engineSelect").addEventListener("change", (e) => {
      state.engine = e.target.value;
    });

    // Generate & sample
    $("generateBtn").addEventListener("click", handleGenerate);
    $("runSampleBtn").addEventListener("click", handleSampleDemo);

    // Quiz controls
    $("toggleViewBtn").addEventListener("click", () => {
      state.showAll = !state.showAll;
      $("toggleViewBtn").textContent = state.showAll ? "Single View" : "Show All";
      renderQuiz();
    });
    $("exitQuizBtn").addEventListener("click", () => {
      if (window.confirm("Exit this quiz? Your progress will not be submitted.")) {
        stopTimer();
        showScreen("create");
      }
    });
    $("prevQBtn").addEventListener("click", () => {
      if (state.currentIndex > 0) {
        state.currentIndex -= 1;
        renderQuiz();
      }
    });
    $("nextQBtn").addEventListener("click", () => {
      if (state.activeQuiz && state.currentIndex < state.activeQuiz.questions.length - 1) {
        state.currentIndex += 1;
        renderQuiz();
      }
    });
    $("submitQuizBtn").addEventListener("click", handleSubmitQuiz);

    // Keyboard shortcuts while on quiz screen
    document.addEventListener("keydown", (e) => {
      if ($("screenQuiz").classList.contains("hidden") || !state.activeQuiz || state.showAll) return;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;
      const q = state.activeQuiz.questions[state.currentIndex];
      if (!q) return;

      if (["1", "2", "3", "4"].includes(e.key)) {
        state.answers[String(q.id)] = Number(e.key) - 1;
        renderQuiz();
      } else if (e.key === "ArrowRight" && state.currentIndex < state.activeQuiz.questions.length - 1) {
        state.currentIndex += 1;
        renderQuiz();
      } else if (e.key === "ArrowLeft" && state.currentIndex > 0) {
        state.currentIndex -= 1;
        renderQuiz();
      }
    });

    // Result actions
    $("retakeQuizBtn").addEventListener("click", () => {
      if (state.lastResult) openQuizById(state.lastResult.quiz_id);
    });
    $("newQuizBtn").addEventListener("click", () => showScreen("create"));
    $("printResultBtn").addEventListener("click", () => window.print());
    $("goHistoryBtn").addEventListener("click", () => {
      showScreen("history");
      loadHistory();
    });
    document.querySelectorAll("#reviewFilterPills .pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        state.reviewFilter = pill.dataset.filter;
        document.querySelectorAll("#reviewFilterPills .pill").forEach((p) => {
          p.classList.toggle("active", p === pill);
        });
        renderReviewList();
      });
    });

    // History & Modal
    $("refreshHistoryBtn").addEventListener("click", loadHistory);
    $("closeModalBtn").addEventListener("click", () => $("attemptsModal").classList.add("hidden"));
    $("attemptsModal").addEventListener("click", (e) => {
      if (e.target === $("attemptsModal")) $("attemptsModal").classList.add("hidden");
    });
  }

  // PWA Install Prompt & Service Worker Registration
  let deferredInstallPrompt = null;

  function setupPwa() {
    if ("serviceWorker" in navigator) {
      window.addEventListener("load", () => {
        navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {
          /* ignore registration errors on unsupported origins */
        });
      });
    }

    const installBtn = $("installAppBtn");
    window.addEventListener("beforeinstallprompt", (event) => {
      event.preventDefault();
      deferredInstallPrompt = event;
      if (installBtn) installBtn.classList.remove("hidden");
    });

    if (installBtn) {
      installBtn.addEventListener("click", async () => {
        if (!deferredInstallPrompt) return;
        deferredInstallPrompt.prompt();
        try {
          await deferredInstallPrompt.userChoice;
        } finally {
          deferredInstallPrompt = null;
          installBtn.classList.add("hidden");
        }
      });
    }

    window.addEventListener("appinstalled", () => {
      deferredInstallPrompt = null;
      if (installBtn) installBtn.classList.add("hidden");
      showAlert("DIVYAM has been installed on your device!", "success");
    });
  }

  // Init
  bindEvents();
  setupPwa();
  loadHealth();
  refreshHistoryBadge();
})();
