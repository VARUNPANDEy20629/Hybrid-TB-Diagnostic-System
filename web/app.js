(() => {
  "use strict";

  const TOKEN_KEY = "tb_auth_token";
  const THEME_KEY = "tb_color_scheme";

  const SYMPTOM_FIELDS = [
    { key: "cough_severity", label: "Cough Severity", hint: "Frequency & intensity of cough" },
    { key: "fever", label: "Fever Severity", hint: "Elevated temperature / chills" },
    { key: "night_sweats", label: "Night Sweats", hint: "Drenching nocturnal diaphoresis" },
    { key: "weight_loss", label: "Unintentional Weight Loss", hint: "Recent unexplained weight decline" },
    { key: "blood_in_sputum", label: "Blood in Sputum", hint: "Hemoptysis / blood-streaked sputum" },
    { key: "fatigue", label: "Fatigue Severity", hint: "Persistent lethargy / malaise" },
  ];

  const SEVERITY_TEXT = { 0: "0 · None", 1: "1 · Mild", 2: "2 · Moderate", 3: "3 · Severe" };

  const PAGE_META = {
    overview: ["Overview Dashboard", "Real-time hybrid screening metrics and X-ray tracking"],
    screening: ["TB Screening Lab", "Symptom severity inputs and live fuzzy membership visualizer"],
    "patient-guide": ["Patient AI Assistant", "AI-powered answers about TB, your screening/X-ray reports, and this system"],
    results: ["Prediction & Explainability", "Score gauge, feature attribution waterfall, and exportable report"],
    xray: ["Chest X-Ray Upload & Tracking", "Upload chest X-rays for image processing and track doctor review"],
    "doctor-queue": ["Doctor X-Ray Review Queue", "Inspect patient X-ray uploads, opacity heatmaps, and submit clinical verdicts"],
    history: ["Screening History", "Search, inspect, export, or manage past screening records"],
    insights: ["Model & Dataset Studio", "Dataset validation, Random Forest metrics, and schema reference"],
    settings: ["Profile, Theme & Audit", "Customize Light/Dark mode, edit profile, and review logs"],
    about: ["Architecture & Safety", "Hybrid fuzzy + Random Forest + X-ray imaging pipeline and safety protocol"],
  };

  const state = {
    token: localStorage.getItem(TOKEN_KEY) || null,
    user: null,
    system: null,
    history: [],
    xrays: [],
    presets: [],
    currentResult: null,
    latestXray: null,
    activeDoctorCase: null,
    localPreviewUrl: null,
    pulmoView: "map",
    loginPortal: "user",
    registerPortal: "user",
    activePage: "overview",
    aiChatHistory: [],
    aiStatus: null,
    aiSending: false,
  };

  // ---------- Utilities ----------
  function esc(val) {
    return String(val ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function formatTime(epochSec) {
    if (!epochSec) return "—";
    return new Date(epochSec * 1000).toLocaleString();
  }

  function showToast(message, type = "info") {
    const region = document.getElementById("toast-region");
    const el = document.createElement("div");
    el.className = `toast is-${type}`;
    const icon = type === "success" ? "✓" : type === "error" ? "✕" : "ℹ";
    el.innerHTML = `<span aria-hidden="true">${icon}</span><span>${esc(message)}</span>`;
    region.appendChild(el);
    setTimeout(() => {
      el.remove();
    }, 3800);
  }

  async function api(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (state.token) {
      headers.set("Authorization", `Bearer ${state.token}`);
    }
    if (options.json !== undefined) {
      headers.set("Content-Type", "application/json");
      options.body = JSON.stringify(options.json);
    }
    const resp = await fetch(path, { ...options, headers });
    const text = await resp.text();
    let data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = { detail: text };
    }
    if (!resp.ok) {
      if (resp.status === 401 && state.token && !path.startsWith("/api/auth/login")) {
        clearSessionUI();
      }
      throw new Error(data.detail || `Request failed (${resp.status})`);
    }
    return data;
  }

  // ---------- Theme Management (System / Light / Dark) ----------
  const systemDarkQuery = window.matchMedia("(prefers-color-scheme: dark)");

  function getStoredTheme() {
    try {
      const val = localStorage.getItem(THEME_KEY);
      return val === "light" || val === "dark" ? val : null;
    } catch {
      return null;
    }
  }

  function getResolvedTheme() {
    return getStoredTheme() || (systemDarkQuery.matches ? "dark" : "light");
  }

  function applyTheme(choice, persistServer = false) {
    const meta = document.querySelector('meta[name="color-scheme"]');
    if (choice === "light" || choice === "dark") {
      try { localStorage.setItem(THEME_KEY, choice); } catch {}
      meta.content = choice;
    } else {
      try { localStorage.removeItem(THEME_KEY); } catch {}
      meta.content = "light dark";
    }
    syncThemeUI();
    if (persistServer && state.token && state.user) {
      api("/api/auth/profile", { method: "PATCH", json: { theme: choice || "system" } })
        .then((res) => { state.user = res.user; })
        .catch(() => {});
    }
  }

  function toggleThemeQuick() {
    const currentlyRendered = getResolvedTheme();
    const target = currentlyRendered === "dark" ? "light" : "dark";
    const systemPref = systemDarkQuery.matches ? "dark" : "light";
    // Following modern-web-guidance: revert to system if target matches OS
    const nextChoice = target === systemPref ? "system" : target;
    applyTheme(nextChoice, true);
    showToast(`Theme set to ${nextChoice === "system" ? `System (${systemPref})` : target}`, "info");
  }

  function syncThemeUI() {
    const stored = getStoredTheme();
    const resolved = getResolvedTheme();
    const activeChoice = stored || "system";

    const labelEl = document.getElementById("header-theme-label");
    if (labelEl) {
      labelEl.textContent = resolved === "dark" ? "Dark" : "Light";
    }
    const sysStatus = document.getElementById("system-theme-status");
    if (sysStatus) {
      sysStatus.textContent = `Currently ${systemDarkQuery.matches ? "Dark" : "Light"}`;
    }
    document.querySelectorAll(".theme-choice-card").forEach((btn) => {
      btn.classList.toggle("is-selected", btn.dataset.themeChoice === activeChoice);
    });
  }

  systemDarkQuery.addEventListener("change", syncThemeUI);
  window.addEventListener("storage", (e) => {
    if (e.key === THEME_KEY) {
      const val = getStoredTheme();
      document.querySelector('meta[name="color-scheme"]').content = val || "light dark";
      syncThemeUI();
    }
  });

  // ---------- Fuzzy Math (Mirrors src/fuzzy/fuzzy_engine.py) ----------
  function fuzzyLow(x) { return Math.max(0, Math.min(1, (2 - x) / 2)); }
  function fuzzyMedium(x) { return Math.max(0, Math.min(x / 1.5, (3 - x) / 1.5)); }
  function fuzzyHigh(x) { return Math.max(0, Math.min(1, (x - 1) / 2)); }

  // ---------- Auth Views & Session ----------
  function setLoginPortal(portal) {
    state.loginPortal = portal === "doctor" ? "doctor" : "user";
    document.querySelectorAll("[data-login-portal]").forEach((btn) => {
      const active = btn.dataset.loginPortal === state.loginPortal;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
    const emailInput = document.getElementById("login-email");
    const submitBtn = document.getElementById("login-submit-btn");
    if (emailInput) {
      emailInput.placeholder = state.loginPortal === "doctor" ? "doctor@tb-lab.org" : "user@tb-lab.org";
    }
    if (submitBtn) {
      submitBtn.textContent = state.loginPortal === "doctor" ? "Sign In as Doctor" : "Sign In as User";
    }
    document.getElementById("login-error").hidden = true;
  }

  function setRegisterPortal(portal) {
    state.registerPortal = portal === "doctor" ? "doctor" : "user";
    document.querySelectorAll("[data-register-portal]").forEach((btn) => {
      const active = btn.dataset.registerPortal === state.registerPortal;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
    const isDoc = state.registerPortal === "doctor";
    document.getElementById("reg-role").value = isDoc ? "Pulmonologist / Doctor" : "Patient / User";
    document.getElementById("reg-dept").value = isDoc ? "Pulmonary Diagnostics" : "Self-Screening Portal";
    document.getElementById("reg-name").placeholder = isDoc ? "Dr. Maya Lin" : "Aarav Sharma";
    document.getElementById("reg-email").placeholder = isDoc ? "doctor@tb-lab.org" : "user@tb-lab.org";
  }

  function switchAuthTab(mode) {
    const isLogin = mode === "login";
    document.getElementById("tab-login").classList.toggle("is-active", isLogin);
    document.getElementById("tab-login").setAttribute("aria-selected", String(isLogin));
    document.getElementById("tab-register").classList.toggle("is-active", !isLogin);
    document.getElementById("tab-register").setAttribute("aria-selected", String(!isLogin));
    document.getElementById("login-form-wrap").hidden = !isLogin;
    document.getElementById("register-form-wrap").hidden = isLogin;
    document.getElementById("login-error").hidden = true;
    document.getElementById("register-error").hidden = true;
  }

  async function loadDemoAccounts() {
    try {
      const data = await api("/api/auth/demo-accounts");
      const wrap = document.getElementById("demo-account-buttons");
      wrap.innerHTML = "";
      (data.accounts || []).forEach((acc) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "demo-btn";
        btn.innerHTML = `<strong>${esc(acc.name)}</strong><small>${esc(acc.role)}</small>`;
        btn.addEventListener("click", () => {
          setLoginPortal(acc.account_type || "user");
          document.getElementById("login-email").value = acc.email;
          document.getElementById("login-password").value = acc.password;
          showToast(`Filled ${acc.account_type === "doctor" ? "Doctor" : "User"} credentials (${acc.name})`, "info");
        });
        wrap.appendChild(btn);
      });
    } catch {
      // ignore if offline
    }
  }

  function enterApp(user, token) {
    state.user = user;
    state.token = token;
    localStorage.setItem(TOKEN_KEY, token);
    if (user.theme === "light" || user.theme === "dark") {
      applyTheme(user.theme, false);
    }
    document.getElementById("auth-view").hidden = true;
    document.getElementById("app-shell").hidden = false;
    renderUserChrome();
    navigateTo("overview");
    refreshAllWorkspaceData();
  }

  function clearSessionUI() {
    state.token = null;
    state.user = null;
    state.currentResult = null;
    state.latestXray = null;
    state.activeDoctorCase = null;
    state.xrays = [];
    localStorage.removeItem(TOKEN_KEY);
    document.getElementById("app-shell").hidden = true;
    document.getElementById("auth-view").hidden = false;
    switchAuthTab("login");
  }

  async function handleLogout() {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch {
      // still clear client state
    }
    clearSessionUI();
    showToast("Signed out cleanly.", "success");
  }

  function renderUserChrome() {
    if (!state.user) return;
    const isDoctor = state.user.account_type === "doctor";
    const initials = (state.user.full_name || "U")
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((s) => s[0].toUpperCase())
      .join("");
    document.getElementById("sidebar-avatar").textContent = initials || "U";
    document.getElementById("sidebar-user-name").textContent = state.user.full_name;
    document.getElementById("sidebar-user-role").textContent = state.user.role;

    const portalPill = document.getElementById("portal-role-pill");
    if (portalPill) {
      portalPill.textContent = isDoctor ? "Doctor Portal" : "User Portal";
      portalPill.classList.toggle("pill-muted", !isDoctor);
    }

    document.querySelectorAll(".doctor-only").forEach((el) => {
      el.hidden = !isDoctor;
    });

    document.getElementById("prof-email").value = state.user.email;
    document.getElementById("prof-name").value = state.user.full_name || "";
    document.getElementById("prof-role").value = state.user.role || "";
    document.getElementById("prof-dept").value = state.user.department || "";
  }

  // ---------- Navigation ----------
  function navigateTo(page) {
    if (!PAGE_META[page]) page = "overview";
    if ((page === "doctor-queue" || page === "insights") && state.user?.account_type !== "doctor") {
      page = "overview";
    }
    state.activePage = page;

    document.querySelectorAll(".page-section").forEach((sec) => {
      sec.hidden = sec.id !== `page-${page}`;
    });
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.page === page);
    });

    const [title, sub] = PAGE_META[page];
    if (page === "overview" && state.user?.full_name) {
      const hr = new Date().getHours();
      const greet = hr < 12 ? "Good morning" : hr < 17 ? "Good afternoon" : "Good evening";
      document.getElementById("page-title").textContent = `${greet}, ${state.user.full_name} 👋`;
      document.getElementById("page-subtitle").textContent = "Here's what's happening with your pulmonary workspace today.";
    } else {
      document.getElementById("page-title").textContent = title;
      document.getElementById("page-subtitle").textContent = sub;
    }

    closeMobileDrawer();

    if (page === "settings") {
      loadAuditLog();
      syncThemeUI();
    } else if (page === "insights") {
      renderModelInsights();
    } else if (page === "history") {
      renderHistoryTable();
    } else if (page === "results") {
      renderResultsPage();
    } else if (page === "xray") {
      renderLatestXrayResult();
      renderXrayTrackerTable();
    } else if (page === "doctor-queue") {
      renderDoctorQueue();
    }
  }

  function openMobileDrawer() {
    document.getElementById("sidebar").classList.add("is-open");
    document.getElementById("mobile-backdrop").hidden = false;
  }
  function closeMobileDrawer() {
    document.getElementById("sidebar").classList.remove("is-open");
    document.getElementById("mobile-backdrop").hidden = true;
  }

  function appendInlineFormatting(parent, text) {
    const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g;
    let lastIndex = 0;
    let match;
    while ((match = pattern.exec(text)) !== null) {
      if (match.index > lastIndex) {
        parent.appendChild(document.createTextNode(text.slice(lastIndex, match.index)));
      }
      const token = match[0];
      if (token.startsWith("**") && token.endsWith("**")) {
        const strong = document.createElement("strong");
        strong.textContent = token.slice(2, -2);
        parent.appendChild(strong);
      } else if (token.startsWith("`") && token.endsWith("`")) {
        const code = document.createElement("code");
        code.textContent = token.slice(1, -1);
        parent.appendChild(code);
      } else if (token.startsWith("*") && token.endsWith("*")) {
        const em = document.createElement("em");
        em.textContent = token.slice(1, -1);
        parent.appendChild(em);
      }
      lastIndex = pattern.lastIndex;
    }
    if (lastIndex < text.length) {
      parent.appendChild(document.createTextNode(text.slice(lastIndex)));
    }
  }

  function renderFormattedMessageBody(container, text) {
    const blocks = String(text || "").trim().split(/\n{2,}/);
    for (const block of blocks) {
      const lines = block.split("\n").map((l) => l.trim()).filter(Boolean);
      if (!lines.length) continue;
      const isList = lines.every((l) => /^([•\-*]|\d+\.)\s+/.test(l));
      if (isList) {
        const ul = document.createElement("ul");
        for (const line of lines) {
          const li = document.createElement("li");
          appendInlineFormatting(li, line.replace(/^([•\-*]|\d+\.)\s+/, ""));
          ul.appendChild(li);
        }
        container.appendChild(ul);
      } else {
        const p = document.createElement("p");
        lines.forEach((line, idx) => {
          if (idx > 0) p.appendChild(document.createElement("br"));
          appendInlineFormatting(p, line);
        });
        container.appendChild(p);
      }
    }
  }

  function addPatientGuideMessage(label, message, className, options = {}) {
    const { badgeText = "", subnote = "", includeBookingAction = false, finalReportText = "" } = options;
    const log = document.getElementById("guide-chat-log");
    const bubble = document.createElement("div");
    bubble.className = className;

    const meta = document.createElement("div");
    meta.className = "guide-message-meta";
    const heading = document.createElement("span");
    heading.className = "guide-message-label";
    heading.textContent = label;
    meta.appendChild(heading);

    if (badgeText) {
      const badge = document.createElement("span");
      badge.className = "guide-message-badge";
      badge.textContent = badgeText;
      meta.appendChild(badge);
    }
    bubble.appendChild(meta);

    const body = document.createElement("div");
    body.className = "guide-message-body";
    renderFormattedMessageBody(body, message);
    bubble.appendChild(body);

    if (subnote) {
      const noteEl = document.createElement("div");
      noteEl.className = "guide-message-subnote";
      noteEl.textContent = subnote;
      bubble.appendChild(noteEl);
    }

    if (finalReportText) {
      const actionsRow = document.createElement("div");
      actionsRow.className = "toolbar-row";
      actionsRow.style.marginTop = "0.7rem";

      const dlBtn = document.createElement("button");
      dlBtn.type = "button";
      dlBtn.className = "btn btn-outline btn-sm";
      dlBtn.textContent = "↓ Download Final Report (.md)";
      dlBtn.addEventListener("click", () => {
        downloadFile("final_tb_report.md", finalReportText, "text/markdown");
      });

      const printBtn = document.createElement("button");
      printBtn.type = "button";
      printBtn.className = "btn btn-outline btn-sm";
      printBtn.textContent = "⎙ Print Report";
      printBtn.addEventListener("click", () => window.print());

      actionsRow.append(dlBtn, printBtn);
      bubble.appendChild(actionsRow);
    }
    log.appendChild(bubble);
    log.scrollTop = log.scrollHeight;
    return bubble;
  }

  function renderPatientAISuggestions(suggestions) {
    const wrap = document.getElementById("guide-suggestions");
    if (!wrap) return;
    const items = Array.isArray(suggestions) && suggestions.length
      ? suggestions
      : [
          "How does this Hybrid TB AI system analyze symptoms and X-rays?",
          "What tests do doctors use to confirm or rule out TB?",
          "How can I prepare for my doctor appointment?",
          "How does TB spread?",
        ];
    wrap.innerHTML = "";
    for (const q of items) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chip-btn guide-prompt";
      btn.textContent = q;
      btn.addEventListener("click", () => askPatientGuide(q));
      wrap.appendChild(btn);
    }
  }

  function renderPatientAIControls() {
    const badge = document.getElementById("ai-mode-badge");
    const privacyNote = document.getElementById("ai-privacy-note");
    const scrSelect = document.getElementById("ai-screening-select");
    const xraySelect = document.getElementById("ai-xray-select");

    if (badge && state.aiStatus) {
      const isGemini = state.aiStatus.gemini_configured;
      badge.textContent = isGemini ? `Gemini AI · ${state.aiStatus.model}` : "Local Project AI";
      badge.className = isGemini ? "pill-tag" : "pill-tag pill-muted";
    }
    if (privacyNote && state.aiStatus) {
      privacyNote.textContent = state.aiStatus.gemini_configured
        ? `Connected to Google Gemini (${state.aiStatus.model}) with non-PII project & report context. Do not enter names or personal identifiers.`
        : "Using built-in Local Project AI (add GEMINI_API_KEY in .env to enable live Gemini responses). Do not enter names or personal identifiers.";
    }
    if (scrSelect) {
      const prev = scrSelect.value;
      scrSelect.innerHTML = `<option value="">Screening: Auto (${state.history.length ? state.history[0].id : "none"})</option><option value="__none__">Screening: Don't attach</option>`;
      for (const s of state.history.slice(0, 20)) {
        const opt = document.createElement("option");
        opt.value = s.id;
        opt.textContent = `${s.id} · ${s.case_label} (${s.score_percent}%)`;
        scrSelect.appendChild(opt);
      }
      if (prev && [...scrSelect.options].some((o) => o.value === prev)) scrSelect.value = prev;
    }
    if (xraySelect) {
      const prev = xraySelect.value;
      xraySelect.innerHTML = `<option value="">X-Ray: Auto (${state.xrays.length ? state.xrays[0].id : "none"})</option><option value="__none__">X-Ray: Don't attach</option>`;
      for (const x of state.xrays.slice(0, 20)) {
        const opt = document.createElement("option");
        opt.value = x.id;
        opt.textContent = `${x.id} · ${x.case_label} (${x.combined_score_percent}%)`;
        xraySelect.appendChild(opt);
      }
      if (prev && [...xraySelect.options].some((o) => o.value === prev)) xraySelect.value = prev;
    }
    if (state.aiStatus?.suggested_followups) {
      renderPatientAISuggestions(state.aiStatus.suggested_followups);
    }
  }

  function clearPatientAIChat() {
    state.aiChatHistory = [];
    const log = document.getElementById("guide-chat-log");
    if (!log) return;
    log.innerHTML = "";
    addPatientGuideMessage(
      "PulmoFuzzy AI",
      "Chat cleared. Ask about your provisional screening/X-ray pattern summary, educational TB treatment & testing overviews, or how this project works. Always check with a qualified doctor to confirm.",
      "guide-message",
      { badgeText: "Assistant" }
    );
  }

  async function askPatientGuide(question) {
    const cleanQuestion = String(question || "").trim();
    if (!cleanQuestion || state.aiSending) return;

    const submitBtn = document.getElementById("patient-guide-submit");
    const includeToggle = document.getElementById("ai-include-context");
    const scrSelect = document.getElementById("ai-screening-select");
    const xraySelect = document.getElementById("ai-xray-select");

    const includeContext = includeToggle ? includeToggle.checked : true;
    const rawScr = scrSelect ? scrSelect.value : "";
    const rawXray = xraySelect ? xraySelect.value : "";
    const screeningId = rawScr && rawScr !== "__none__" ? rawScr : null;
    const xrayId = rawXray && rawXray !== "__none__" ? rawXray : null;
    const effectiveInclude = includeContext && !(rawScr === "__none__" && rawXray === "__none__");

    addPatientGuideMessage("You", cleanQuestion, "guide-message is-user");
    const loadingBubble = addPatientGuideMessage(
      "PulmoFuzzy AI",
      "Analyzing project & report context...",
      "guide-message is-loading",
      { badgeText: "Thinking" }
    );

    state.aiSending = true;
    if (submitBtn) submitBtn.disabled = true;

    try {
      const res = await api("/api/patient-ai/chat", {
        method: "POST",
        json: {
          question: cleanQuestion,
          history: state.aiChatHistory.slice(-10),
          screening_id: rawScr === "__none__" ? "__none__" : screeningId,
          xray_id: rawXray === "__none__" ? "__none__" : xrayId,
          include_patient_context: effectiveInclude,
        },
      });
      loadingBubble.remove();

      const badgeLabel =
        res.mode === "gemini"
          ? `Gemini AI · ${res.model}`
          : res.mode === "emergency"
          ? "Urgent Safety Notice"
          : "Local Project AI";
      const extraClass = res.mode === "emergency" ? "guide-message is-emergency" : "guide-message";
      const subnoteParts = [];
      if (res.context_used?.screening_id || res.context_used?.xray_id) {
        const refs = [res.context_used.screening_id, res.context_used.xray_id].filter(Boolean);
        subnoteParts.push(`Context used: ${refs.join(" + ")}`);
      }
      if (res.fallback_reason && res.mode === "local_fallback") {
        subnoteParts.push(res.fallback_reason);
      }
      if (res.mode !== "emergency") {
        subnoteParts.push("Educational guidance only — check with a qualified doctor to confirm.");
      }

      addPatientGuideMessage("PulmoFuzzy AI", res.answer, extraClass, {
        badgeText: badgeLabel,
        subnote: subnoteParts.join(" · "),
        includeBookingAction: Boolean(res.show_booking_action),
      });

      state.aiChatHistory.push({ role: "user", content: cleanQuestion });
      state.aiChatHistory.push({ role: "assistant", content: res.answer });
      if (res.suggested_followups) {
        renderPatientAISuggestions(res.suggested_followups);
      }
    } catch (err) {
      loadingBubble.remove();
      addPatientGuideMessage(
        "PulmoFuzzy AI",
        `Sorry, I couldn't process that right now (${err.message}). Please try again.`,
        "guide-message",
        { badgeText: "Error" }
      );
      showToast(err.message, "error");
    } finally {
      state.aiSending = false;
      if (submitBtn) submitBtn.disabled = false;
    }
  }

  async function generateFinalCombinedReport() {
    if (state.aiSending) return;
    const reportBtn = document.getElementById("ai-final-report-btn");
    const submitBtn = document.getElementById("patient-guide-submit");
    const scrSelect = document.getElementById("ai-screening-select");
    const xraySelect = document.getElementById("ai-xray-select");

    const rawScr = scrSelect ? scrSelect.value : "";
    const rawXray = xraySelect ? xraySelect.value : "";
    const screeningId = rawScr && rawScr !== "__none__" ? rawScr : null;
    const xrayId = rawXray && rawXray !== "__none__" ? rawXray : null;

    addPatientGuideMessage("You", "Generate a final combined report for my screening, X-ray, and doctor review.", "guide-message is-user");
    const loadingBubble = addPatientGuideMessage(
      "PulmoFuzzy AI",
      "Compiling final combined report...",
      "guide-message is-loading",
      { badgeText: "Generating" }
    );

    state.aiSending = true;
    if (reportBtn) reportBtn.disabled = true;
    if (submitBtn) submitBtn.disabled = true;

    try {
      const res = await api("/api/patient-ai/final-report", {
        method: "POST",
        json: {
          screening_id: rawScr === "__none__" ? "__none__" : screeningId,
          xray_id: rawXray === "__none__" ? "__none__" : xrayId,
        },
      });
      loadingBubble.remove();

      const badgeLabel = res.mode === "gemini" ? `Final Report · ${res.model}` : "Final Report · Local AI";
      const refs = [res.context_used?.screening_id, res.context_used?.xray_id].filter(Boolean);
      const subnoteParts = [];
      if (refs.length) subnoteParts.push(`Included records: ${refs.join(" + ")}`);
      if (res.fallback_reason && res.mode === "local_fallback") subnoteParts.push(res.fallback_reason);
      subnoteParts.push("Educational guidance only — check with a qualified doctor to confirm.");

      addPatientGuideMessage("PulmoFuzzy AI", res.report, "guide-message", {
        badgeText: badgeLabel,
        subnote: subnoteParts.join(" · "),
        finalReportText: res.report,
      });
      state.aiChatHistory.push({ role: "user", content: "Generate final combined report" });
      state.aiChatHistory.push({ role: "assistant", content: res.report });
    } catch (err) {
      loadingBubble.remove();
      addPatientGuideMessage(
        "PulmoFuzzy AI",
        `Could not generate the final report (${err.message}). Please try again.`,
        "guide-message",
        { badgeText: "Error" }
      );
      showToast(err.message, "error");
    } finally {
      state.aiSending = false;
      if (reportBtn) reportBtn.disabled = false;
      if (submitBtn) submitBtn.disabled = false;
    }
  }

  function openPatientAIWithContext({ screeningId = null, xrayId = null, prompt = "" } = {}) {
    const includeToggle = document.getElementById("ai-include-context");
    const scrSelect = document.getElementById("ai-screening-select");
    const xraySelect = document.getElementById("ai-xray-select");
    if (includeToggle) includeToggle.checked = true;
    if (scrSelect && screeningId && [...scrSelect.options].some((o) => o.value === screeningId)) {
      scrSelect.value = screeningId;
    }
    if (xraySelect && xrayId && [...xraySelect.options].some((o) => o.value === xrayId)) {
      xraySelect.value = xrayId;
    }
    navigateTo("patient-guide");
    if (prompt) {
      askPatientGuide(prompt);
    }
  }

  // ---------- Data Loading ----------
  async function refreshAllWorkspaceData() {
    try {
      const [sysData, histData, sampleData, xrayData, aiStatusData] = await Promise.all([
        api("/api/system/status"),
        api("/api/history"),
        api("/api/samples"),
        api("/api/xray/submissions"),
        api("/api/patient-ai/status").catch(() => null),
      ]);
      state.system = sysData;
      state.history = histData.items || [];
      state.presets = sampleData.presets || [];
      state.xrays = xrayData.items || [];
      if (aiStatusData) state.aiStatus = aiStatusData;

      if (!state.currentResult && state.history.length > 0) {
        state.currentResult = state.history[0];
      }
      if (!state.latestXray && state.xrays.length > 0) {
        state.latestXray = state.xrays[0];
      }
      if (state.activeDoctorCase) {
        state.activeDoctorCase = state.xrays.find((x) => x.id === state.activeDoctorCase.id) || null;
      }
      renderSystemBadges();
      renderOverview();
      renderPresets();
      renderHistoryTable();
      renderModelInsights();
      renderResultsPage();
      renderLatestXrayResult();
      renderXrayTrackerTable();
      renderDoctorQueue();
      renderPatientAIControls();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function renderSystemBadges() {
    if (!state.system) return;
    const pill = document.getElementById("engine-status-pill");
    const text = document.getElementById("engine-status-text");
    const isRF = state.system.engine_mode === "random_forest";
    pill.classList.toggle("is-demo", false);
    text.textContent = isRF ? "Random Forest + SHAP" : "Fuzzy Rule Engine";
    document.getElementById("nav-history-count").textContent = String(state.history.length);
    document.getElementById("nav-xray-count").textContent = String(state.xrays.length);
    const pendingCount = state.xrays.filter((x) => x.status === "pending_review").length;
    const pendingBadge = document.getElementById("nav-pending-count");
    if (pendingBadge) pendingBadge.textContent = String(pendingCount);
  }

  // ---------- Overview Dashboard (Lumina Glass + Pulmo Telemetry) ----------
  function buildSmoothSplinePath(pts) {
    if (!pts.length) return "";
    if (pts.length === 1) return `M ${pts[0].x.toFixed(1)} ${pts[0].y.toFixed(1)}`;
    let d = `M ${pts[0].x.toFixed(1)} ${pts[0].y.toFixed(1)}`;
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[i === 0 ? 0 : i - 1];
      const p1 = pts[i];
      const p2 = pts[i + 1];
      const p3 = pts[i + 2 < pts.length ? i + 2 : pts.length - 1];
      const cp1x = p1.x + (p2.x - p0.x) / 6;
      const cp1y = p1.y + (p2.y - p0.y) / 6;
      const cp2x = p2.x - (p3.x - p1.x) / 6;
      const cp2y = p2.y - (p3.y - p1.y) / 6;
      d += ` C ${cp1x.toFixed(1)} ${cp1y.toFixed(1)}, ${cp2x.toFixed(1)} ${cp2y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`;
    }
    return d;
  }

  function renderGlowLungSVG(accentMode = "normal") {
    const isWarn = accentMode === "elevated";
    const glowStroke = isWarn ? "#f59e0b" : "#38bdf8";
    return `
      <svg viewBox="0 0 260 220" width="245" height="205" role="img" aria-label="Glowing pulmonary telemetry map">
        <defs>
          <radialGradient id="lungGlowBg" cx="50%" cy="50%" r="52%">
            <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.28"/>
            <stop offset="65%" stop-color="#0ea5e9" stop-opacity="0.08"/>
            <stop offset="100%" stop-color="#0ea5e9" stop-opacity="0"/>
          </radialGradient>
          <linearGradient id="lungBodyFill" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stop-color="#7dd3fc" stop-opacity="0.48"/>
            <stop offset="55%" stop-color="#0284c7" stop-opacity="0.26"/>
            <stop offset="100%" stop-color="#1e3a8a" stop-opacity="0.34"/>
          </linearGradient>
          <linearGradient id="lungApexWarn" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stop-color="${glowStroke}" stop-opacity="0.55"/>
            <stop offset="100%" stop-color="#0284c7" stop-opacity="0.16"/>
          </linearGradient>
          <filter id="pulmoGlow" x="-25%" y="-25%" width="150%" height="150%">
            <feGaussianBlur stdDeviation="4" result="blur"/>
            <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
          </filter>
        </defs>
        <circle cx="130" cy="112" r="95" fill="url(#lungGlowBg)"/>
        <!-- Trachea & Bronchi -->
        <path d="M130 16v46m0 0l-28 24m28-24l28 24" stroke="#bae6fd" stroke-width="4.5" stroke-linecap="round" fill="none" opacity="0.85"/>
        <path d="M126 24h8M126 32h8M126 40h8M126 48h8" stroke="#e0f2fe" stroke-width="1.4" stroke-linecap="round" opacity="0.65"/>
        <!-- Right Lung (viewer left) -->
        <path d="M114 58c-22 2-46 28-56 64-9 32-8 66 10 74 14 6 35-2 46-14 6-7 8-22 8-45V76c0-11-3-18-8-18Z"
          fill="url(#lungBodyFill)" stroke="#7dd3fc" stroke-width="2" filter="url(#pulmoGlow)"/>
        <!-- Apical highlight zone -->
        <path d="M111 61c-16 3-34 20-43 44l46 6V76c0-9-1-14-3-15Z" fill="url(#lungApexWarn)" opacity="0.78"/>
        <!-- Left Lung (viewer right) -->
        <path d="M146 58c22 2 46 28 56 64 9 32 8 66-10 74-14 6-35-2-46-14-6-7-8-22-8-45V76c0-11 3-18 8-18Z"
          fill="url(#lungBodyFill)" stroke="#7dd3fc" stroke-width="2" filter="url(#pulmoGlow)"/>
        <!-- Bronchial tree branches -->
        <g stroke="#bae6fd" stroke-width="1.5" stroke-linecap="round" fill="none" opacity="0.72">
          <path d="M102 86c-12 8-22 22-26 38m22-24c-6 14-8 32-6 52m10-34c8 12 10 26 8 42"/>
          <path d="M158 86c12 8 22 22 26 38m-22-24c6 14 8 32 6 52m-10-34c-8 12-10 26-8 42"/>
        </g>
        <!-- Subtle scan reticle -->
        <line x1="50" y1="112" x2="210" y2="112" stroke="#38bdf8" stroke-width="0.8" stroke-dasharray="4 4" opacity="0.45"/>
      </svg>
    `;
  }

  function renderOverview() {
    if (!state.system) return;
    const stats = state.system.user_stats || {};
    document.getElementById("kpi-total").textContent = String(stats.total_screenings ?? state.history.length);
    const tbCount = state.history.filter((h) => h.prediction === 1).length;
    document.getElementById("kpi-flagged").textContent = String(tbCount);

    const isRF = state.system.engine_mode === "random_forest";
    document.getElementById("kpi-engine").textContent = isRF ? "Random Forest" : "Fuzzy Engine";
    document.getElementById("kpi-engine-sub").textContent = isRF
      ? "Trained RF + SHAP active"
      : "Fuzzy symptom scoring active";

    const isDoctor = state.user?.account_type === "doctor";
    const pending = state.xrays.filter((x) => x.status === "pending_review").length;
    const reviewed = state.xrays.filter((x) => x.status === "follow_up" || x.status === "cleared").length;
    document.getElementById("kpi-xray-label").textContent = isDoctor ? "Patient X-Rays" : "My X-Ray Uploads";
    document.getElementById("kpi-xray-total").textContent = String(state.xrays.length);
    document.getElementById("kpi-xray-sub").textContent = isDoctor
      ? `${pending} pending · ${reviewed} reviewed`
      : `${pending} awaiting doctor review`;

    renderPulmoStage();
    renderLobeCapsuleChart();
    renderOverviewChart();
    renderOverviewProgressRing();
    renderOverviewRiskAndParams();
    renderSystemStatusStrip();
    renderOverviewRecentTable();
  }

  function renderPulmoStage() {
    const wrap = document.getElementById("overview-pulmo-stage");
    if (!wrap) return;
    const x = state.latestXray;
    const s = state.currentResult;
    const m = x?.image_metrics || {};
    const score = Number(x?.combined_score_percent ?? s?.score_percent ?? 0);
    const isElevated = score >= 50 || Number(m.upper_zone_opacity || 0) >= 0.55;

    const views = [
      { id: "map", label: "Lung Map" },
      { id: "original", label: "Original" },
      { id: "processed", label: "Heatmap" },
      { id: "zones", label: "Zones" },
    ];

    let centerVisual = renderGlowLungSVG(isElevated ? "elevated" : "normal");
    let caption = x
      ? `${x.case_label} · ${x.id} (${x.combined_score_percent}% pattern index)`
      : "No X-ray uploaded yet — showing interactive pulmonary telemetry baseline";

    if (x && (state.pulmoView === "original" || state.pulmoView === "processed")) {
      const variant = state.pulmoView === "original" ? "original" : "processed";
      centerVisual = `<img src="${xrayImageUrl(x.id, variant)}" alt="${variant} chest X-ray for ${esc(x.case_label)}">`;
      caption = `${variant === "original" ? "Original Chest Radiograph" : "Processed Lung ROI & Opacity Heatmap"} · ${esc(x.id)}`;
    } else if (state.pulmoView === "zones") {
      centerVisual = renderGlowLungSVG("elevated");
      caption = x
        ? `Apical Ratio ${Number(m.apical_ratio || 1).toFixed(2)} · Upper Asymmetry ${Number(m.upper_asymmetry || 0).toFixed(3)}`
        : "Bilateral Upper / Lower ROI Zone Telemetry Preview";
    }

    const upperOp = x ? `${Math.round(Number(m.upper_zone_opacity || 0) * 100)}%` : "Baseline";
    const asym = x ? Number(m.bilateral_asymmetry || 0).toFixed(3) : "0.000";
    const statusText = x ? x.status_label : s ? s.band : "Ready";
    const pillActionLabel = x ? (x.status === "pending_review" ? "Needs Review" : "Inspect Scan") : "Upload X-Ray";
    const targetNav = state.user?.account_type === "doctor" && x ? "doctor-queue" : "xray";

    wrap.innerHTML = `
      <div class="panel-header" style="margin-bottom:0.65rem;">
        <div>
          <h2>Pulmonary Diagnostic Telemetry</h2>
          <p class="panel-desc">${x ? `Latest X-ray submission: ${esc(x.case_label)}` : "Bilateral lung-zone & symptom pattern overview"}</p>
        </div>
        <span class="pill-tag ${isElevated ? "" : "pill-muted"}">${x ? esc(x.id) : "Live Stage"}</span>
      </div>
      <div class="pulmo-stage-grid">
        <div class="pulmo-view-strip" role="tablist" aria-label="Pulmonary view selector">
          ${views.map((v) => `
            <button type="button" class="pulmo-view-thumb ${state.pulmoView === v.id ? "is-active" : ""}" data-pulmo-view="${v.id}">
              <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
                <path d="M12 4v8m0 0l-3.5 3m3.5-3l3.5 3M8.5 8.5C6.5 9.5 5.5 11.8 5.5 14c0 2.5 1.3 4.2 3 4.2 1.3 0 2.5-1 3.5-2.4m3.5-7.3c2 1 3 3.3 3 5.5 0 2.5-1.3 4.2-3 4.2-1.3 0-2.5-1-3.5-2.4"/>
              </svg>
              <span>${v.label}</span>
            </button>
          `).join("")}
        </div>
        <div class="pulmo-visual-center">
          ${centerVisual}
          <div class="pulmo-stage-caption">${esc(caption)}</div>
        </div>
        <div class="pulmo-telemetry-col">
          <div class="pulmo-telemetry-row">
            <span class="tele-dot ${isElevated ? "tele-dot-amber" : "tele-dot-blue"}"></span>
            <span class="tele-label">Upper Opacity:</span>
            <span class="tele-val ${isElevated ? "is-amber" : "is-blue"}">${esc(upperOp)}</span>
          </div>
          <div class="pulmo-telemetry-row">
            <span class="tele-icon" aria-hidden="true">≈</span>
            <span class="tele-label">Asymmetry:</span>
            <span class="tele-val ${Number(m.bilateral_asymmetry || 0) > 0.45 ? "is-amber" : ""}">${esc(asym)}</span>
          </div>
          <div class="pulmo-telemetry-row">
            <span class="tele-icon" aria-hidden="true">∿</span>
            <span class="tele-label">Pattern Index:</span>
            <span class="tele-val">${score ? `${score}%` : "—"}</span>
          </div>
          <div class="pulmo-telemetry-row">
            <span class="tele-icon" aria-hidden="true">◎</span>
            <span class="tele-label">Apical Ratio:</span>
            <span class="tele-val">${x ? Number(m.apical_ratio || 0).toFixed(2) : "—"}</span>
          </div>
          <div class="pulmo-telemetry-row">
            <span class="tele-icon" aria-hidden="true">△</span>
            <span class="tele-label">Status:</span>
            <span class="tele-val ${isElevated ? "is-amber" : "is-ok"}">${esc(statusText)}</span>
          </div>
          <button type="button" class="pulmo-review-pill" id="pulmo-stage-action-btn">${esc(pillActionLabel)}</button>
        </div>
      </div>
    `;

    wrap.querySelectorAll("[data-pulmo-view]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.pulmoView = btn.dataset.pulmoView;
        renderPulmoStage();
      });
    });
    const actBtn = document.getElementById("pulmo-stage-action-btn");
    if (actBtn) {
      actBtn.addEventListener("click", () => navigateTo(targetNav));
    }
  }

  function renderLobeCapsuleChart() {
    const wrap = document.getElementById("overview-lobe-chart");
    if (!wrap) return;
    const x = state.latestXray;
    const s = state.currentResult;
    const m = x?.image_metrics;

    let bars;
    let subtitle;
    if (m) {
      subtitle = "Lung-zone opacity & heterogeneity profile";
      const clamp = (v) => Math.max(12, Math.min(98, Math.round(v)));
      bars = [
        { label: "RUL", pct: clamp((m.upper_zone_opacity || 0.4) * 100) },
        { label: "RML", pct: clamp((m.upper_asymmetry || 0.35) * 100) },
        { label: "RLL", pct: clamp((m.lower_zone_opacity || 0.42) * 100) },
        { label: "LUL", pct: clamp((m.upper_heterogeneity || 0.25) * 180) },
        { label: "LLL", pct: clamp((m.lung_dense_fraction || 0.2) * 160) },
      ];
    } else if (s?.inputs) {
      subtitle = "Latest screening symptom intensity (0–3 scaled)";
      const inp = s.inputs;
      const toPct = (v) => Math.max(10, Math.round((Number(v || 0) / 3) * 100));
      bars = [
        { label: "Cough", pct: toPct(inp.cough_severity) },
        { label: "Fever", pct: toPct(inp.fever) },
        { label: "Sweats", pct: toPct(inp.night_sweats) },
        { label: "Weight", pct: toPct(inp.weight_loss) },
        { label: "Sputum", pct: toPct(inp.blood_in_sputum) },
      ];
    } else {
      subtitle = "Upload an X-ray or run a screening to populate";
      bars = [
        { label: "RUL", pct: 48 },
        { label: "RML", pct: 62 },
        { label: "RLL", pct: 44 },
        { label: "LUL", pct: 66 },
        { label: "LLL", pct: 52 },
      ];
    }

    wrap.innerHTML = `
      <div class="panel-header" style="margin-bottom:0.5rem;">
        <div>
          <h2>Regional Lung &amp; Zone Profile</h2>
          <p class="panel-desc">${esc(subtitle)}</p>
        </div>
      </div>
      <div class="lobe-chart-wrap" role="img" aria-label="Regional lung zone vertical capsule chart">
        <div class="lobe-y-axis">
          <span>100%</span>
          <span>75%</span>
          <span>50%</span>
          <span>25%</span>
          <span>0%</span>
        </div>
        ${bars.map((b) => {
          const isAmber = b.pct >= 60;
          return `
            <div class="lobe-col" title="${esc(b.label)}: ${b.pct}%">
              <div class="lobe-bar-track ${isAmber ? "is-warn-track" : ""}">
                <div class="lobe-bar-fill ${isAmber ? "is-amber" : "is-blue"}" style="height:${b.pct}%"></div>
              </div>
              <span class="lobe-label">${esc(b.label)}</span>
            </div>
          `;
        }).join("")}
      </div>
    `;
  }

  function renderOverviewChart() {
    const wrap = document.getElementById("overview-chart-wrap");
    const items = [...state.history].slice(0, 10).reverse();
    if (items.length === 0) {
      wrap.innerHTML = `<div class="empty-state"><p class="muted-text">No screenings run yet. Launch a case in TB Screening Lab to populate your trajectory chart.</p></div>`;
      return;
    }

    const w = 640;
    const h = 218;
    const padL = 44;
    const padR = 26;
    const padT = 26;
    const padB = 34;
    const plotW = w - padL - padR;
    const plotH = h - padT - padB;

    const points = items.map((item, idx) => {
      const x = items.length === 1 ? padL + plotW / 2 : padL + (idx / (items.length - 1)) * plotW;
      const y = padT + plotH - (item.score_percent / 100) * plotH;
      return { x, y, item };
    });

    const linePath = buildSmoothSplinePath(points);
    const first = points[0];
    const last = points[points.length - 1];
    const areaPath = `${linePath} L ${last.x.toFixed(1)} ${(padT + plotH).toFixed(1)} L ${first.x.toFixed(1)} ${(padT + plotH).toFixed(1)} Z`;
    const thresholdY = (padT + plotH - 0.5 * plotH).toFixed(1);

    const gridLines = [0, 25, 50, 75, 100].map((pct) => {
      const gy = (padT + plotH - (pct / 100) * plotH).toFixed(1);
      return `
        <line x1="${padL}" y1="${gy}" x2="${w - padR}" y2="${gy}" stroke="var(--border-subtle)" stroke-dasharray="${pct === 50 ? "5,5" : "2,4"}" opacity="${pct === 50 ? "0.7" : "0.45"}" />
        <text x="6" y="${Number(gy) + 3}" font-size="10" fill="${pct === 50 ? "var(--warn)" : "var(--text-muted)"}">${pct}%</text>
      `;
    }).join("");

    const dots = points.map((p, idx) => {
      const isLast = idx === points.length - 1;
      const color = p.item.prediction === 1 ? "#f59e0b" : "#38bdf8";
      return `
        <g>
          <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${isLast ? 6 : 4}" fill="${isLast ? "#ffffff" : color}" stroke="${color}" stroke-width="2.5">
            <title>${esc(p.item.case_label)}: ${p.item.score_percent}% (${esc(p.item.class_label)})</title>
          </circle>
          <text x="${p.x.toFixed(1)}" y="${h - 10}" text-anchor="middle" font-size="10" fill="var(--text-muted)">${esc(p.item.id.slice(-4))}</text>
        </g>
      `;
    }).join("");

    // Floating glass callout badge on latest point (Image 1 style)
    const tipX = Math.min(w - 132, Math.max(padL + 8, last.x - 56));
    const tipY = Math.max(4, last.y - 44);
    const tooltipSvg = `
      <g transform="translate(${tipX.toFixed(1)}, ${tipY.toFixed(1)})">
        <rect width="114" height="34" rx="10" fill="rgba(15, 23, 42, 0.72)" stroke="rgba(255,255,255,0.28)" stroke-width="1"/>
        <text x="57" y="13" text-anchor="middle" font-size="9" fill="rgba(255,255,255,0.75)">${esc(last.item.id)}</text>
        <text x="57" y="27" text-anchor="middle" font-size="12" font-weight="700" fill="#ffffff">${esc(last.item.score_percent)}% Score</text>
      </g>
    `;

    wrap.innerHTML = `
      <svg viewBox="0 0 ${w} ${h}" width="100%" role="img" aria-label="Screening score trajectory chart">
        <defs>
          <linearGradient id="trajAreaGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.42"/>
            <stop offset="100%" stop-color="#6366f1" stop-opacity="0.02"/>
          </linearGradient>
          <linearGradient id="trajStrokeGrad" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stop-color="#c084fc"/>
            <stop offset="50%" stop-color="#60a5fa"/>
            <stop offset="100%" stop-color="#ffffff"/>
          </linearGradient>
          <filter id="trajGlow" x="-10%" y="-20%" width="120%" height="140%">
            <feGaussianBlur stdDeviation="2.5" result="b"/>
            <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
          </filter>
        </defs>
        ${gridLines}
        ${items.length > 1 ? `<path d="${areaPath}" fill="url(#trajAreaGrad)" />` : ""}
        ${items.length > 1 ? `<path d="${linePath}" fill="none" stroke="url(#trajStrokeGrad)" stroke-width="3" stroke-linecap="round" filter="url(#trajGlow)" />` : ""}
        ${dots}
        ${tooltipSvg}
      </svg>
    `;
  }

  function renderOverviewProgressRing() {
    const wrap = document.getElementById("overview-progress-ring");
    if (!wrap) return;
    const total = state.history.length;
    const tbCount = state.history.filter((h) => h.prediction === 1).length;
    const nonTbCount = total - tbCount;
    const latestPct = state.currentResult?.score_percent ?? state.latestXray?.combined_score_percent ?? 68;
    const normPct = Math.max(0, Math.min(100, Math.round(latestPct)));
    const r = 54;
    const circ = 2 * Math.PI * r;
    const dashOffset = circ * (1 - normPct / 100);

    const nonTbShare = total ? Math.round((nonTbCount / total) * 100) : 72;
    const tbShare = total ? Math.round((tbCount / total) * 100) : 28;
    const xrayCount = state.xrays.length;
    const reviewedCount = state.xrays.filter((x) => x.status === "cleared" || x.status === "follow_up").length;
    const reviewShare = xrayCount ? Math.round((reviewedCount / xrayCount) * 100) : 0;

    wrap.innerHTML = `
      <div class="donut-legend-grid">
        <div class="gauge-wrap">
          <svg viewBox="0 0 140 140" width="142" height="142" role="img" aria-label="Pattern index ${normPct}%">
            <defs>
              <linearGradient id="ringGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#c084fc"/>
                <stop offset="50%" stop-color="#38bdf8"/>
                <stop offset="100%" stop-color="#0a84ff"/>
              </linearGradient>
            </defs>
            <circle cx="70" cy="70" r="${r}" fill="none" stroke="rgba(148,163,184,0.18)" stroke-width="14"/>
            <circle cx="70" cy="70" r="${r}" fill="none" stroke="url(#ringGrad)" stroke-width="14"
              stroke-linecap="round" stroke-dasharray="${circ.toFixed(1)}" stroke-dashoffset="${dashOffset.toFixed(1)}"
              transform="rotate(-90 70 70)"/>
            <text x="70" y="67" text-anchor="middle" font-size="24" font-weight="800" fill="var(--text-primary)">${normPct}%</text>
            <text x="70" y="85" text-anchor="middle" font-size="10" fill="var(--text-muted)">${state.currentResult || state.latestXray ? "Active Index" : "Baseline Norm"}</text>
          </svg>
        </div>
        <div class="donut-legend-list">
          <div class="donut-legend-row">
            <span class="donut-legend-left"><span class="legend-dot" style="background:#34d399;"></span>Non-TB Pattern</span>
            <strong>${nonTbShare}%</strong>
          </div>
          <div class="donut-legend-row">
            <span class="donut-legend-left"><span class="legend-dot" style="background:#f59e0b;"></span>TB Pattern</span>
            <strong>${tbShare}%</strong>
          </div>
          <div class="donut-legend-row">
            <span class="donut-legend-left"><span class="legend-dot" style="background:#38bdf8;"></span>X-Ray Reviewed</span>
            <strong>${reviewShare}%</strong>
          </div>
          <div class="donut-legend-row">
            <span class="donut-legend-left"><span class="legend-dot" style="background:#c084fc;"></span>Fuzzy Features</span>
            <strong>25 Active</strong>
          </div>
        </div>
      </div>
    `;
  }

  function buildSparkSVG(values, strokeColor, gradId) {
    const w = 136;
    const h = 54;
    const pts = values.map((v, i) => ({
      x: 6 + (i / Math.max(1, values.length - 1)) * (w - 14),
      y: h - 8 - (Math.max(0, Math.min(100, v)) / 100) * (h - 16),
    }));
    const path = buildSmoothSplinePath(pts);
    const last = pts[pts.length - 1];
    const area = `${path} L ${last.x.toFixed(1)} ${h} L ${pts[0].x.toFixed(1)} ${h} Z`;
    return `
      <svg viewBox="0 0 ${w} ${h}" width="100%" height="54" aria-hidden="true">
        <defs>
          <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${strokeColor}" stop-opacity="0.38"/>
            <stop offset="100%" stop-color="${strokeColor}" stop-opacity="0"/>
          </linearGradient>
        </defs>
        <path d="${area}" fill="url(#${gradId})"/>
        <path d="${path}" fill="none" stroke="${strokeColor}" stroke-width="2.2" stroke-linecap="round"/>
        <circle cx="${last.x.toFixed(1)}" cy="${last.y.toFixed(1)}" r="3.5" fill="#ffffff" stroke="${strokeColor}" stroke-width="2"/>
      </svg>
    `;
  }

  function renderOverviewRiskAndParams() {
    const riskWrap = document.getElementById("overview-risk-cards");
    const paramWrap = document.getElementById("overview-param-bars");
    const modWrap = document.getElementById("overview-modules-row");
    if (!riskWrap || !paramWrap || !modWrap) return;

    const scores = state.history.slice(0, 6).reverse().map((h) => h.score_percent);
    const spark1 = scores.length >= 2 ? scores : [14, 24, 19, 32, 30, Math.round(state.latestXray?.combined_score_percent ?? 22)];
    const spark2 = spark1.map((v) => Math.max(6, Math.min(94, 100 - v)));

    const tbPct = Math.round(state.currentResult?.score_percent ?? state.latestXray?.combined_score_percent ?? 22);
    const asymPct = Math.round((state.latestXray?.image_metrics?.bilateral_asymmetry ?? 0.08) * 100);
    const tbElev = tbPct >= 50;
    const asymElev = asymPct >= 45;

    riskWrap.innerHTML = `
      <article class="sparkline-card">
        <div class="spark-head">
          <span class="spark-title">TB Pattern Index</span>
          <span class="spark-pill ${tbElev ? "is-elevated" : "is-normal"}">● ${tbElev ? "Elevated" : "Normal"}</span>
        </div>
        <div class="spark-body">
          <div class="spark-metric">${tbPct}<span>%</span><span class="spark-arrow">${tbElev ? "↑" : "↓"}</span></div>
          ${buildSparkSVG(spark1, tbElev ? "#f59e0b" : "#38bdf8", "sparkGrad1")}
        </div>
      </article>
      <article class="sparkline-card">
        <div class="spark-head">
          <span class="spark-title">Opacity Asymmetry</span>
          <span class="spark-pill ${asymElev ? "is-elevated" : "is-normal"}">● ${asymElev ? "Elevated" : "Normal"}</span>
        </div>
        <div class="spark-body">
          <div class="spark-metric">${asymPct}<span>%</span><span class="spark-arrow">${asymElev ? "↑" : "↓"}</span></div>
          ${buildSparkSVG(spark2, asymElev ? "#f59e0b" : "#0a84ff", "sparkGrad2")}
        </div>
      </article>
    `;

    const m = state.latestXray?.image_metrics;
    const inp = state.currentResult?.inputs;
    const p1 = m ? Math.round((m.upper_zone_opacity || 0.5) * 100) : Math.round(((inp?.cough_severity ?? 2) / 3) * 100);
    const p2 = m ? Math.round((m.lower_zone_opacity || 0.65) * 100) : Math.round(((inp?.fatigue ?? 2.2) / 3) * 100);
    const p3 = Math.min(100, Math.round(((inp?.cough_duration_weeks ?? 3) / 8) * 100));

    const paramRows = [
      { name: m ? "Upper Zone Opacity" : "Cough Severity", val: p1, norm: 50 },
      { name: m ? "Lower Zone Clarity" : "Fatigue / Systemic", val: p2, norm: 65 },
      { name: "Cough Duration Index", val: p3, norm: 50 },
    ];

    paramWrap.innerHTML = `
      <div class="panel-header" style="margin-bottom:0.75rem;">
        <div>
          <h2>Spirometric &amp; Fuzzy Parameters</h2>
          <p class="panel-desc">Normalized respiratory &amp; symptom activation thresholds</p>
        </div>
      </div>
      <div class="param-bars-list">
        ${paramRows.map((row) => {
          const isWarn = row.val >= row.norm;
          return `
            <div>
              <div class="param-bar-head">
                <span class="param-bar-name">${esc(row.name)}</span>
                <span class="param-bar-vals">
                  <strong>${row.val}%</strong>
                  <span class="${isWarn ? "param-delta-down" : "param-delta-ok"}">${isWarn ? "↑" : "↓"} ${row.norm}% cutoff</span>
                </span>
              </div>
              <div class="param-capsule-track">
                <div class="param-capsule-fill ${isWarn ? "is-amber" : ""}" style="width:${Math.max(8, row.val)}%"></div>
              </div>
            </div>
          `;
        }).join("")}
      </div>
    `;

    const isDoctor = state.user?.account_type === "doctor";
    const cards = [
      {
        nav: "screening",
        dot: "is-green",
        title: "Symptom Lab",
        svg: `<svg viewBox="0 0 64 64" width="60" height="60" fill="none"><circle cx="32" cy="32" r="24" fill="rgba(56,189,248,0.16)" stroke="#38bdf8" stroke-width="1.6"/><path d="M14 33h10l4-11 7 21 5-13h10" stroke="#7dd3fc" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
      },
      {
        nav: isDoctor ? "doctor-queue" : "xray",
        dot: state.xrays.some((xr) => xr.status === "pending_review") ? "is-yellow" : "is-green",
        title: isDoctor ? "Doctor Review" : "X-Ray Scan",
        svg: `<svg viewBox="0 0 64 64" width="60" height="60" fill="none"><rect x="14" y="10" width="36" height="44" rx="8" fill="rgba(139,92,246,0.18)" stroke="#c084fc" stroke-width="1.6"/><path d="M32 19v18m-7-12c-3.5 1.5-5 5-5 8.5 0 3.5 2 6 4.5 6 2 0 3.8-1.5 5-3.8m7-10.7c3.5 1.5 5 5 5 8.5 0 3.5-2 6-4.5 6-2 0-3.8-1.5-5-3.8" stroke="#e9d5ff" stroke-width="2" stroke-linecap="round"/></svg>`,
      },
      {
        nav: "patient-guide",
        dot: "is-green",
        title: "Patient AI",
        svg: `<svg viewBox="0 0 64 64" width="60" height="60" fill="none"><circle cx="32" cy="32" r="24" fill="rgba(34,197,94,0.16)" stroke="#4ade80" stroke-width="1.6"/><path d="M22 25h20M22 33h14M22 41h9" stroke="#86efac" stroke-width="2.6" stroke-linecap="round"/></svg>`,
      },
    ];

    modWrap.innerHTML = `
      <div class="panel-header" style="margin-bottom:0.65rem;">
        <div>
          <h2>Related Diagnostic Modules</h2>
          <p class="panel-desc">Connected pulmonary screening &amp; guidance tools</p>
        </div>
        <button type="button" class="btn btn-glass btn-sm" data-nav="about">View All ›</button>
      </div>
      <div class="organ-module-grid">
        ${cards.map((c) => `
          <button type="button" class="organ-module-card" data-mod-nav="${c.nav}">
            <span class="organ-dot ${c.dot}" aria-hidden="true"></span>
            <div class="organ-visual">${c.svg}</div>
            <div class="organ-pill-foot">
              <span>${esc(c.title)}</span>
              <span class="organ-arrow-circle" aria-hidden="true">↗</span>
            </div>
          </button>
        `).join("")}
      </div>
    `;

    modWrap.querySelectorAll("[data-mod-nav]").forEach((btn) => {
      btn.addEventListener("click", () => navigateTo(btn.dataset.modNav));
    });
    modWrap.querySelectorAll("[data-nav]").forEach((btn) => {
      btn.addEventListener("click", () => navigateTo(btn.dataset.nav));
    });
  }

  function renderSystemStatusStrip() {
    const wrap = document.getElementById("overview-system-status");
    if (!wrap || !state.system) return;
    const isRF = state.system.engine_mode === "random_forest";
    const pilOk = state.system.packages?.PIL !== false;
    wrap.innerHTML = `
      <div class="sys-status-items">
        <div class="sys-status-item">
          <span class="status-dot" style="background:var(--ok);"></span>
          <div>
            <strong>${isRF ? "Random Forest + SHAP" : "Fuzzy Rule Engine"}</strong>
            <small>Operational</small>
          </div>
        </div>
        <div class="sys-status-item">
          <span class="status-dot" style="background:var(--ok);"></span>
          <div>
            <strong>Fuzzy Membership Engine</strong>
            <small>Operational · 18 curves</small>
          </div>
        </div>
        <div class="sys-status-item ${pilOk ? "" : "is-warn"}">
          <span class="status-dot" style="background:${pilOk ? "var(--ok)" : "var(--warn)"};"></span>
          <div>
            <strong>X-Ray Image Processor</strong>
            <small>${pilOk ? "Operational · Lung ROI" : "Limited"}</small>
          </div>
        </div>
      </div>
      <div class="toolbar-row">
        <button type="button" class="btn btn-glass btn-sm" id="status-theme-btn">Switch Theme</button>
        <button type="button" class="btn btn-ghost btn-sm" id="status-audit-btn">Audit Trail →</button>
      </div>
    `;
    document.getElementById("status-theme-btn")?.addEventListener("click", toggleThemeQuick);
    document.getElementById("status-audit-btn")?.addEventListener("click", () => navigateTo("settings"));
  }

  function renderOverviewRecentTable() {
    const wrap = document.getElementById("overview-recent-table");
    const items = state.history.slice(0, 5);
    if (items.length === 0) {
      wrap.innerHTML = `<p class="muted-text">No recent screenings yet. Try loading a sample patient in TB Screening Lab.</p>`;
      return;
    }
    wrap.innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Case ID</th>
            <th>Reference</th>
            <th>Cough (wks)</th>
            <th>Score</th>
            <th>Pattern Class</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          ${items.map((r) => `
            <tr>
              <td><code>${esc(r.id)}</code></td>
              <td>${esc(r.case_label)}</td>
              <td>${esc(r.inputs.cough_duration_weeks)}</td>
              <td><strong>${esc(r.score_percent)}%</strong></td>
              <td><span class="badge ${r.prediction === 1 ? "badge-warn" : "badge-ok"}">${r.prediction === 1 ? "▲" : "●"} ${esc(r.class_label)}</span></td>
              <td><button type="button" class="btn btn-ghost btn-sm inspect-rec-btn" data-id="${esc(r.id)}">Inspect</button></td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;
    wrap.querySelectorAll(".inspect-rec-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rec = state.history.find((h) => h.id === btn.dataset.id);
        if (rec) {
          state.currentResult = rec;
          navigateTo("results");
        }
      });
    });
  }

  // ---------- Screening Lab & Live Fuzzy Visualizer ----------
  function buildScreeningControls() {
    const grid = document.getElementById("symptom-sliders-grid");
    const focusSel = document.getElementById("fuzzy-focus-select");
    grid.innerHTML = "";
    focusSel.innerHTML = "";

    SYMPTOM_FIELDS.forEach((field) => {
      const card = document.createElement("div");
      card.className = "slider-card";
      card.innerHTML = `
        <div class="slider-top">
          <label for="input-${field.key}">${esc(field.label)}</label>
          <span id="badge-${field.key}" class="severity-pill sev-0">0 · None</span>
        </div>
        <input id="input-${field.key}" name="${field.key}" type="range" min="0" max="3" step="1" value="0">
        <div class="slider-ticks"><span>None</span><span>Mild</span><span>Mod</span><span>Severe</span></div>
      `;
      grid.appendChild(card);

      const input = card.querySelector("input");
      input.addEventListener("input", () => {
        updateSliderBadge(field.key, Number(input.value));
        updateLiveFuzzyPanel();
      });

      const opt = document.createElement("option");
      opt.value = field.key;
      opt.textContent = field.label;
      focusSel.appendChild(opt);
    });

    focusSel.addEventListener("change", updateLiveFuzzyPanel);
    updateSliderBadge("cough_severity", 1);
    document.getElementById("input-cough_severity").value = "1";
    updateSliderBadge("fatigue", 1);
    document.getElementById("input-fatigue").value = "1";
    updateLiveFuzzyPanel();
  }

  function updateSliderBadge(key, val) {
    const badge = document.getElementById(`badge-${key}`);
    if (!badge) return;
    badge.textContent = SEVERITY_TEXT[Math.round(val)] || String(val);
    badge.className = `severity-pill sev-${Math.round(val)}`;
  }

  function getScreeningFormValues() {
    const values = {
      cough_duration_weeks: Number(document.getElementById("cough-duration").value || 0),
    };
    SYMPTOM_FIELDS.forEach((f) => {
      values[f.key] = Number(document.getElementById(`input-${f.key}`).value || 0);
    });
    return values;
  }

  function applyValuesToForm(values, label = "") {
    document.getElementById("cough-duration").value = String(values.cough_duration_weeks ?? 2);
    SYMPTOM_FIELDS.forEach((f) => {
      const val = Number(values[f.key] ?? 0);
      const input = document.getElementById(`input-${f.key}`);
      input.value = String(val);
      updateSliderBadge(f.key, val);
    });
    if (label) {
      document.getElementById("case-label").value = label;
    }
    updateLiveFuzzyPanel();
  }

  function renderPresets() {
    const wrap = document.getElementById("preset-buttons");
    wrap.innerHTML = "";
    state.presets.forEach((preset) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-outline btn-sm";
      btn.textContent = preset.title;
      btn.title = preset.subtitle;
      btn.addEventListener("click", () => {
        applyValuesToForm(preset.values, preset.title);
        showToast(`Loaded preset: ${preset.title}`, "info");
      });
      wrap.appendChild(btn);
    });
  }

  function updateLiveFuzzyPanel() {
    const values = getScreeningFormValues();
    const focusKey = document.getElementById("fuzzy-focus-select").value || "cough_severity";
    const xVal = values[focusKey] ?? 0;

    // Draw SVG membership curve for focusKey
    const w = 400;
    const h = 175;
    const padL = 34;
    const padR = 16;
    const padT = 16;
    const padB = 28;
    const pw = w - padL - padR;
    const ph = h - padT - padB;
    const sx = (x) => padL + (x / 3) * pw;
    const sy = (y) => padT + ph - y * ph;

    const lowPts = [0, 1, 2, 3].map((x) => `${sx(x)},${sy(fuzzyLow(x))}`).join(" ");
    const medPts = [0, 1.5, 3].map((x) => `${sx(x)},${sy(fuzzyMedium(x))}`).join(" ");
    const highPts = [0, 1, 2, 3].map((x) => `${sx(x)},${sy(fuzzyHigh(x))}`).join(" ");

    const cx = sx(xVal);
    const lDeg = fuzzyLow(xVal);
    const mDeg = fuzzyMedium(xVal);
    const hDeg = fuzzyHigh(xVal);

    document.getElementById("fuzzy-curve-svg-wrap").innerHTML = `
      <svg viewBox="0 0 ${w} ${h}" width="100%" role="img" aria-label="Fuzzy membership curves">
        <line x1="${padL}" y1="${padT + ph}" x2="${w - padR}" y2="${padT + ph}" stroke="var(--border-subtle)" />
        <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + ph}" stroke="var(--border-subtle)" />
        <polyline fill="none" stroke="#10b981" stroke-width="2.5" points="${lowPts}" />
        <polyline fill="none" stroke="#f59e0b" stroke-width="2.5" points="${medPts}" />
        <polyline fill="none" stroke="#ef4444" stroke-width="2.5" points="${highPts}" />
        <line x1="${cx}" y1="${padT}" x2="${cx}" y2="${padT + ph}" stroke="var(--brand)" stroke-dasharray="4,3" stroke-width="1.8" />
        <circle cx="${cx}" cy="${sy(lDeg)}" r="4.5" fill="#10b981" stroke="var(--bg-surface)" stroke-width="1.5" />
        <circle cx="${cx}" cy="${sy(mDeg)}" r="4.5" fill="#f59e0b" stroke="var(--bg-surface)" stroke-width="1.5" />
        <circle cx="${cx}" cy="${sy(hDeg)}" r="4.5" fill="#ef4444" stroke="var(--bg-surface)" stroke-width="1.5" />
        <text x="${sx(0)}" y="${h - 8}" text-anchor="middle" font-size="10" fill="var(--text-muted)">0 (None)</text>
        <text x="${sx(1)}" y="${h - 8}" text-anchor="middle" font-size="10" fill="var(--text-muted)">1</text>
        <text x="${sx(2)}" y="${h - 8}" text-anchor="middle" font-size="10" fill="var(--text-muted)">2</text>
        <text x="${sx(3)}" y="${h - 8}" text-anchor="middle" font-size="10" fill="var(--text-muted)">3 (Severe)</text>
        <text x="6" y="${padT + 4}" font-size="10" fill="var(--text-muted)">1.0</text>
        <text x="6" y="${padT + ph + 3}" font-size="10" fill="var(--text-muted)">0.0</text>
      </svg>
      <div class="chip-row">
        <span class="badge badge-ok">Low: ${lDeg.toFixed(2)}</span>
        <span class="badge badge-warn">Med: ${mDeg.toFixed(2)}</span>
        <span class="badge badge-info">High: ${hDeg.toFixed(2)}</span>
      </div>
    `;

    // All 6 bars
    const barsWrap = document.getElementById("fuzzy-live-bars");
    barsWrap.innerHTML = SYMPTOM_FIELDS.map((f) => {
      const v = values[f.key] ?? 0;
      const l = fuzzyLow(v);
      const m = fuzzyMedium(v);
      const hVal = fuzzyHigh(v);
      const sum = l + m + hVal || 1;
      return `
        <div class="fuzzy-bar-row">
          <div class="fuzzy-bar-head">
            <span>${esc(f.label)} (${v})</span>
            <span class="muted-text">L:${l.toFixed(2)} M:${m.toFixed(2)} H:${hVal.toFixed(2)}</span>
          </div>
          <div class="fuzzy-tri-bar">
            <div class="seg-low" style="width:${(l / sum) * 100}%"></div>
            <div class="seg-med" style="width:${(m / sum) * 100}%"></div>
            <div class="seg-high" style="width:${(hVal / sum) * 100}%"></div>
          </div>
        </div>
      `;
    }).join("");
  }

  // ---------- Prediction Results & XAI ----------
  function renderGaugeSVG(percent, isTB) {
    const r = 64;
    const c = 2 * Math.PI * r;
    const offset = c * (1 - Math.max(0, Math.min(100, percent)) / 100);
    const gid = isTB ? "gaugeGradWarn" : "gaugeGradOk";
    return `
      <svg viewBox="0 0 160 160" width="168" height="168" role="img" aria-label="Model score ${percent}%">
        <defs>
          <linearGradient id="gaugeGradWarn" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stop-color="#fbbf24"/>
            <stop offset="100%" stop-color="#f59e0b"/>
          </linearGradient>
          <linearGradient id="gaugeGradOk" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stop-color="#38bdf8"/>
            <stop offset="100%" stop-color="#22c55e"/>
          </linearGradient>
        </defs>
        <circle cx="80" cy="80" r="${r}" fill="none" stroke="rgba(148,163,184,0.18)" stroke-width="14" />
        <circle cx="80" cy="80" r="${r}" fill="none" stroke="url(#${gid})" stroke-width="14"
          stroke-linecap="round" stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${offset.toFixed(1)}"
          transform="rotate(-90 80 80)" />
        <text x="80" y="76" text-anchor="middle" font-size="26" font-weight="800" fill="var(--text-primary)">${percent}%</text>
        <text x="80" y="98" text-anchor="middle" font-size="11" fill="var(--text-muted)">Pattern Score</text>
      </svg>
    `;
  }

  function renderResultsPage() {
    const rec = state.currentResult;
    const empty = document.getElementById("results-empty-state");
    const content = document.getElementById("results-content");
    if (!rec) {
      empty.hidden = false;
      content.hidden = true;
      return;
    }
    empty.hidden = true;
    content.hidden = false;

    const isTB = rec.prediction === 1;
    document.getElementById("result-gauge-svg").innerHTML = renderGaugeSVG(rec.score_percent, isTB);
    document.getElementById("result-id-badge").textContent = rec.id;
    document.getElementById("result-engine-badge").textContent =
      rec.engine_mode === "random_forest" ? "Random Forest + SHAP" : "Fuzzy Rule Engine";
    document.getElementById("result-time-label").textContent = formatTime(rec.timestamp);
    document.getElementById("result-case-title").textContent = rec.case_label;

    const banner = document.getElementById("result-class-banner");
    banner.className = `class-banner ${isTB ? "is-tb" : "is-non-tb"}`;
    banner.innerHTML = `<span aria-hidden="true">${isTB ? "▲" : "✓"}</span><span>${esc(rec.class_label)} · ${esc(rec.band)}</span>`;
    document.getElementById("result-disclaimer").textContent = rec.disclaimer;

    document.getElementById("result-xai-method").textContent = `Method: ${rec.explanation_method} (baseline ${Math.round((rec.baseline || 0.3) * 100)}%)`;

    const maxAbs = Math.max(0.05, ...(rec.contributions || []).map((c) => Math.abs(c.impact)));
    document.getElementById("result-waterfall-wrap").innerHTML = (rec.contributions || []).map((c) => {
      const pct = Math.min(48, (Math.abs(c.impact) / maxAbs) * 48);
      const isPos = c.impact >= 0;
      const sign = isPos ? "+" : "";
      return `
        <div class="wf-row">
          <div class="wf-label">
            <strong>${esc(c.label)}</strong>
            <small>${esc(c.detail)}</small>
          </div>
          <div class="wf-track">
            <div class="wf-center"></div>
            <div class="wf-bar ${isPos ? "is-pos" : "is-neg"}" style="width:${pct.toFixed(1)}%"></div>
          </div>
          <div class="wf-val">${sign}${c.impact.toFixed(3)}</div>
        </div>
      `;
    }).join("");

    const profileRows = Object.values(rec.fuzzy_profile || {});
    document.getElementById("result-fuzzy-table").innerHTML = `
      <table>
        <thead>
          <tr><th>Symptom</th><th>Raw</th><th>Low</th><th>Med</th><th>High</th><th>Dominant</th></tr>
        </thead>
        <tbody>
          ${profileRows.map((p) => `
            <tr>
              <td>${esc(p.label)}</td>
              <td>${esc(p.raw)} (${esc(p.severity_text)})</td>
              <td>${p.low.toFixed(2)}</td>
              <td>${p.medium.toFixed(2)}</td>
              <td>${p.high.toFixed(2)}</td>
              <td><span class="badge badge-info">${esc(p.dominant)}</span></td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;

    const vecEntries = Object.entries(rec.fuzzy_vector || {});
    document.getElementById("result-vector-grid").innerHTML = vecEntries.map(([k, v]) => `
      <div class="vector-chip"><span>${esc(k)}</span><strong>${Number(v).toFixed(3)}</strong></div>
    `).join("");
  }

  function downloadFile(filename, content, mime) {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  // ---------- Chest X-Ray Processing & Doctor Tracking ----------
  function xrayImageUrl(submissionId, variant) {
    return `/api/xray/image/${encodeURIComponent(submissionId)}/${variant}?token=${encodeURIComponent(state.token || "")}`;
  }

  function statusBadgeClass(status) {
    if (status === "cleared") return "badge-ok";
    if (status === "follow_up" || status === "under_review") return "badge-warn";
    return "badge-info";
  }

  function renderXrayMetricsHTML(sub) {
    const m = sub.image_metrics || {};
    const review = sub.doctor_review;
    const isTB = sub.prediction === 1;
    const pct = Number(sub.combined_score_percent ?? m.imaging_score_percent ?? 0);
    const imgPct = Number(m.imaging_score_percent ?? 0);
    const sym = sub.symptom_screening;
    const summary = sub.analysis_summary || {
      verdict: isTB ? `TB-Labelled Pattern Detected (${pct}%)` : `Non-TB-Labelled Pattern (${pct}%)`,
      score_formula: sym
        ? `Combined score = 60% X-Ray Image (${imgPct}%) + 40% Symptom Profile (${sym.score_percent}%) = ${pct}%.`
        : `Image-only analysis score = ${imgPct}% (50.0% cutoff for TB-labelled pattern).`,
      highlights: [
        `Threshold comparison: ${pct}% is ${isTB ? "at or above" : "below"} the 50.0% pattern cutoff (${sub.band}).`,
        `Upper-lung opacity is ${Number(m.upper_zone_opacity || 0).toFixed(2)} with apical-to-lower ratio ${Number(m.apical_ratio || 0).toFixed(2)}.`,
        `Bilateral left/right asymmetry is ${Number(m.bilateral_asymmetry || 0).toFixed(3)} and texture gradient density is ${Number(m.edge_density || 0).toFixed(3)}.`,
      ],
    };

    return `
      <div class="class-banner ${isTB ? "is-tb" : "is-non-tb"}" style="margin-top:0.85rem;">
        <span aria-hidden="true">${isTB ? "▲" : "✓"}</span>
        <span>${esc(summary.verdict)} · ${esc(sub.band)}</span>
      </div>
      <p class="small-text" style="margin:0.55rem 0 0;"><strong>TB Analysis Breakdown:</strong> ${esc(summary.score_formula)}</p>
      <div class="batch-kpi-strip" style="margin-top:0.85rem;">
        <div class="mini-kpi"><span>TB Pattern %</span><strong>${esc(pct)}%</strong></div>
        <div class="mini-kpi"><span>Non-TB Margin</span><strong>${(100 - pct).toFixed(1)}%</strong></div>
        <div class="mini-kpi"><span>X-Ray Image Score</span><strong>${esc(imgPct)}%</strong></div>
        <div class="mini-kpi"><span>${sym ? "Symptom Score" : "Bilateral Asymmetry"}</span><strong>${sym ? `${esc(sym.score_percent)}%` : Number(m.bilateral_asymmetry || 0).toFixed(3)}</strong></div>
      </div>
      <ul class="xray-findings-list">
        ${(summary.highlights || []).map((h) => `<li>${esc(h)}</li>`).join("")}
        ${(m.findings || []).map((f) => `<li>${esc(f)}</li>`).join("")}
      </ul>
      <p class="muted-text small-text" style="margin-top:0.55rem;">${esc(sub.disclaimer || "")}</p>
      ${review ? `
        <div class="doctor-note-box">
          <strong>Doctor Review (${esc(review.reviewed_by_name)} · ${esc(formatTime(review.reviewed_at))}):</strong>
          <div>Status: <strong>${esc(review.status_label)}</strong></div>
          ${review.recommendation ? `<div>Recommendation: ${esc(review.recommendation)}</div>` : ""}
          ${review.clinical_notes ? `<div>Notes: ${esc(review.clinical_notes)}</div>` : ""}
        </div>
      ` : `<p class="muted-text small-text" style="margin-top:0.7rem;">Status: <strong>${esc(sub.status_label)}</strong> — visible in the Doctor X-Ray Review Queue.</p>`}
    `;
  }

  function renderLatestXrayResult() {
    const wrap = document.getElementById("xray-latest-result");
    if (!wrap) return;
    const sub = state.latestXray;
    if (!sub) {
      wrap.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon" aria-hidden="true">◎</div>
          <p class="muted-text">Upload a chest X-ray to view the processed opacity overlay, lung-zone metrics, and tracking ID.</p>
        </div>
      `;
      return;
    }
    wrap.innerHTML = `
      <div class="results-meta-row">
        <span class="pill-tag">${esc(sub.id)}</span>
        <span class="badge ${statusBadgeClass(sub.status)}">${esc(sub.status_label)}</span>
        <span class="muted-text small-text">${esc(formatTime(sub.timestamp))}</span>
      </div>
      <div class="xray-compare-grid" style="margin-top:0.75rem;">
        <div class="xray-image-card">
          <header>Original Uploaded X-Ray</header>
          <img src="${xrayImageUrl(sub.id, "original")}" alt="Original chest X-ray for ${esc(sub.case_label)}">
        </div>
        <div class="xray-image-card">
          <header>Processed Lung ROI &amp; Opacity Heatmap</header>
          <img src="${xrayImageUrl(sub.id, "processed")}" alt="Processed X-ray heatmap for ${esc(sub.case_label)}">
        </div>
      </div>
      ${renderXrayMetricsHTML(sub)}
      <div class="form-actions" style="margin-top:0.85rem;">
        <button id="ask-ai-latest-xray-btn" type="button" class="btn btn-outline btn-sm">✦ Ask AI About This X-Ray</button>
      </div>
    `;
    const askBtn = document.getElementById("ask-ai-latest-xray-btn");
    if (askBtn) {
      askBtn.addEventListener("click", () => {
        openPatientAIWithContext({
          xrayId: sub.id,
          prompt: `Explain my uploaded X-ray ${sub.id} (${sub.case_label}) and what the scores mean.`,
        });
      });
    }
  }

  function renderXrayTrackerTable() {
    const wrap = document.getElementById("xray-tracker-table");
    if (!wrap) return;
    if (!state.xrays.length) {
      wrap.innerHTML = `<div class="empty-state"><p class="muted-text">No X-ray images uploaded yet. Upload a chest X-ray above to start tracking.</p></div>`;
      return;
    }
    wrap.innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Submission ID</th><th>Uploaded</th><th>Case Label</th><th>Image Score</th>
            <th>Tracking Status</th><th>Doctor Review</th><th>Actions</th>
          </tr>
        </thead>
        <tbody>
          ${state.xrays.map((item) => `
            <tr>
              <td><code>${esc(item.id)}</code></td>
              <td>${esc(formatTime(item.timestamp))}</td>
              <td>${esc(item.case_label)}<br><small class="muted-text">${esc(item.original_filename)}</small></td>
              <td><strong>${esc(item.combined_score_percent)}%</strong><br><small class="muted-text">${esc(item.band)}</small></td>
              <td><span class="badge ${statusBadgeClass(item.status)}">${esc(item.status_label)}</span></td>
              <td>${item.doctor_review ? `<strong>${esc(item.doctor_review.reviewed_by_name)}</strong><br><small class="muted-text">${esc(item.doctor_review.recommendation || item.doctor_review.clinical_notes || "Reviewed")}</small>` : `<span class="muted-text small-text">Awaiting review</span>`}</td>
              <td>
                <div class="toolbar-row">
                  <button type="button" class="btn btn-outline btn-sm xray-track-btn" data-id="${esc(item.id)}">Track</button>
                  <button type="button" class="btn btn-ghost btn-sm xray-del-btn" data-id="${esc(item.id)}" aria-label="Delete ${esc(item.id)}">✕</button>
                </div>
              </td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;

    wrap.querySelectorAll(".xray-track-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sub = state.xrays.find((x) => x.id === btn.dataset.id);
        if (sub) {
          state.latestXray = sub;
          renderLatestXrayResult();
          openXrayModal(sub);
        }
      });
    });

    wrap.querySelectorAll(".xray-del-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await api(`/api/xray/submissions/${encodeURIComponent(btn.dataset.id)}`, { method: "DELETE" });
          state.xrays = state.xrays.filter((x) => x.id !== btn.dataset.id);
          if (state.latestXray?.id === btn.dataset.id) state.latestXray = state.xrays[0] || null;
          renderSystemBadges();
          renderOverview();
          renderLatestXrayResult();
          renderXrayTrackerTable();
          renderDoctorQueue();
          showToast("X-ray submission deleted.", "info");
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    });
  }

  function openXrayModal(sub) {
    const dialog = document.getElementById("detail-modal");
    document.getElementById("modal-title").textContent = `${sub.id} · ${sub.case_label}`;
    const timeline = (sub.tracking_history || []).map((ev) => `
      <div class="audit-item">
        <div class="audit-top">
          <span>${esc(ev.status_label)} · ${esc(ev.actor_name)} (${esc(ev.actor_role)})</span>
          <span class="audit-time">${esc(formatTime(ev.timestamp))}</span>
        </div>
        <div class="muted-text small-text">${esc(ev.comment)}</div>
      </div>
    `).join("");

    document.getElementById("modal-body").innerHTML = `
      <div class="xray-compare-grid">
        <div class="xray-image-card">
          <header>Original X-Ray</header>
          <img src="${xrayImageUrl(sub.id, "original")}" alt="Original X-ray">
        </div>
        <div class="xray-image-card">
          <header>Processed Opacity Overlay</header>
          <img src="${xrayImageUrl(sub.id, "processed")}" alt="Processed X-ray">
        </div>
      </div>
      ${renderXrayMetricsHTML(sub)}
      <h3 style="margin-top:1rem;">Tracking Timeline</h3>
      <div class="audit-list">${timeline}</div>
    `;
    dialog.showModal();
  }

  function renderDoctorQueue() {
    const wrap = document.getElementById("doctor-queue-table");
    if (!wrap || state.user?.account_type !== "doctor") return;

    const filter = document.getElementById("doctor-status-filter")?.value || "all";
    const query = (document.getElementById("doctor-search")?.value || "").trim().toLowerCase();

    const filtered = state.xrays.filter((item) => {
      if (filter !== "all" && item.status !== filter) return false;
      if (!query) return true;
      return (
        item.id.toLowerCase().includes(query) ||
        (item.patient_name || "").toLowerCase().includes(query) ||
        (item.patient_email || "").toLowerCase().includes(query) ||
        (item.case_label || "").toLowerCase().includes(query)
      );
    });

    if (!filtered.length) {
      wrap.innerHTML = `<div class="empty-state"><p class="muted-text">No patient X-ray submissions match the current filter.</p></div>`;
    } else {
      wrap.innerHTML = `
        <table>
          <thead>
            <tr>
              <th>ID</th><th>Patient / User</th><th>Case Label</th><th>Score</th>
              <th>Status</th><th>Uploaded</th><th>Action</th>
            </tr>
          </thead>
          <tbody>
            ${filtered.map((item) => `
              <tr>
                <td><code>${esc(item.id)}</code></td>
                <td><strong>${esc(item.patient_name)}</strong><br><small class="muted-text">${esc(item.patient_email)}</small></td>
                <td>${esc(item.case_label)}<br><small class="muted-text">${esc(item.original_filename)}</small></td>
                <td><strong>${esc(item.combined_score_percent)}%</strong><br><small class="muted-text">${esc(item.band)}</small></td>
                <td><span class="badge ${statusBadgeClass(item.status)}">${esc(item.status_label)}</span></td>
                <td>${esc(formatTime(item.timestamp))}</td>
                <td><button type="button" class="btn btn-primary btn-sm doc-inspect-btn" data-id="${esc(item.id)}">Review X-Ray</button></td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      `;

      wrap.querySelectorAll(".doc-inspect-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          const found = state.xrays.find((x) => x.id === btn.dataset.id);
          if (found) openDoctorWorkspace(found);
        });
      });
    }

    if (state.activeDoctorCase) {
      openDoctorWorkspace(state.activeDoctorCase);
    }
  }

  function openDoctorWorkspace(sub) {
    state.activeDoctorCase = sub;
    const panel = document.getElementById("doctor-review-workspace");
    panel.hidden = false;
    document.getElementById("doc-review-title").textContent = `${sub.id} · ${sub.case_label}`;
    document.getElementById("doc-review-subtitle").textContent =
      `Uploaded by ${sub.patient_name} (${sub.patient_email}) on ${formatTime(sub.timestamp)}`;

    const pill = document.getElementById("doc-review-status-pill");
    pill.textContent = sub.status_label;
    pill.className = `badge ${statusBadgeClass(sub.status)}`;

    document.getElementById("doc-review-images").innerHTML = `
      <div class="xray-image-card">
        <header>Patient Original X-Ray (${esc(sub.original_filename)})</header>
        <img src="${xrayImageUrl(sub.id, "original")}" alt="Original patient X-ray">
      </div>
      <div class="xray-image-card">
        <header>Processed Lung-Field &amp; Opacity Heatmap</header>
        <img src="${xrayImageUrl(sub.id, "processed")}" alt="Processed patient X-ray heatmap">
      </div>
    `;

    const m = sub.image_metrics || {};
    const sym = sub.symptom_screening;
    document.getElementById("doc-review-metrics").innerHTML = `
      <div class="batch-kpi-strip">
        <div class="mini-kpi"><span>Combined Score</span><strong>${esc(sub.combined_score_percent)}%</strong></div>
        <div class="mini-kpi"><span>Imaging Score</span><strong>${esc(m.imaging_score_percent ?? 0)}%</strong></div>
        <div class="mini-kpi"><span>Upper Opacity</span><strong>${Number(m.upper_zone_opacity || 0).toFixed(2)}</strong></div>
        <div class="mini-kpi"><span>Asymmetry</span><strong>${Number(m.bilateral_asymmetry || 0).toFixed(3)}</strong></div>
      </div>
      ${sub.notes ? `<p style="margin-top:0.65rem;"><strong>User Notes:</strong> ${esc(sub.notes)}</p>` : ""}
      ${sym ? `<p class="muted-text small-text"><strong>Linked Symptom Score:</strong> ${esc(sym.score_percent)}% (${esc(sym.class_label)})</p>` : ""}
      <ul class="xray-findings-list">${(m.findings || []).map((f) => `<li>${esc(f)}</li>`).join("")}</ul>
    `;

    document.getElementById("doc-review-timeline").innerHTML = (sub.tracking_history || []).map((ev) => `
      <div class="audit-item">
        <div class="audit-top">
          <span>${esc(ev.status_label)} · ${esc(ev.actor_name)}</span>
          <span class="audit-time">${esc(formatTime(ev.timestamp))}</span>
        </div>
        <div class="muted-text small-text">${esc(ev.comment)}</div>
      </div>
    `).join("");

    document.getElementById("doc-status-select").value = sub.status === "pending_review" ? "under_review" : sub.status;
    document.getElementById("doc-recommendation").value = sub.doctor_review?.recommendation || "";
    document.getElementById("doc-clinical-notes").value = sub.doctor_review?.clinical_notes || "";
  }

  // ---------- History ----------
  function renderHistoryTable() {
    const wrap = document.getElementById("history-table-wrap");
    const query = (document.getElementById("history-search").value || "").trim().toLowerCase();
    const filter = document.getElementById("history-filter").value;

    const filtered = state.history.filter((item) => {
      if (filter !== "all" && String(item.prediction) !== filter) return false;
      if (!query) return true;
      return (
        item.id.toLowerCase().includes(query) ||
        (item.case_label || "").toLowerCase().includes(query) ||
        (item.notes || "").toLowerCase().includes(query)
      );
    });

    if (filtered.length === 0) {
      wrap.innerHTML = `<div class="empty-state"><p class="muted-text">No matching screening records found.</p></div>`;
      return;
    }

    wrap.innerHTML = `
      <table>
        <thead>
          <tr>
            <th>ID</th><th>Timestamp</th><th>Case Label</th><th>Score</th><th>Class</th><th>Engine</th><th>Actions</th>
          </tr>
        </thead>
        <tbody>
          ${filtered.map((item) => `
            <tr>
              <td><code>${esc(item.id)}</code></td>
              <td>${esc(formatTime(item.timestamp))}</td>
              <td>${esc(item.case_label)}</td>
              <td><strong>${item.score_percent}%</strong></td>
              <td><span class="badge ${item.prediction === 1 ? "badge-warn" : "badge-ok"}">${esc(item.class_label)}</span></td>
              <td><span class="muted-text small-text">${item.engine_mode === "random_forest" ? "Random Forest" : "Fuzzy Engine"}</span></td>
              <td>
                <div class="toolbar-row">
                  <button type="button" class="btn btn-outline btn-sm hist-open-btn" data-id="${esc(item.id)}">Open</button>
                  <button type="button" class="btn btn-ghost btn-sm hist-modal-btn" data-id="${esc(item.id)}">Quick View</button>
                  <button type="button" class="btn btn-ghost btn-sm hist-del-btn" data-id="${esc(item.id)}" aria-label="Delete ${esc(item.id)}">✕</button>
                </div>
              </td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;

    wrap.querySelectorAll(".hist-open-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rec = state.history.find((h) => h.id === btn.dataset.id);
        if (rec) {
          state.currentResult = rec;
          navigateTo("results");
        }
      });
    });

    wrap.querySelectorAll(".hist-modal-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rec = state.history.find((h) => h.id === btn.dataset.id);
        if (rec) openRecordModal(rec);
      });
    });

    wrap.querySelectorAll(".hist-del-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await api(`/api/history/${encodeURIComponent(btn.dataset.id)}`, { method: "DELETE" });
          state.history = state.history.filter((h) => h.id !== btn.dataset.id);
          renderSystemBadges();
          renderOverview();
          renderHistoryTable();
          showToast("Record deleted.", "info");
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    });
  }

  function openRecordModal(rec) {
    const dialog = document.getElementById("detail-modal");
    document.getElementById("modal-title").textContent = `${rec.id} · ${rec.case_label}`;
    document.getElementById("modal-body").innerHTML = `
      <div class="results-meta-row">
        <span class="badge ${rec.prediction === 1 ? "badge-warn" : "badge-ok"}">${esc(rec.class_label)} (${rec.score_percent}%)</span>
        <span class="muted-text">${esc(formatTime(rec.timestamp))}</span>
      </div>
      ${rec.notes ? `<p><strong>Notes:</strong> ${esc(rec.notes)}</p>` : ""}
      <h3>Submitted Inputs</h3>
      <div class="vector-grid">
        ${Object.entries(rec.inputs).map(([k, v]) => `<div class="vector-chip"><span>${esc(k)}</span><strong>${esc(v)}</strong></div>`).join("")}
      </div>
      <h3 style="margin-top:1rem;">Top Attribution Drivers</h3>
      <ul class="clean-list">
        ${(rec.contributions || []).slice(0, 6).map((c) => `<li><strong>${esc(c.label)}:</strong> ${c.impact >= 0 ? "+" : ""}${c.impact.toFixed(3)} (${esc(c.detail)})</li>`).join("")}
      </ul>
    `;
    dialog.showModal();
  }

  // ---------- Model & Dataset Studio ----------
  function renderModelInsights() {
    if (!state.system) return;
    const pkgs = state.system.packages || {};
    document.getElementById("model-status-body").innerHTML = `
      <ul class="clean-list">
        <li><strong>Active Engine:</strong> ${esc(state.system.engine_label)}</li>
        <li><strong>Random Forest Artifact:</strong> ${state.system.model_exists ? "Found (models/random_forest.joblib)" : "Not trained yet"}</li>
        <li><strong>Dataset File:</strong> ${state.system.dataset_exists ? `Present (${state.system.dataset_rows} rows)` : "Not uploaded yet"}</li>
        <li><strong>Python Packages:</strong> ${Object.entries(pkgs).map(([k, v]) => `${esc(k)}: ${v ? "✓" : "—"}`).join(" · ")}</li>
      </ul>
    `;

    const metricsBody = document.getElementById("model-metrics-body");
    const meta = state.system.metadata;
    if (!meta || !meta.metrics) {
      metricsBody.innerHTML = `<p class="muted-text">No trained Random Forest model uploaded yet. Upload a verified CSV with <code>tb_label</code> (0/1) and click <strong>Train Random Forest</strong>. Fuzzy Rule Engine scoring is currently active.</p>`;
    } else {
      const m = meta.metrics;
      const cm = m.confusion_matrix || [[0, 0], [0, 0]];
      metricsBody.innerHTML = `
        <div class="batch-kpi-strip">
          <div class="mini-kpi"><span>Accuracy</span><strong>${((m.accuracy || 0) * 100).toFixed(1)}%</strong></div>
          <div class="mini-kpi"><span>Precision</span><strong>${((m.precision || 0) * 100).toFixed(1)}%</strong></div>
          <div class="mini-kpi"><span>Recall</span><strong>${((m.recall || 0) * 100).toFixed(1)}%</strong></div>
          <div class="mini-kpi"><span>F1 Score</span><strong>${((m.f1 || 0) * 100).toFixed(1)}%</strong></div>
        </div>
        <div>
          <strong>Confusion Matrix (Test rows: ${m.test_rows ?? 0}${m.roc_auc !== undefined ? ` · ROC-AUC: ${m.roc_auc.toFixed(3)}` : ""})</strong>
          <div class="cm-grid">
            <div class="cm-cell"><span>True Neg (0→0)</span><strong>${cm[0]?.[0] ?? 0}</strong></div>
            <div class="cm-cell"><span>False Pos (0→1)</span><strong>${cm[0]?.[1] ?? 0}</strong></div>
            <div class="cm-cell"><span>False Neg (1→0)</span><strong>${cm[1]?.[0] ?? 0}</strong></div>
            <div class="cm-cell"><span>True Pos (1→1)</span><strong>${cm[1]?.[1] ?? 0}</strong></div>
          </div>
        </div>
      `;
    }

    document.getElementById("schema-table-wrap").innerHTML = `
      <table>
        <thead><tr><th>Column</th><th>Description</th><th>Type</th><th>Valid Range</th><th>Fuzzy Expanded</th></tr></thead>
        <tbody>
          ${(state.system.feature_schema || []).map((f) => `
            <tr>
              <td><code>${esc(f.name)}</code></td>
              <td>${esc(f.label)}</td>
              <td>${esc(f.type)}</td>
              <td>${esc(f.range)}</td>
              <td>${f.fuzzy ? "Yes (Low / Med / High)" : "Numeric direct"}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;
  }

  // ---------- Audit Log ----------
  async function loadAuditLog() {
    try {
      const data = await api("/api/audit");
      const wrap = document.getElementById("audit-log-list");
      const entries = data.entries || [];
      if (entries.length === 0) {
        wrap.innerHTML = `<p class="muted-text">No audit events recorded yet.</p>`;
        return;
      }
      wrap.innerHTML = entries.map((e) => `
        <div class="audit-item">
          <div class="audit-top">
            <span>${esc(e.action)}</span>
            <span class="audit-time">${esc(formatTime(e.timestamp))}</span>
          </div>
          <div class="muted-text small-text">${esc(e.detail)}</div>
        </div>
      `).join("");
    } catch {
      // ignore
    }
  }

  // ---------- Event Wiring ----------
  function wireEvents() {
    document.getElementById("tab-login").addEventListener("click", () => switchAuthTab("login"));
    document.getElementById("tab-register").addEventListener("click", () => switchAuthTab("register"));

    document.querySelectorAll("[data-login-portal]").forEach((btn) => {
      btn.addEventListener("click", () => setLoginPortal(btn.dataset.loginPortal));
    });
    document.querySelectorAll("[data-register-portal]").forEach((btn) => {
      btn.addEventListener("click", () => setRegisterPortal(btn.dataset.registerPortal));
    });

    document.querySelectorAll(".password-toggle").forEach((btn) => {
      btn.addEventListener("click", () => {
        const input = document.getElementById(btn.dataset.target);
        const show = input.type === "password";
        input.type = show ? "text" : "password";
        btn.setAttribute("aria-pressed", String(show));
        btn.textContent = show ? "Hide" : "Show";
      });
    });

    document.getElementById("login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("login-error");
      errBox.hidden = true;
      const btn = document.getElementById("login-submit-btn");
      btn.disabled = true;
      try {
        const email = document.getElementById("login-email").value.trim();
        const password = document.getElementById("login-password").value;
        const res = await api("/api/auth/login", {
          method: "POST",
          json: { email, password, account_type: state.loginPortal },
        });
        showToast(`Welcome back, ${res.user.full_name}`, "success");
        enterApp(res.user, res.token);
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("register-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("register-error");
      errBox.hidden = true;
      const btn = document.getElementById("register-submit-btn");
      btn.disabled = true;
      try {
        const res = await api("/api/auth/register", {
          method: "POST",
          json: {
            full_name: document.getElementById("reg-name").value.trim(),
            role: document.getElementById("reg-role").value.trim(),
            department: document.getElementById("reg-dept").value.trim(),
            email: document.getElementById("reg-email").value.trim(),
            password: document.getElementById("reg-password").value,
            account_type: state.registerPortal,
          },
        });
        showToast(`Account created for ${res.user.full_name}`, "success");
        enterApp(res.user, res.token);
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("auth-theme-toggle").addEventListener("click", toggleThemeQuick);
    document.getElementById("header-theme-toggle").addEventListener("click", toggleThemeQuick);

    document.querySelectorAll(".theme-choice-card").forEach((btn) => {
      btn.addEventListener("click", () => {
        applyTheme(btn.dataset.themeChoice, true);
        showToast(`Theme updated to ${btn.dataset.themeChoice}`, "success");
      });
    });

    document.getElementById("sidebar-logout-btn").addEventListener("click", handleLogout);
    document.getElementById("header-logout-btn").addEventListener("click", handleLogout);
    document.getElementById("settings-logout-btn").addEventListener("click", handleLogout);

    document.querySelectorAll(".nav-item[data-page]").forEach((btn) => {
      btn.addEventListener("click", () => navigateTo(btn.dataset.page));
    });
    document.querySelectorAll("[data-nav]").forEach((btn) => {
      btn.addEventListener("click", () => navigateTo(btn.dataset.nav));
    });
    document.getElementById("quick-new-screening-btn").addEventListener("click", () => navigateTo("screening"));

    const topSearch = document.getElementById("topbar-search");
    if (topSearch) {
      topSearch.addEventListener("keydown", (e) => {
        if (e.key !== "Enter") return;
        e.preventDefault();
        const q = topSearch.value.trim();
        if (!q) return;
        if (state.user?.account_type === "doctor" && q.toLowerCase().startsWith("xray")) {
          document.getElementById("doctor-search").value = q;
          navigateTo("doctor-queue");
        } else {
          document.getElementById("history-search").value = q;
          navigateTo("history");
        }
      });
    }

    const guideForm = document.getElementById("patient-guide-form");
    const guideInput = document.getElementById("patient-guide-question");
    guideForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const question = guideInput.value.trim();
      if (!question) return;
      askPatientGuide(question);
      guideInput.value = "";
      guideInput.focus();
    });
    guideInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        guideForm.requestSubmit();
      }
    });
    document.getElementById("ai-final-report-btn").addEventListener("click", generateFinalCombinedReport);
    document.getElementById("ai-clear-chat-btn").addEventListener("click", clearPatientAIChat);
    document.querySelectorAll(".guide-prompt").forEach((btn) => {
      btn.addEventListener("click", () => askPatientGuide(btn.dataset.question));
    });
    document.getElementById("mobile-menu-btn").addEventListener("click", openMobileDrawer);
    document.getElementById("sidebar-close-btn").addEventListener("click", closeMobileDrawer);
    document.getElementById("mobile-backdrop").addEventListener("click", closeMobileDrawer);

    document.querySelectorAll(".chip-btn[data-weeks]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.getElementById("cough-duration").value = btn.dataset.weeks;
      });
    });

    document.getElementById("reset-screening-btn").addEventListener("click", () => {
      applyValuesToForm(
        { cough_duration_weeks: 2, cough_severity: 1, fever: 0, night_sweats: 0, weight_loss: 0, blood_in_sputum: 0, fatigue: 1 },
        ""
      );
      document.getElementById("case-label").value = "";
      document.getElementById("case-notes").value = "";
      showToast("Form reset to baseline values.", "info");
    });

    document.getElementById("screening-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("screening-error");
      errBox.hidden = true;
      const btn = document.getElementById("run-screening-btn");
      btn.disabled = true;
      try {
        const vals = getScreeningFormValues();
        const res = await api("/api/screen", {
          method: "POST",
          json: {
            ...vals,
            case_label: document.getElementById("case-label").value,
            notes: document.getElementById("case-notes").value,
          },
        });
        state.currentResult = res.result;
        state.history.unshift(res.result);
        renderSystemBadges();
        renderOverview();
        renderHistoryTable();
        renderPatientAIControls();
        showToast(`Screening ${res.result.id} complete (${res.result.score_percent}%)`, "success");
        navigateTo("results");
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("ask-ai-result-btn").addEventListener("click", () => {
      if (!state.currentResult) return;
      openPatientAIWithContext({
        screeningId: state.currentResult.id,
        prompt: `Explain my symptom screening ${state.currentResult.id} (${state.currentResult.case_label}) and what the score and risk drivers mean.`,
      });
    });

    document.getElementById("export-json-btn").addEventListener("click", () => {
      if (!state.currentResult) return;
      downloadFile(`${state.currentResult.id}_report.json`, JSON.stringify(state.currentResult, null, 2), "application/json");
    });

    document.getElementById("export-csv-btn").addEventListener("click", () => {
      if (!state.currentResult) return;
      const r = state.currentResult;
      const cols = ["id", "case_label", "class_label", "score_percent", ...Object.keys(r.inputs)];
      const vals = [r.id, `"${r.case_label.replaceAll('"', '""')}"`, `"${r.class_label}"`, r.score_percent, ...Object.values(r.inputs)];
      downloadFile(`${r.id}_report.csv`, `${cols.join(",")}\n${vals.join(",")}\n`, "text/csv");
    });

    document.getElementById("print-report-btn").addEventListener("click", () => window.print());

    const xrayInput = document.getElementById("xray-file-input");
    const dropzone = document.getElementById("xray-dropzone");
    function updateLocalXrayPreview(file) {
      const wrap = document.getElementById("xray-local-preview-wrap");
      const img = document.getElementById("xray-local-preview-img");
      const meta = document.getElementById("xray-local-preview-meta");
      if (state.localPreviewUrl) {
        URL.revokeObjectURL(state.localPreviewUrl);
        state.localPreviewUrl = null;
      }
      if (!file) {
        wrap.hidden = true;
        return;
      }
      state.localPreviewUrl = URL.createObjectURL(file);
      img.src = state.localPreviewUrl;
      meta.textContent = `${file.name} · ${(file.size / 1024).toFixed(1)} KB`;
      wrap.hidden = false;
    }

    xrayInput.addEventListener("change", () => updateLocalXrayPreview(xrayInput.files?.[0]));
    dropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropzone.classList.add("is-dragover");
    });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("is-dragover"));
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("is-dragover");
      const dropped = e.dataTransfer?.files?.[0];
      if (dropped) {
        const dt = new DataTransfer();
        dt.items.add(dropped);
        xrayInput.files = dt.files;
        updateLocalXrayPreview(dropped);
      }
    });

    document.getElementById("xray-upload-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("xray-error");
      errBox.hidden = true;
      const file = xrayInput.files?.[0];
      if (!file) {
        errBox.textContent = "Select a chest X-ray image file first.";
        errBox.hidden = false;
        return;
      }
      const btn = document.getElementById("xray-upload-btn");
      btn.disabled = true;
      try {
        const fd = new FormData();
        fd.append("file", file);
        fd.append("case_label", document.getElementById("xray-case-label").value.trim());
        fd.append("notes", document.getElementById("xray-notes").value.trim());
        const attachSym = document.getElementById("xray-include-symptoms").checked;
        fd.append("include_symptoms", String(attachSym));
        if (attachSym) {
          fd.append("symptoms_json", JSON.stringify(getScreeningFormValues()));
        }
        const res = await api("/api/xray/upload", { method: "POST", body: fd });
        state.latestXray = res.submission;
        state.xrays.unshift(res.submission);
        renderSystemBadges();
        renderOverview();
        renderLatestXrayResult();
        renderXrayTrackerTable();
        renderDoctorQueue();
        renderPatientAIControls();
        showToast(`X-ray ${res.submission.id} processed & sent to Doctor Queue`, "success");
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("xray-refresh-btn").addEventListener("click", refreshAllWorkspaceData);
    document.getElementById("doctor-refresh-btn").addEventListener("click", refreshAllWorkspaceData);
    document.getElementById("doctor-status-filter").addEventListener("change", renderDoctorQueue);
    document.getElementById("doctor-search").addEventListener("input", renderDoctorQueue);

    document.getElementById("doctor-review-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!state.activeDoctorCase) return;
      const btn = document.getElementById("doc-submit-review-btn");
      btn.disabled = true;
      try {
        const res = await api(`/api/xray/submissions/${encodeURIComponent(state.activeDoctorCase.id)}/review`, {
          method: "POST",
          json: {
            status: document.getElementById("doc-status-select").value,
            recommendation: document.getElementById("doc-recommendation").value.trim(),
            clinical_notes: document.getElementById("doc-clinical-notes").value.trim(),
          },
        });
        const updated = res.submission;
        state.xrays = state.xrays.map((x) => (x.id === updated.id ? updated : x));
        state.activeDoctorCase = updated;
        renderSystemBadges();
        renderOverview();
        renderXrayTrackerTable();
        renderDoctorQueue();
        showToast(`Saved clinical review for ${updated.id}`, "success");
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("history-search").addEventListener("input", renderHistoryTable);
    document.getElementById("history-filter").addEventListener("change", renderHistoryTable);

    document.getElementById("history-export-all-btn").addEventListener("click", () => {
      if (!state.history.length) {
        showToast("History is empty.", "info");
        return;
      }
      const header = "id,timestamp,case_label,score_percent,class_label,engine_mode";
      const body = state.history.map((r) => [r.id, formatTime(r.timestamp).replaceAll(",", ""), `"${r.case_label.replaceAll('"', '""')}"`, r.score_percent, `"${r.class_label}"`, r.engine_mode].join(",")).join("\n");
      downloadFile("tb_screening_history.csv", `${header}\n${body}\n`, "text/csv");
    });

    document.getElementById("history-clear-btn").addEventListener("click", async () => {
      if (!state.history.length) return;
      try {
        await api("/api/history", { method: "DELETE" });
        state.history = [];
        state.currentResult = null;
        renderSystemBadges();
        renderOverview();
        renderHistoryTable();
        showToast("Screening history cleared.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("upload-dataset-btn").addEventListener("click", async () => {
      const file = document.getElementById("dataset-file-input").files?.[0];
      const fb = document.getElementById("dataset-feedback");
      if (!file) {
        fb.textContent = "Choose a verified CSV file first.";
        return;
      }
      const fd = new FormData();
      fd.append("file", file);
      try {
        const res = await api("/api/dataset/upload", { method: "POST", body: fd });
        fb.textContent = `Saved ${res.cleaned_rows} valid rows (class counts: ${JSON.stringify(res.class_counts)}).`;
        showToast("Dataset validated and saved.", "success");
        refreshAllWorkspaceData();
      } catch (err) {
        fb.textContent = `Validation failed: ${err.message}`;
        showToast(err.message, "error");
      }
    });

    document.getElementById("train-model-btn").addEventListener("click", async () => {
      const fb = document.getElementById("dataset-feedback");
      try {
        fb.textContent = "Training Random Forest model...";
        const res = await api("/api/model/train", { method: "POST" });
        fb.textContent = `Model trained on ${res.metadata.training_rows} rows.`;
        showToast("Random Forest model trained successfully!", "success");
        refreshAllWorkspaceData();
      } catch (err) {
        fb.textContent = err.message;
        showToast(err.message, "error");
      }
    });

    document.getElementById("profile-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/auth/profile", {
          method: "PATCH",
          json: {
            full_name: document.getElementById("prof-name").value.trim(),
            role: document.getElementById("prof-role").value.trim(),
            department: document.getElementById("prof-dept").value.trim(),
          },
        });
        state.user = res.user;
        renderUserChrome();
        loadAuditLog();
        showToast("Profile updated.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("password-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/api/auth/password", {
          method: "POST",
          json: {
            current_password: document.getElementById("curr-pass").value,
            new_password: document.getElementById("new-pass").value,
          },
        });
        e.target.reset();
        loadAuditLog();
        showToast("Password updated.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    document.getElementById("refresh-audit-btn").addEventListener("click", loadAuditLog);
  }

  // ---------- Bootstrap ----------
  async function init() {
    syncThemeUI();
    buildScreeningControls();
    wireEvents();
    loadDemoAccounts();

    if (state.token) {
      try {
        const res = await api("/api/auth/me");
        enterApp(res.user, state.token);
      } catch {
        clearSessionUI();
      }
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();

// ---------- Glass UI click ripple effect ----------
document.addEventListener("click", (event) => {
  const target = event.target.closest(
    "button, .quick-action-card, .nav-item"
  );

  if (!target || target.disabled) return;

  const rect = target.getBoundingClientRect();
  const ripple = document.createElement("span");

  const size = Math.max(rect.width, rect.height) * 1.8;

  ripple.className = "click-ripple";
  ripple.style.width = `${size}px`;
  ripple.style.height = `${size}px`;
  ripple.style.left = `${event.clientX - rect.left}px`;
  ripple.style.top = `${event.clientY - rect.top}px`;

  target.appendChild(ripple);

  ripple.addEventListener("animationend", () => {
    ripple.remove();
  }, { once: true });
});

