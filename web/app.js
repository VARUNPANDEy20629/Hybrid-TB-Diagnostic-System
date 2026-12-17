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
    "patient-guide": ["Patient Q&A Guide", "General TB information and help preparing for a healthcare visit"],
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
    loginPortal: "user",
    registerPortal: "user",
    activePage: "overview",
    guideInteractionId: null,
    lastGuideReport: null,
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
    const isDoc = state.loginPortal === "doctor";
    document.querySelectorAll("[data-login-portal]").forEach((btn) => {
      const active = btn.dataset.loginPortal === state.loginPortal;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
    const titleEl = document.getElementById("auth-main-title");
    const subEl = document.getElementById("auth-main-sub");
    const emailInput = document.getElementById("login-email");
    const submitBtn = document.getElementById("login-submit-btn");
    const heroHeadline = document.getElementById("auth-visual-headline");
    const storyTitle = document.getElementById("auth-story-title");
    const storyBody = document.getElementById("auth-story-body");
    const storyCta = document.getElementById("auth-story-cta");

    if (titleEl) {
      titleEl.innerHTML = isDoc
        ? "Clinician Portal<br><span>PulmoFuzzy</span> Workbench"
        : "Start Your Journey<br>with <span>PulmoFuzzy</span>";
    }
    if (subEl) {
      subEl.textContent = isDoc
        ? "Sign in with your doctor credentials or Google to review patient X-rays."
        : "Choose your portal and sign in with email or Google to continue.";
    }
    if (emailInput) {
      emailInput.placeholder = isDoc ? "doctor@tb-lab.org" : "user@tb-lab.org";
    }
    if (submitBtn) {
      submitBtn.textContent = isDoc ? "Sign in to Doctor Portal" : "Sign in to Patient Portal";
    }
    if (heroHeadline) {
      heroHeadline.innerHTML = isDoc
        ? "Precision X-ray<br>review &amp; triage"
        : "Guiding you to<br>clearer lung care";
    }
    if (storyTitle) {
      storyTitle.textContent = isDoc ? "Clinician Triage Queue" : "Patient & Doctor Connected";
    }
    if (storyBody) {
      storyBody.textContent = isDoc
        ? '"Inspect incoming patient chest X-rays side by side with lung-zone opacity heatmaps and send tracked clinical verdicts."'
        : '"Upload a chest X-ray in seconds, inspect transparent lung-zone opacity maps, and receive tracked clinical review notes directly from a doctor."';
    }
    if (storyCta) {
      storyCta.querySelector("span").textContent = isDoc ? "Enter Doctor Demo" : "Enter Patient Demo";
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
    document.getElementById("reg-email").placeholder = isDoc ? "doctor@tb-lab.org" : "patient@domain.com";
  }

  function setGooglePortal(portal) {
    state.googlePortal = portal === "doctor" ? "doctor" : "user";
    document.querySelectorAll("[data-google-portal]").forEach((btn) => {
      const active = btn.dataset.googlePortal === state.googlePortal;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
  }

  function switchAuthTab(mode) {
    document.getElementById("login-form-wrap").hidden = mode !== "login";
    document.getElementById("register-form-wrap").hidden = mode !== "register";
    document.getElementById("forgot-form-wrap").hidden = mode !== "forgot";
    document.getElementById("reset-form-wrap").hidden = mode !== "reset";
    ["login-error", "register-error", "forgot-error", "reset-error"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.hidden = true;
    });
  }

  async function loadDemoAccounts() {
    try {
      const data = await api("/api/auth/demo-accounts");
      state.demoAccounts = data.accounts || [];
      const wrap = document.getElementById("demo-account-buttons");
      wrap.innerHTML = "";
      state.demoAccounts.forEach((acc) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "demo-btn";
        const tag = acc.account_type === "doctor" ? "Doctor Demo" : "Patient Demo";
        btn.innerHTML = `<strong>${esc(tag)} · ${esc(acc.name)}</strong><small>${esc(acc.email)}</small>`;
        btn.addEventListener("click", () => {
          setLoginPortal(acc.account_type || "user");
          switchAuthTab("login");
          document.getElementById("login-email").value = acc.email;
          document.getElementById("login-password").value = acc.password;
          showToast(`Filled ${tag} credentials (${acc.name})`, "info");
        });
        wrap.appendChild(btn);
      });
    } catch {
      // ignore if offline
    }
  }

  async function loginDemoPortal(portal) {
    const targetType = portal === "doctor" ? "doctor" : "user";
    if (!state.demoAccounts?.length) {
      await loadDemoAccounts();
    }
    const acc = (state.demoAccounts || []).find((a) => a.account_type === targetType);
    if (!acc) return;
    try {
      const res = await api("/api/auth/login", {
        method: "POST",
        json: { email: acc.email, password: acc.password, account_type: targetType },
      });
      showToast(`Signed in to ${targetType === "doctor" ? "Doctor" : "Patient"} Demo`, "success");
      enterApp(res.user, res.token);
    } catch (err) {
      showToast(err.message, "error");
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
    const shell = document.getElementById("app-shell");
    shell.dataset.portal = isDoctor ? "doctor" : "patient";

    const initials = (state.user.full_name || "U")
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((s) => s[0].toUpperCase())
      .join("");
    document.getElementById("sidebar-avatar").textContent = initials || "U";
    document.getElementById("sidebar-user-name").textContent = state.user.full_name;
    document.getElementById("sidebar-user-role").textContent = state.user.role;

    document.getElementById("sidebar-brand-sub").textContent = isDoctor ? "Clinician Workbench" : "Patient Care Portal";
    document.getElementById("nav-workspace-label").textContent = isDoctor ? "Clinical Triage" : "Patient Care";
    document.getElementById("nav-overview-label").textContent = isDoctor ? "Triage Overview" : "My Care Home";
    document.getElementById("nav-xray-label").textContent = isDoctor ? "Test X-Ray Upload" : "Upload Chest X-Ray";
    document.getElementById("nav-screening-label").textContent = isDoctor ? "Clinical Screening Lab" : "Symptom Self-Check";
    document.getElementById("nav-results-label").textContent = isDoctor ? "Prediction & XAI" : "My Results";
    document.getElementById("nav-history-label").textContent = isDoctor ? "Screening Logs" : "My History";

    const quickBtn = document.getElementById("quick-new-screening-btn");
    if (quickBtn) {
      quickBtn.textContent = isDoctor ? "🩺 Review Queue" : "+ Upload X-Ray";
    }

    const portalPill = document.getElementById("portal-role-pill");
    if (portalPill) {
      portalPill.textContent = isDoctor ? "Doctor Workbench" : "Patient Portal";
      portalPill.classList.toggle("pill-muted", !isDoctor);
    }

    document.querySelectorAll(".doctor-only").forEach((el) => {
      el.hidden = !isDoctor;
    });
    document.querySelectorAll(".patient-only").forEach((el) => {
      el.hidden = isDoctor;
    });

    document.getElementById("prof-email").value = state.user.email;
    document.getElementById("prof-name").value = state.user.full_name || "";
    document.getElementById("prof-role").value = state.user.role || "";
    document.getElementById("prof-dept").value = state.user.department || "";
  }

  // ---------- Navigation ----------
  function navigateTo(page) {
    if (!PAGE_META[page]) page = "overview";
    const isDoctor = state.user?.account_type === "doctor";
    if ((page === "doctor-queue" || page === "insights") && !isDoctor) {
      page = "overview";
    }
    state.activePage = page;

    document.querySelectorAll(".page-section").forEach((sec) => {
      sec.hidden = sec.id !== `page-${page}`;
    });
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.page === page);
    });

    let [title, sub] = PAGE_META[page];
    if (page === "overview") {
      title = isDoctor ? "Clinician Triage Overview" : "My Care Home";
      sub = isDoctor
        ? "Incoming patient chest X-rays, clinical queue status, and model readiness"
        : "Your chest X-ray uploads, doctor feedback, and symptom self-checks";
    }
    document.getElementById("page-title").textContent = title;
    document.getElementById("page-subtitle").textContent = sub;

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

  function isAppointmentBookingQuestion(question) {
    const text = question.toLowerCase();
    return /\b(?:book|schedule|make|request|reserve|find|need|want)\b.{0,40}\b(?:appointment|doctor|clinician|visit)\b|\b(?:appointment|visit)\b.{0,30}\b(?:availability|available|book|schedule)\b/.test(text);
  }

  function getPatientGuideAnswer(question) {
    const text = question.toLowerCase().replace(/[’]/g, "'");

    if (/\b(?:can't|cannot|unable to|struggling to)\s+breathe\b|\b(?:difficulty|trouble)\s+breathing\b|\bsevere shortness of breath\b|\bnot breathing\b/.test(text)
      || /\bsevere chest pain\b/.test(text)
      || /\b(?:cough(?:ing)? up|spitting up)\s+(?:a lot of|large amount of|large amounts of) blood\b/.test(text)
      || /\b(?:fainting|passed out|unresponsive|unconscious)\b/.test(text)) {
      return "This may be an emergency. Contact your local emergency services now or go to the nearest emergency department. Don't wait for an online response. I can't assess symptoms or determine how serious they are.";
    }

    if (/\b(?:cough(?:ing)? up|spitting up|blood in (?:my )?sputum)\b/.test(text)) {
      return "Blood in sputum can have several causes and should be assessed promptly by a healthcare professional. If there is a large amount, it continues, or comes with trouble breathing, severe chest pain, or fainting, contact local emergency services. This guide can't assess the cause or severity.";
    }

    if (isAppointmentBookingQuestion(text)) {
      return "I can show sample appointment options, but this prototype is not connected to a clinic or doctor. You can preview a demo booking below; it will not reserve a real slot or contact anyone. For a real appointment, contact your clinic directly.";
    }

    if (/\b(?:latent|active)\s+(?:tb|tuberculosis)\b/.test(text)) {
      return "TB infection can be inactive (latent) or active disease. Latent TB infection usually causes no symptoms and is not contagious; active TB disease can cause illness and may spread when it affects the lungs or throat. Only a healthcare professional can determine which applies, using an evaluation and appropriate tests.";
    }

    if (/\b(?:spread|contagious|catch|transmit|airborne|infect(?:ion)?)\b/.test(text)) {
      return "TB germs can spread through the air from a person with active TB disease in the lungs or throat, especially during close or prolonged indoor contact. TB is not usually spread by sharing food, drink, or household items. A clinician or local public-health service can advise about a specific exposure.";
    }

    if (/\b(?:tests?|diagnos(?:is|e|tic|ed)?|screen(?:ing|ed)?|x[\s-]?ray|sputum|skin test|blood test)\b/.test(text)) {
      return "A clinician may use a TB blood test or skin test, a chest X-ray, and tests on sputum (mucus coughed up from the lungs). The exact evaluation depends on symptoms, exposure, and medical history. A blood or skin test alone cannot determine whether TB disease is active; discuss results with a healthcare professional.";
    }

    if (/\b(?:treat(?:ment|ed|ing)?|medication|medicine|antibiotic|cure|drug|therapy)\b/.test(text)) {
      return "TB is treatable, but the right medicines and duration depend on the type of TB and test results. Treatment should be prescribed and monitored by a healthcare professional. Don't start, stop, or share TB medicines based on this guide.";
    }

    if (/\b(?:expos(?:ed|ure)|contact|someone with tb|person with tb|household)\b/.test(text)) {
      return "If you've been around someone with active TB, contact a healthcare professional or local public-health service and tell them when and how you were exposed. They can advise whether testing is appropriate and when to do it; timing can depend on the exposure.";
    }

    if (/\b(?:symptoms?|signs?|cough|fever|night sweats?|weight loss|fatigue|tired|blood in sputum)\b/.test(text)) {
      return "Possible TB symptoms can include a persistent cough, chest pain, coughing up sputum or blood, fever, night sweats, weight loss, or fatigue. These symptoms can also have many other causes, and some people with TB infection have no symptoms. A healthcare professional can assess your situation and decide whether testing is needed.";
    }

    if (/\b(?:doctor|clinician|appointment|visit|prepare|questions for)\b/.test(text)) {
      return "For your visit, consider writing down when symptoms began, how they've changed, any TB exposure or travel, medicines you take, and questions you have. You could ask which tests are appropriate, when results will be ready, and what follow-up is needed. Share this information directly with your clinician.";
    }

    if (/\b(?:what is|define|meaning of|about)\b/.test(text) || /\b(?:tb|tuberculosis)\b/.test(text)) {
      return "Tuberculosis (TB) is an infectious disease caused by bacteria. It most often affects the lungs, but can affect other parts of the body. TB infection may be inactive (latent) or active disease. A healthcare professional can explain what this means for an individual and whether testing is needed.";
    }

    return "I can help with general questions about TB symptoms, how TB spreads, testing, treatment, exposure, or preparing for a clinician visit. I can't assess personal symptoms or replace medical care. If your question is about your own health, contact a qualified healthcare professional.";
  }

  function renderSafeMarkdown(text) {
    const lines = String(text || "").replace(/\r\n/g, "\n").split("\n");
    const out = [];
    let inList = false;
    const formatInline = (s) =>
      esc(s)
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/`([^`]+)`/g, "<code>$1</code>");

    for (const raw of lines) {
      const line = raw.trim();
      if (!line) {
        if (inList) { out.push("</ul>"); inList = false; }
        continue;
      }
      if (/^#{1,4}\s+/.test(line)) {
        if (inList) { out.push("</ul>"); inList = false; }
        out.push(`<h4>${formatInline(line.replace(/^#{1,4}\s+/, ""))}</h4>`);
      } else if (/^[-*]\s+/.test(line) || /^\d+\.\s+/.test(line)) {
        if (!inList) { out.push("<ul>"); inList = true; }
        const item = line.replace(/^([-*]|\d+\.)\s+/, "");
        out.push(`<li>${formatInline(item)}</li>`);
      } else {
        if (inList) { out.push("</ul>"); inList = false; }
        out.push(`<p>${formatInline(line)}</p>`);
      }
    }
    if (inList) out.push("</ul>");
    return out.join("");
  }

  function addPatientGuideMessage(label, message, className, includeBookingAction = false, asMarkdown = false, pdfScanId = null) {
    const log = document.getElementById("guide-chat-log");
    const bubble = document.createElement("div");
    bubble.className = className;
    const heading = document.createElement("span");
    heading.className = "guide-message-label";
    heading.textContent = label;
    bubble.appendChild(heading);

    if (asMarkdown) {
      const body = document.createElement("div");
      body.className = "guide-message-body";
      body.innerHTML = renderSafeMarkdown(message);
      bubble.appendChild(body);
    } else {
      const paragraph = document.createElement("p");
      paragraph.textContent = message;
      bubble.appendChild(paragraph);
    }

    if (includeBookingAction || pdfScanId) {
      const row = document.createElement("div");
      row.className = "form-actions guide-booking-action";
      if (pdfScanId) {
        const pdfBtn = document.createElement("button");
        pdfBtn.type = "button";
        pdfBtn.className = "btn btn-primary btn-sm";
        pdfBtn.textContent = `⬇ Download PDF Report (${pdfScanId})`;
        pdfBtn.addEventListener("click", () => downloadXrayPdfReport(pdfScanId, pdfBtn));
        row.appendChild(pdfBtn);
      }
      if (includeBookingAction) {
        const action = document.createElement("button");
        action.type = "button";
        action.className = "btn btn-outline btn-sm";
        action.textContent = "View demo appointment slots";
        action.addEventListener("click", openDemoBookingPanel);
        row.appendChild(action);
      }
      bubble.appendChild(row);
    }
    log.appendChild(bubble);
    log.scrollTop = log.scrollHeight;
    return bubble;
  }

  function openDemoBookingPanel() {
    const panel = document.getElementById("demo-booking-panel");
    panel.hidden = false;
    panel.scrollIntoView({ behavior: "smooth", block: "start" });
    document.getElementById("demo-provider-select").focus({ preventScroll: true });
  }

  function refreshGuideScanSelector(preferredId = null) {
    const sel = document.getElementById("guide-scan-select");
    if (!sel) return;
    const prev = preferredId || sel.value || state.latestXray?.id || "";
    sel.innerHTML = `<option value="">No scan attached — General TB Q&amp;A</option>`;
    state.xrays.forEach((x) => {
      const opt = document.createElement("option");
      opt.value = x.id;
      opt.textContent = `${x.id} · ${x.case_label} (${x.combined_score_percent}% · ${x.status_label})`;
      sel.appendChild(opt);
    });
    if (prev && state.xrays.some((x) => x.id === prev)) {
      sel.value = prev;
    } else if (state.xrays.length > 0) {
      sel.value = state.xrays[0].id;
    }
    const footerDesc = document.getElementById("guide-pdf-footer-desc");
    if (footerDesc) {
      const selected = state.xrays.find((x) => x.id === sel.value);
      footerDesc.textContent = selected
        ? `Ready to export ${selected.id} (${selected.case_label}) as a complete PDF with your X-ray, heatmap, metrics, doctor notes, and Gemini AI report.`
        : "Upload a chest X-ray first to export a complete PDF report with your X-ray, heatmap, metrics, and Gemini AI explanation.";
    }
  }

  async function refreshGuideStatus() {
    const badge = document.getElementById("guide-ai-badge");
    if (!badge) return;
    try {
      const st = await api("/api/guide/status");
      badge.textContent = st.configured ? `Gemini AI · ${st.model}` : "Local Fallback (No API Key)";
      badge.classList.toggle("pill-muted", !st.configured);
    } catch {
      badge.textContent = "Gemini AI";
    }
  }

  async function askPatientGuide(question) {
    const cleanQuestion = question.trim();
    if (!cleanQuestion) return;
    addPatientGuideMessage("You", cleanQuestion, "guide-message is-user");

    const submitBtn = document.getElementById("patient-guide-submit");
    const scanId = document.getElementById("guide-scan-select")?.value || null;
    const thinkingBubble = addPatientGuideMessage(
      "PulmoFuzzy Gemini Guide",
      "Analyzing your question and X-ray context with Gemini AI...",
      "guide-message"
    );
    if (submitBtn) submitBtn.disabled = true;

    try {
      const res = await api("/api/guide/ask", {
        method: "POST",
        json: {
          question: cleanQuestion,
          submission_id: scanId || null,
          previous_interaction_id: state.guideInteractionId,
          include_images: Boolean(scanId),
        },
      });
      state.guideInteractionId = res.interaction_id || state.guideInteractionId;
      thinkingBubble.remove();
      const label = res.attached_scan_id
        ? `PulmoFuzzy Gemini Guide (${res.attached_scan_id})`
        : "PulmoFuzzy Gemini Guide";
      addPatientGuideMessage(
        label,
        res.answer,
        "guide-message",
        isAppointmentBookingQuestion(cleanQuestion),
        true,
        res.attached_scan_id || scanId || null
      );
    } catch (err) {
      thinkingBubble.remove();
      addPatientGuideMessage(
        "Patient Guide (Fallback)",
        `${getPatientGuideAnswer(cleanQuestion)}\n\n*(Note: Live Gemini request failed: ${err.message})*`,
        "guide-message",
        isAppointmentBookingQuestion(cleanQuestion),
        true
      );
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  }

  async function generateGeminiXrayReport(submissionId = null) {
    const sel = document.getElementById("guide-scan-select");
    const targetId = submissionId || sel?.value || state.latestXray?.id || "";
    if (!targetId) {
      showToast("Upload a chest X-ray first to generate a Gemini scan report.", "info");
      navigateTo("xray");
      return;
    }
    const btn = document.getElementById("generate-xray-report-btn");
    const panel = document.getElementById("guide-report-panel");
    const body = document.getElementById("guide-report-body");
    const meta = document.getElementById("guide-report-meta");
    if (btn) btn.disabled = true;
    panel.hidden = false;
    meta.textContent = `Analyzing ${targetId} with Gemini multimodal AI...`;
    body.innerHTML = `<p class="muted-text">Inspecting original radiograph, processed lung-ROI heatmap, and computed telemetry...</p>`;

    try {
      const res = await api("/api/guide/xray-report", {
        method: "POST",
        json: { submission_id: targetId },
      });
      state.guideInteractionId = res.interaction_id || state.guideInteractionId;
      state.lastGuideReport = res;
      document.getElementById("guide-report-title").textContent =
        `AI Chest X-Ray Report · ${res.submission_id} (${res.case_label})`;
      meta.textContent = `Model: ${res.model} · Score: ${res.score_percent}% (${res.class_label}) · Images analyzed: ${res.images_attached}`;
      body.innerHTML = renderSafeMarkdown(res.report);
      addPatientGuideMessage(
        `Gemini Report Ready (${res.submission_id})`,
        `Generated full X-ray scan report for **${res.case_label}** (${res.score_percent}%). Ask any follow-up questions below!`,
        "guide-message",
        false,
        true,
        res.submission_id
      );
      showToast(`Generated Gemini X-ray report for ${res.submission_id}`, "success");
    } catch (err) {
      meta.textContent = "Could not generate report";
      body.innerHTML = `<div class="form-error">${esc(err.message)}</div>`;
      showToast(err.message, "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  // ---------- Data Loading ----------
  async function refreshAllWorkspaceData() {
    try {
      const [sysData, histData, sampleData, xrayData] = await Promise.all([
        api("/api/system/status"),
        api("/api/history"),
        api("/api/samples"),
        api("/api/xray/submissions"),
      ]);
      state.system = sysData;
      state.history = histData.items || [];
      state.presets = sampleData.presets || [];
      state.xrays = xrayData.items || [];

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
      refreshGuideScanSelector();
      refreshGuideStatus();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function renderSystemBadges() {
    if (!state.system) return;
    const pill = document.getElementById("engine-status-pill");
    const text = document.getElementById("engine-status-text");
    const isDemo = state.system.engine_mode !== "random_forest";
    pill.classList.toggle("is-demo", isDemo);
    text.textContent = isDemo ? "Fuzzy Demo Engine" : "Random Forest + SHAP";
    document.getElementById("nav-history-count").textContent = String(state.history.length);
    document.getElementById("nav-xray-count").textContent = String(state.xrays.length);
    const pendingCount = state.xrays.filter((x) => x.status === "pending_review").length;
    const pendingBadge = document.getElementById("nav-pending-count");
    if (pendingBadge) pendingBadge.textContent = String(pendingCount);
  }

  // ---------- Overview Dashboard (HomeCare-Inspired Patient & Doctor Views) ----------
  function renderSmoothAreaChart(pointsData, opts = {}) {
    const w = opts.width || 360;
    const h = opts.height || 150;
    const padL = 32;
    const padR = 14;
    const padT = 16;
    const padB = 26;
    const plotW = w - padL - padR;
    const plotH = h - padT - padB;
    const stroke = opts.stroke || "#14468a";
    const gradId = opts.gradId || `hc-grad-${Math.random().toString(36).slice(2, 8)}`;
    const maxVal = opts.maxVal || 100;

    if (!pointsData.length) {
      return `<div class="empty-state" style="padding:1rem;"><p class="muted-text small-text">${esc(opts.emptyText || "No data points yet.")}</p></div>`;
    }

    const pts = pointsData.map((d, idx) => {
      const x = pointsData.length === 1 ? padL + plotW / 2 : padL + (idx / (pointsData.length - 1)) * plotW;
      const clamped = Math.max(0, Math.min(maxVal, Number(d.value) || 0));
      const y = padT + plotH - (clamped / maxVal) * plotH;
      return { x, y, label: d.label || "", val: clamped };
    });

    let linePath = `M ${pts[0].x.toFixed(1)} ${pts[0].y.toFixed(1)}`;
    for (let i = 1; i < pts.length; i += 1) {
      const prev = pts[i - 1];
      const curr = pts[i];
      const cx = ((prev.x + curr.x) / 2).toFixed(1);
      linePath += ` C ${cx} ${prev.y.toFixed(1)}, ${cx} ${curr.y.toFixed(1)}, ${curr.x.toFixed(1)} ${curr.y.toFixed(1)}`;
    }
    const areaPath = `${linePath} L ${pts[pts.length - 1].x.toFixed(1)} ${(padT + plotH).toFixed(1)} L ${pts[0].x.toFixed(1)} ${(padT + plotH).toFixed(1)} Z`;
    const thresholdY = (padT + plotH - 0.5 * plotH).toFixed(1);

    return `
      <svg viewBox="0 0 ${w} ${h}" width="100%" role="img" aria-label="${esc(opts.ariaLabel || "Trend chart")}">
        <defs>
          <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${stroke}" stop-opacity="0.28" />
            <stop offset="100%" stop-color="${stroke}" stop-opacity="0.02" />
          </linearGradient>
        </defs>
        ${[0.25, 0.5, 0.75, 1].map((frac) => {
          const gy = (padT + plotH - frac * plotH).toFixed(1);
          return `<line x1="${padL}" y1="${gy}" x2="${w - padR}" y2="${gy}" stroke="var(--border-subtle)" stroke-dasharray="3,4" opacity="0.7" />`;
        }).join("")}
        ${opts.showCutoff ? `<line x1="${padL}" y1="${thresholdY}" x2="${w - padR}" y2="${thresholdY}" stroke="#ef4444" stroke-dasharray="4,4" opacity="0.55" />` : ""}
        <text x="4" y="${padT + 4}" font-size="9.5" fill="var(--text-muted)">${maxVal}${opts.unit || "%"}</text>
        <text x="4" y="${Number(thresholdY) + 3}" font-size="9.5" fill="var(--text-muted)">${Math.round(maxVal / 2)}${opts.unit || "%"}</text>
        <text x="8" y="${padT + plotH + 3}" font-size="9.5" fill="var(--text-muted)">0${opts.unit || "%"}</text>
        ${pts.length > 1 ? `<path d="${areaPath}" fill="url(#${gradId})" />` : ""}
        ${pts.length > 1 ? `<path d="${linePath}" fill="none" stroke="${stroke}" stroke-width="2.4" stroke-linecap="round" />` : ""}
        ${pts.map((p) => `
          <g>
            <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4" fill="${stroke}" stroke="var(--bg-surface)" stroke-width="1.8">
              <title>${esc(p.label)}: ${p.val}${opts.unit || "%"}</title>
            </circle>
            <text x="${p.x.toFixed(1)}" y="${h - 7}" text-anchor="middle" font-size="9.5" fill="var(--text-muted)">${esc(p.label)}</text>
          </g>
        `).join("")}
      </svg>
    `;
  }

  function renderDualVitalsHTML(seriesA, seriesB) {
    const miniCurve = (vals, color, gid) => {
      const safe = vals.length >= 2 ? vals : [vals[0] ?? 22, vals[0] ?? 22];
      const maxV = Math.max(100, ...safe);
      const pts = safe.map((v, i) => {
        const x = 4 + (i / (safe.length - 1)) * 172;
        const y = 34 - (Math.max(0, Math.min(maxV, v)) / maxV) * 28;
        return { x, y };
      });
      let d = `M ${pts[0].x.toFixed(1)} ${pts[0].y.toFixed(1)}`;
      for (let i = 1; i < pts.length; i += 1) {
        const cx = ((pts[i - 1].x + pts[i].x) / 2).toFixed(1);
        d += ` C ${cx} ${pts[i - 1].y.toFixed(1)}, ${cx} ${pts[i].y.toFixed(1)}, ${pts[i].x.toFixed(1)} ${pts[i].y.toFixed(1)}`;
      }
      const area = `${d} L ${pts[pts.length - 1].x.toFixed(1)} 38 L ${pts[0].x.toFixed(1)} 38 Z`;
      return `
        <svg viewBox="0 0 180 40" width="100%" height="36" aria-hidden="true">
          <defs>
            <linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="${color}" stop-opacity="0.26" />
              <stop offset="100%" stop-color="${color}" stop-opacity="0.02" />
            </linearGradient>
          </defs>
          <path d="${area}" fill="url(#${gid})" />
          <path d="${d}" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round" />
        </svg>
      `;
    };

    return `
      <div class="hc-vital-mini">
        <div class="hc-vital-mini-top">
          <span>${esc(seriesA.label)}</span>
          <strong>${esc(seriesA.display)}</strong>
        </div>
        ${miniCurve(seriesA.values, "#e11d48", "vital-grad-a")}
      </div>
      <div class="hc-vital-mini">
        <div class="hc-vital-mini-top">
          <span>${esc(seriesB.label)}</span>
          <strong>${esc(seriesB.display)}</strong>
        </div>
        ${miniCurve(seriesB.values, "#14468a", "vital-grad-b")}
      </div>
    `;
  }

  function renderWeekStrip(containerId) {
    const el = document.getElementById(containerId);
    if (!el) return;
    const now = new Date();
    const dayIdx = now.getDay();
    const mondayOffset = dayIdx === 0 ? -6 : 1 - dayIdx;
    const labels = ["Mon", "Tue", "Wed", "Thu", "Fri"];
    el.innerHTML = labels.map((lbl, idx) => {
      const d = new Date(now);
      d.setDate(now.getDate() + mondayOffset + idx);
      const isToday = d.toDateString() === now.toDateString();
      return `
        <div class="hc-day-box ${isToday ? "is-today" : ""}">
          <span>${lbl}</span>
          <strong>${d.getDate()}</strong>
        </div>
      `;
    }).join("");
  }

  function renderOverview() {
    if (!state.system) return;
    const stats = state.system.user_stats || {};
    const isDoctor = state.user?.account_type === "doctor";
    const pending = state.xrays.filter((x) => x.status === "pending_review").length;
    const followUp = state.xrays.filter((x) => x.status === "follow_up").length;
    const reviewed = state.xrays.filter((x) => x.status === "follow_up" || x.status === "cleared").length;
    const initials = (state.user?.full_name || "U")
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((s) => s[0].toUpperCase())
      .join("") || "U";
    const firstName = (state.user?.full_name || "Patient").replace(/^Dr\.\s*/i, "").split(/\s+/)[0] || "Patient";

    if (!isDoctor) {
      const ptNameEl = document.getElementById("pt-hc-name");
      if (ptNameEl) ptNameEl.textContent = state.user?.full_name || "Patient";
      const ptLocEl = document.getElementById("pt-hc-location");
      if (ptLocEl) ptLocEl.textContent = state.user?.department || "Patient Care Portal";
      const ptAvEl = document.getElementById("pt-hc-avatar");
      if (ptAvEl) ptAvEl.textContent = initials;
      const ptBellDot = document.getElementById("pt-bell-dot");
      if (ptBellDot) ptBellDot.hidden = pending === 0 && followUp === 0;

      document.getElementById("patient-welcome-title").textContent = `Hello, ${firstName}!`;

      const latest = state.xrays[0] || null;
      const m = latest?.image_metrics || {};
      document.getElementById("pt-float-score").textContent = latest ? `${latest.combined_score_percent}%` : "Ready";
      document.getElementById("pt-float-sub").textContent = latest
        ? `${latest.class_label} · ${latest.status_label}`
        : "Upload chest X-ray to track";
      document.getElementById("pt-zone-opacity").textContent = latest
        ? `${Number(m.upper_zone_opacity || 0).toFixed(2)} idx`
        : `${state.xrays.length} / 0`;
      document.getElementById("pt-zone-asym").textContent = latest
        ? Number(m.bilateral_asymmetry || 0).toFixed(3)
        : "No scan";
      document.getElementById("pt-zone-reviewed").textContent = `${reviewed} / ${state.xrays.length}`;

      // Trend chart (X-rays first, fallback to symptom history)
      const trendItems = (state.xrays.length ? state.xrays : state.history).slice(0, 8).reverse();
      document.getElementById("pt-trend-chart").innerHTML = renderSmoothAreaChart(
        trendItems.map((it) => ({
          label: (it.id || "").slice(-4),
          value: it.combined_score_percent ?? it.score_percent ?? 0,
        })),
        {
          stroke: "#14468a",
          gradId: "pt-trend-grad",
          showCutoff: true,
          emptyText: "Upload an X-ray or run a symptom check to see your trend.",
        }
      );

      // Dual Lung Zone Vitals
      const xChron = [...state.xrays].slice(0, 8).reverse();
      const opVals = xChron.map((x) => Math.round(Number(x.image_metrics?.upper_zone_opacity || 0) * 100));
      const asymVals = xChron.map((x) => Math.round(Number(x.image_metrics?.bilateral_asymmetry || 0) * 200));
      document.getElementById("pt-vitals-chart").innerHTML = renderDualVitalsHTML(
        {
          label: "Upper-Zone Opacity",
          display: latest ? `${Math.round(Number(m.upper_zone_opacity || 0) * 100)}%` : "—",
          values: opVals.length ? opVals : [28, 34, 30, 36],
        },
        {
          label: "Bilateral Asymmetry",
          display: latest ? Number(m.bilateral_asymmetry || 0).toFixed(3) : "—",
          values: asymVals.length ? asymVals : [14, 18, 15, 16],
        }
      );

      // Patient Pill List (My X-Ray Scans with active blue pill)
      const pillList = document.getElementById("pt-pill-list");
      if (!state.xrays.length) {
        pillList.innerHTML = `<p class="muted-text small-text" style="margin:0.35rem 0;">No chest X-rays uploaded yet. Click <strong>+ Upload</strong> to start.</p>`;
      } else {
        pillList.innerHTML = state.xrays.slice(0, 4).map((x, idx) => `
          <button type="button" class="hc-pill-row ${idx === 0 ? "is-featured" : ""}" data-id="${esc(x.id)}">
            <span class="hc-pill-icon" aria-hidden="true">🩻</span>
            <span class="hc-pill-meta">
              <strong>${esc(x.case_label)}</strong>
              <small>${esc(x.id)} · ${esc(x.status_label)}</small>
            </span>
            <span class="hc-pill-right">${esc(x.combined_score_percent)}%</span>
          </button>
        `).join("");
        pillList.querySelectorAll(".hc-pill-row").forEach((btn) => {
          btn.addEventListener("click", () => {
            const found = state.xrays.find((x) => x.id === btn.dataset.id);
            if (found) {
              state.latestXray = found;
              openXrayModal(found);
            }
          });
        });
      }

      // Latest Doctor Feedback summary
      const fbWrap = document.getElementById("patient-latest-feedback");
      if (!latest) {
        fbWrap.innerHTML = `<span class="muted-text">No doctor feedback yet. Your uploaded scans appear automatically for clinician review.</span>`;
      } else if (latest.doctor_review) {
        const rev = latest.doctor_review;
        fbWrap.innerHTML = `<strong>${esc(rev.reviewed_by_name)} (${esc(rev.status_label)}):</strong> ${esc(rev.recommendation || rev.clinical_notes || "Clinical review completed.")}`;
      } else {
        fbWrap.innerHTML = `<strong>${esc(latest.id)}:</strong> ${esc(latest.status_label)} (${esc(latest.combined_score_percent)}% pattern score).`;
      }

      // Week strip & Care Track schedule cards
      renderWeekStrip("pt-week-strip");
      const schedEl = document.getElementById("pt-schedule-list");
      const symCount = stats.total_screenings ?? state.history.length;
      schedEl.innerHTML = `
        <div class="hc-schedule-row">
          <div class="hc-sched-avatar">DR</div>
          <div class="hc-sched-info">
            <strong>${latest?.doctor_review ? esc(latest.doctor_review.reviewed_by_name) : "Pulmonary Review Queue"}</strong>
            <small>${latest ? `${esc(latest.case_label)} · ${esc(formatTime(latest.timestamp))}` : "Awaiting chest radiograph upload"}</small>
          </div>
          <span class="badge ${latest ? statusBadgeClass(latest.status) : "badge-info"}">${latest ? esc(latest.status_label) : "Ready"}</span>
        </div>
        <div class="hc-schedule-row">
          <div class="hc-sched-avatar">AI</div>
          <div class="hc-sched-info">
            <strong>Gemini Multimodal Scan Report (PDF)</strong>
            <small>${latest ? `Includes X-ray, heatmap & AI narrative for ${esc(latest.id)}` : "Upload a scan to unlock full PDF report"}</small>
          </div>
          <button type="button" id="pt-sched-pdf-btn" class="btn btn-primary btn-sm" ${latest ? "" : "disabled"}>⬇ PDF</button>
        </div>
        <div class="hc-schedule-row">
          <div class="hc-sched-avatar">SX</div>
          <div class="hc-sched-info">
            <strong>Symptom Self-Assessments</strong>
            <small>${symCount} saved symptom profile check${symCount === 1 ? "" : "s"}</small>
          </div>
          <button type="button" class="btn btn-outline btn-sm" data-nav="screening">Check</button>
        </div>
      `;
      const ptSchedPdfBtn = document.getElementById("pt-sched-pdf-btn");
      if (ptSchedPdfBtn && latest) {
        ptSchedPdfBtn.addEventListener("click", () => downloadXrayPdfReport(latest.id, ptSchedPdfBtn));
      }
      schedEl.querySelectorAll("[data-nav]").forEach((btn) => {
        btn.addEventListener("click", () => navigateTo(btn.dataset.nav));
      });
      return;
    }

    // ---------- Doctor Overview ----------
    const docNameEl = document.getElementById("doc-hc-name");
    if (docNameEl) docNameEl.textContent = state.user?.full_name || "Doctor";
    const docDeptEl = document.getElementById("doc-hc-dept");
    if (docDeptEl) docDeptEl.textContent = state.user?.department || "Doctor Workbench";
    const docAvEl = document.getElementById("doc-hc-avatar");
    if (docAvEl) docAvEl.textContent = initials;
    const docBellDot = document.getElementById("doc-bell-dot");
    if (docBellDot) docBellDot.hidden = pending === 0;

    document.getElementById("doctor-welcome-title").textContent = `Hello, ${state.user?.full_name || "Doctor"}!`;
    document.getElementById("doc-float-pending").textContent = `${pending} pending`;
    document.getElementById("doc-float-sub").textContent = `${followUp} follow-up · ${reviewed} reviewed total`;

    document.getElementById("kpi-total").textContent = String(stats.total_screenings ?? state.history.length);
    const tbCount = state.history.filter((h) => h.prediction === 1).length;
    document.getElementById("kpi-flagged").textContent = `${tbCount} TB-labelled`;

    const isRF = state.system.engine_mode === "random_forest";
    document.getElementById("kpi-engine").textContent = isRF ? "Random Forest" : "Fuzzy Demo";
    document.getElementById("kpi-engine-sub").textContent = isRF
      ? "Trained RF artifact + 25 fuzzy & imaging features active."
      : "Interactive fuzzy rule mode + radiograph heatmap pipeline active.";

    document.getElementById("kpi-xray-total").textContent = `${pending} / ${state.xrays.length}`;
    document.getElementById("kpi-xray-sub").textContent = `${pending} pending · ${reviewed} reviewed`;
    document.getElementById("doc-kpi-followup").textContent = String(followUp);

    // Doctor Dual Vitals Sparklines
    const xDocChron = [...state.xrays].slice(0, 8).reverse();
    const docScores = xDocChron.map((x) => Number(x.combined_score_percent || 0));
    const docAsyms = xDocChron.map((x) => Math.round(Number(x.image_metrics?.bilateral_asymmetry || 0) * 200));
    const avgScore = docScores.length ? (docScores.reduce((a, b) => a + b, 0) / docScores.length).toFixed(1) : "—";
    const revPct = state.xrays.length ? Math.round((reviewed / state.xrays.length) * 100) : 0;
    document.getElementById("doc-vitals-chart").innerHTML = renderDualVitalsHTML(
      {
        label: "Mean X-Ray TB Score",
        display: avgScore === "—" ? "—" : `${avgScore}%`,
        values: docScores.length ? docScores : [28, 42, 35, 51],
      },
      {
        label: "Queue Review Rate",
        display: `${revPct}%`,
        values: docAsyms.length ? docAsyms : [20, 38, 45, 62],
      }
    );

    // Doctor Priority Pill List
    const docPillList = document.getElementById("doc-pill-list");
    if (!state.xrays.length) {
      docPillList.innerHTML = `<p class="muted-text small-text" style="margin:0.35rem 0;">No patient X-rays uploaded yet.</p>`;
    } else {
      const sortedPills = [...state.xrays].sort((a, b) => {
        if (a.status === "pending_review" && b.status !== "pending_review") return -1;
        if (b.status === "pending_review" && a.status !== "pending_review") return 1;
        return Number(b.combined_score_percent || 0) - Number(a.combined_score_percent || 0);
      });
      docPillList.innerHTML = sortedPills.slice(0, 4).map((x, idx) => `
        <button type="button" class="hc-pill-row ${idx === 0 ? "is-featured" : ""}" data-id="${esc(x.id)}">
          <span class="hc-pill-icon" aria-hidden="true">🩺</span>
          <span class="hc-pill-meta">
            <strong>${esc(x.patient_name)} · ${esc(x.case_label)}</strong>
            <small>${esc(x.id)} · ${esc(x.status_label)}</small>
          </span>
          <span class="hc-pill-right">${esc(x.combined_score_percent)}%</span>
        </button>
      `).join("");
      docPillList.querySelectorAll(".hc-pill-row").forEach((btn) => {
        btn.addEventListener("click", () => {
          const found = state.xrays.find((x) => x.id === btn.dataset.id);
          if (found) {
            state.activeDoctorCase = found;
            navigateTo("doctor-queue");
          }
        });
      });
    }

    // Doctor Week Strip & Schedule Queue Cards
    renderWeekStrip("doc-week-strip");
    const docQueueWrap = document.getElementById("doctor-overview-queue");
    const queueItems = state.xrays.slice(0, 3);
    if (!queueItems.length) {
      docQueueWrap.innerHTML = `<p class="muted-text small-text">No patient X-rays uploaded yet.</p>`;
    } else {
      docQueueWrap.innerHTML = queueItems.map((x) => {
        const ptInit = (x.patient_name || "P").split(/\s+/).filter(Boolean).slice(0, 2).map((s) => s[0].toUpperCase()).join("") || "P";
        return `
          <div class="hc-schedule-row">
            <div class="hc-sched-avatar">${esc(ptInit)}</div>
            <div class="hc-sched-info">
              <strong>${esc(x.patient_name)} · ${esc(x.case_label)}</strong>
              <small>${esc(formatTime(x.timestamp))} · ${esc(x.combined_score_percent)}% TB pattern</small>
            </div>
            <button type="button" class="btn btn-primary btn-sm doc-ov-inspect" data-id="${esc(x.id)}">Review</button>
          </div>
        `;
      }).join("");
      docQueueWrap.querySelectorAll(".doc-ov-inspect").forEach((btn) => {
        btn.addEventListener("click", () => {
          const found = state.xrays.find((x) => x.id === btn.dataset.id);
          if (found) {
            state.activeDoctorCase = found;
            navigateTo("doctor-queue");
          }
        });
      });
    }

    renderOverviewChart();
    renderOverviewRecentTable();
  }

  function renderOverviewChart() {
    const wrap = document.getElementById("overview-chart-wrap");
    const items = (state.xrays.length ? state.xrays : state.history).slice(0, 8).reverse();
    wrap.innerHTML = renderSmoothAreaChart(
      items.map((it) => ({
        label: (it.id || "").slice(-4),
        value: it.combined_score_percent ?? it.score_percent ?? 0,
      })),
      {
        stroke: "#4f46e5",
        gradId: "doc-trend-grad",
        showCutoff: true,
        emptyText: "No screenings or X-rays yet.",
      }
    );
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
    const stroke = isTB ? "#f59e0b" : "#10b981";
    return `
      <svg viewBox="0 0 160 160" width="168" height="168" role="img" aria-label="Model score ${percent}%">
        <circle cx="80" cy="80" r="${r}" fill="none" stroke="var(--bg-subtle)" stroke-width="14" />
        <circle cx="80" cy="80" r="${r}" fill="none" stroke="${stroke}" stroke-width="14"
          stroke-linecap="round" stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${offset.toFixed(1)}"
          transform="rotate(-90 80 80)" />
        <text x="80" y="76" text-anchor="middle" font-size="26" font-weight="800" fill="var(--text-primary)">${percent}%</text>
        <text x="80" y="98" text-anchor="middle" font-size="11" fill="var(--text-muted)">Pattern Score</text>
      </svg>
    `;
  }

  function renderResultsPage() {
    const xrayListWrap = document.getElementById("results-xray-reports-list");
    if (xrayListWrap) {
      if (!state.xrays.length) {
        xrayListWrap.innerHTML = `<p class="muted-text small-text" style="margin:0.25rem 0;">No chest X-ray scans uploaded yet. Upload an X-ray to generate and download your PDF report.</p>`;
      } else {
        xrayListWrap.innerHTML = `
          <table>
            <thead>
              <tr><th>Scan ID</th><th>Case Label</th><th>TB Pattern %</th><th>Status</th><th>Report Actions</th></tr>
            </thead>
            <tbody>
              ${state.xrays.map((x) => `
                <tr>
                  <td><code>${esc(x.id)}</code></td>
                  <td><strong>${esc(x.case_label)}</strong><br><small class="muted-text">${esc(formatTime(x.timestamp))}</small></td>
                  <td><strong>${esc(x.combined_score_percent)}%</strong><br><small class="muted-text">${esc(x.class_label)}</small></td>
                  <td><span class="badge ${statusBadgeClass(x.status)}">${esc(x.status_label)}</span></td>
                  <td>
                    <div class="toolbar-row">
                      <button type="button" class="btn btn-primary btn-sm res-xray-pdf-btn" data-id="${esc(x.id)}">⬇ Download PDF</button>
                      <button type="button" class="btn btn-outline btn-sm res-xray-ai-btn" data-id="${esc(x.id)}">✦ AI Report</button>
                    </div>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        `;
        xrayListWrap.querySelectorAll(".res-xray-pdf-btn").forEach((btn) => {
          btn.addEventListener("click", () => downloadXrayPdfReport(btn.dataset.id, btn));
        });
        xrayListWrap.querySelectorAll(".res-xray-ai-btn").forEach((btn) => {
          btn.addEventListener("click", () => {
            refreshGuideScanSelector(btn.dataset.id);
            navigateTo("patient-guide");
            generateGeminiXrayReport(btn.dataset.id);
          });
        });
      }
    }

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
      rec.engine_mode === "random_forest" ? "Random Forest + SHAP" : "Fuzzy Research Demo";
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

  async function downloadScreeningPdfReport(recordId, triggerBtn = null) {
    if (!recordId) return;
    const prevLabel = triggerBtn ? triggerBtn.textContent : "";
    if (triggerBtn) {
      triggerBtn.disabled = true;
      triggerBtn.textContent = "Generating PDF...";
    }
    try {
      const headers = new Headers();
      if (state.token) {
        headers.set("Authorization", `Bearer ${state.token}`);
      }
      const resp = await fetch(`/api/history/${encodeURIComponent(recordId)}/report.pdf`, { headers });
      if (!resp.ok) {
        const errText = await resp.text();
        throw new Error(errText || `PDF download failed (${resp.status})`);
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `PulmoFuzzy_${recordId}_Report.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showToast(`Downloaded PDF report for ${recordId}`, "success");
    } catch (err) {
      showToast(err.message || "Could not generate PDF report.", "error");
    } finally {
      if (triggerBtn) {
        triggerBtn.disabled = false;
        triggerBtn.textContent = prevLabel;
      }
    }
  }

  async function downloadXrayPdfReport(submissionId, triggerBtn = null) {
    if (!submissionId) {
      showToast("Upload or select a chest X-ray first to download its PDF report.", "info");
      return;
    }
    const prevLabel = triggerBtn ? triggerBtn.textContent : "";
    if (triggerBtn) {
      triggerBtn.disabled = true;
      triggerBtn.textContent = "Generating PDF...";
    }
    try {
      const headers = new Headers();
      if (state.token) {
        headers.set("Authorization", `Bearer ${state.token}`);
      }
      const resp = await fetch(
        `/api/xray/submissions/${encodeURIComponent(submissionId)}/report.pdf?generate_ai=true`,
        { headers }
      );
      if (!resp.ok) {
        const errText = await resp.text();
        throw new Error(errText || `PDF download failed (${resp.status})`);
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `PulmoFuzzy_${submissionId}_Report.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showToast(`Downloaded PDF report for ${submissionId}`, "success");
    } catch (err) {
      showToast(err.message || "Could not generate PDF report.", "error");
    } finally {
      if (triggerBtn) {
        triggerBtn.disabled = false;
        triggerBtn.textContent = prevLabel;
      }
    }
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
          <div class="empty-icon" aria-hidden="true">🩻</div>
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
        <button type="button" id="xray-ask-gemini-btn" class="btn btn-primary btn-sm">✦ Generate Gemini AI Scan Report →</button>
        <button type="button" id="xray-download-pdf-btn" class="btn btn-outline btn-sm">⬇ Download Full Report (PDF)</button>
      </div>
    `;
    const askBtn = document.getElementById("xray-ask-gemini-btn");
    if (askBtn) {
      askBtn.addEventListener("click", () => {
        refreshGuideScanSelector(sub.id);
        navigateTo("patient-guide");
        generateGeminiXrayReport(sub.id);
      });
    }
    const pdfBtn = document.getElementById("xray-download-pdf-btn");
    if (pdfBtn) {
      pdfBtn.addEventListener("click", () => downloadXrayPdfReport(sub.id, pdfBtn));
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
                  <button type="button" class="btn btn-primary btn-sm xray-pdf-row-btn" data-id="${esc(item.id)}">⬇ PDF</button>
                  <button type="button" class="btn btn-outline btn-sm xray-track-btn" data-id="${esc(item.id)}">Track</button>
                  <button type="button" class="btn btn-ghost btn-sm xray-del-btn" data-id="${esc(item.id)}" aria-label="Delete ${esc(item.id)}">✕</button>
                </div>
              </td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;

    wrap.querySelectorAll(".xray-pdf-row-btn").forEach((btn) => {
      btn.addEventListener("click", () => downloadXrayPdfReport(btn.dataset.id, btn));
    });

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
      <div class="form-actions" style="margin:0.9rem 0;">
        <button type="button" id="modal-download-pdf-btn" class="btn btn-primary btn-sm">⬇ Download Full Report (PDF)</button>
      </div>
      <h3 style="margin-top:1rem;">Tracking Timeline</h3>
      <div class="audit-list">${timeline}</div>
    `;
    const modalPdfBtn = document.getElementById("modal-download-pdf-btn");
    if (modalPdfBtn) {
      modalPdfBtn.addEventListener("click", () => downloadXrayPdfReport(sub.id, modalPdfBtn));
    }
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
              <td><span class="muted-text small-text">${item.engine_mode === "random_forest" ? "Random Forest" : "Fuzzy Demo"}</span></td>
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
      metricsBody.innerHTML = `<p class="muted-text">No trained Random Forest metrics found yet. Upload a verified dataset with <code>tb_label</code> (0/1) and click <strong>Train Random Forest</strong> (requires scikit-learn &amp; joblib), or use the Fuzzy Demo Engine immediately.</p>`;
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
    document.getElementById("open-forgot-btn").addEventListener("click", () => {
      const curEmail = document.getElementById("login-email").value.trim();
      if (curEmail) document.getElementById("forgot-email").value = curEmail;
      document.getElementById("forgot-success").hidden = true;
      switchAuthTab("forgot");
    });
    document.getElementById("back-to-login-from-forgot").addEventListener("click", () => switchAuthTab("login"));
    document.getElementById("back-to-login-from-reset").addEventListener("click", () => switchAuthTab("login"));

    document.querySelectorAll("[data-login-portal]").forEach((btn) => {
      btn.addEventListener("click", () => setLoginPortal(btn.dataset.loginPortal));
    });
    document.querySelectorAll("[data-register-portal]").forEach((btn) => {
      btn.addEventListener("click", () => setRegisterPortal(btn.dataset.registerPortal));
    });
    document.querySelectorAll("[data-google-portal]").forEach((btn) => {
      btn.addEventListener("click", () => setGooglePortal(btn.dataset.googlePortal));
    });

    document.getElementById("auth-story-cta").addEventListener("click", () => {
      loginDemoPortal(state.loginPortal);
    });

    document.getElementById("open-terms-btn").addEventListener("click", (e) => {
      e.preventDefault();
      const dialog = document.getElementById("detail-modal");
      document.getElementById("modal-title").textContent = "Terms & Research Privacy Notice";
      document.getElementById("modal-body").innerHTML = `
        <ul class="clean-list">
          <li><strong>Educational &amp; Research Prototype:</strong> PulmoFuzzy AI is not a clinical diagnostic tool and cannot diagnose, rule out, or treat tuberculosis.</li>
          <li><strong>No Personal Identifiers:</strong> Avoid entering real patient names, national IDs, or medical record numbers in case labels or notes.</li>
          <li><strong>Doctor Review Queue:</strong> X-ray images uploaded from the Patient Portal are stored locally so an authorized Doctor account can inspect and annotate them.</li>
        </ul>
      `;
      dialog.showModal();
    });

    async function startGoogleSignIn(defaultPortal) {
      setGooglePortal(defaultPortal);
      try {
        const cfg = await api("/api/auth/google/config");
        if (cfg.oauth_configured) {
          window.location.href = `/api/auth/google/start?account_type=${encodeURIComponent(state.googlePortal)}`;
          return;
        }
      } catch {
        // fallback to consent modal
      }
      document.getElementById("google-error").hidden = true;
      document.getElementById("google-modal").showModal();
    }

    document.getElementById("google-login-btn").addEventListener("click", () => startGoogleSignIn(state.loginPortal));
    document.getElementById("google-register-btn").addEventListener("click", () => startGoogleSignIn(state.registerPortal));

    document.querySelectorAll(".google-account-row").forEach((btn) => {
      btn.addEventListener("click", () => {
        setGooglePortal(btn.dataset.gPortal);
        document.getElementById("google-email-input").value = btn.dataset.gEmail;
        document.getElementById("google-name-input").value = btn.dataset.gName;
      });
    });

    document.getElementById("google-consent-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("google-error");
      errBox.hidden = true;
      const btn = document.getElementById("google-allow-btn");
      btn.disabled = true;
      try {
        const res = await api("/api/auth/google", {
          method: "POST",
          json: {
            email: document.getElementById("google-email-input").value.trim(),
            full_name: document.getElementById("google-name-input").value.trim(),
            account_type: state.googlePortal || "user",
          },
        });
        document.getElementById("google-modal").close();
        showToast(`Signed in via Google as ${res.user.full_name}`, "success");
        enterApp(res.user, res.token);
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("forgot-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("forgot-error");
      const okBox = document.getElementById("forgot-success");
      errBox.hidden = true;
      okBox.hidden = true;
      const btn = document.getElementById("forgot-submit-btn");
      btn.disabled = true;
      try {
        const res = await api("/api/auth/forgot-password", {
          method: "POST",
          json: { email: document.getElementById("forgot-email").value.trim() },
        });
        okBox.innerHTML = `
          <div><strong>${esc(res.message)}</strong></div>
          <div class="small-text">Reset link: <code style="word-break:break-all;">${esc(res.reset_url)}</code></div>
          <button type="button" id="use-reset-link-btn" class="btn btn-primary btn-sm">Open Reset Password Form →</button>
        `;
        okBox.hidden = false;
        document.getElementById("use-reset-link-btn").addEventListener("click", () => {
          document.getElementById("reset-token-input").value = res.reset_token;
          switchAuthTab("reset");
        });
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("reset-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("reset-error");
      errBox.hidden = true;
      const btn = document.getElementById("reset-submit-btn");
      btn.disabled = true;
      try {
        const res = await api("/api/auth/reset-password", {
          method: "POST",
          json: {
            token: document.getElementById("reset-token-input").value.trim(),
            new_password: document.getElementById("reset-new-password").value,
          },
        });
        setLoginPortal(res.account_type || "user");
        document.getElementById("login-email").value = res.email;
        document.getElementById("login-password").value = "";
        e.target.reset();
        switchAuthTab("login");
        showToast("Password updated! Sign in with your new password.", "success");
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      } finally {
        btn.disabled = false;
      }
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
      if (!document.getElementById("login-terms-check").checked) {
        errBox.textContent = "Please agree to the Terms & Research Notice before signing in.";
        errBox.hidden = false;
        return;
      }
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
    document.getElementById("quick-new-screening-btn").addEventListener("click", () => {
      navigateTo(state.user?.account_type === "doctor" ? "doctor-queue" : "xray");
    });

    document.getElementById("patient-guide-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const input = document.getElementById("patient-guide-question");
      const question = input.value.trim();
      if (!question) return;
      askPatientGuide(question);
      input.value = "";
      input.focus();
    });
    document.querySelectorAll(".guide-prompt").forEach((btn) => {
      btn.addEventListener("click", () => askPatientGuide(btn.dataset.question));
    });
    document.getElementById("guide-scan-select").addEventListener("change", () => {
      state.guideInteractionId = null;
      refreshGuideScanSelector(document.getElementById("guide-scan-select").value || "");
    });
    document.getElementById("generate-xray-report-btn").addEventListener("click", () => generateGeminiXrayReport());
    document.getElementById("guide-report-close-btn").addEventListener("click", () => {
      document.getElementById("guide-report-panel").hidden = true;
    });
    document.getElementById("guide-report-print-btn").addEventListener("click", () => window.print());
    document.getElementById("guide-report-pdf-btn").addEventListener("click", (e) => {
      const targetId = state.lastGuideReport?.submission_id || document.getElementById("guide-scan-select")?.value || state.latestXray?.id;
      downloadXrayPdfReport(targetId, e.currentTarget);
    });
    document.getElementById("guide-bottom-pdf-btn").addEventListener("click", (e) => {
      const targetId = document.getElementById("guide-scan-select")?.value || state.lastGuideReport?.submission_id || state.latestXray?.id;
      downloadXrayPdfReport(targetId, e.currentTarget);
    });
    document.getElementById("doc-download-pdf-btn").addEventListener("click", (e) => {
      if (state.activeDoctorCase) {
        downloadXrayPdfReport(state.activeDoctorCase.id, e.currentTarget);
      }
    });
    document.getElementById("guide-report-download-btn").addEventListener("click", () => {
      if (!state.lastGuideReport) return;
      const r = state.lastGuideReport;
      downloadFile(`${r.submission_id}_gemini_report.md`, r.report, "text/markdown");
    });
    document.getElementById("show-demo-booking-btn").addEventListener("click", openDemoBookingPanel);
    document.getElementById("hide-demo-booking-btn").addEventListener("click", () => {
      document.getElementById("demo-booking-panel").hidden = true;
      document.getElementById("demo-booking-status").hidden = true;
    });
    document.getElementById("demo-booking-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const provider = document.getElementById("demo-provider-select").selectedOptions[0].textContent;
      const format = document.getElementById("demo-visit-select").selectedOptions[0].textContent;
      const slot = document.getElementById("demo-slot-select").selectedOptions[0].textContent;
      const status = document.getElementById("demo-booking-status");
      status.textContent = `Demo preview: ${provider}; ${format}; ${slot}. No real appointment was booked, no doctor was contacted, and nothing was sent or saved.`;
      status.hidden = false;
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
        showToast(`Screening ${res.result.id} complete (${res.result.score_percent}%)`, "success");
        navigateTo("results");
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById("export-pdf-btn").addEventListener("click", (e) => {
      if (!state.currentResult) return;
      downloadScreeningPdfReport(state.currentResult.id, e.currentTarget);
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
        refreshGuideScanSelector(res.submission.id);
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
    setLoginPortal("user");
    buildScreeningControls();
    wireEvents();
    loadDemoAccounts();

    const params = new URLSearchParams(window.location.search);
    const googleToken = params.get("google_token");
    const resetToken = params.get("reset_token");
    const authErr = params.get("auth_error");

    if (authErr) {
      showToast(authErr, "error");
    }
    if (googleToken) {
      state.token = googleToken;
      localStorage.setItem(TOKEN_KEY, googleToken);
      window.history.replaceState({}, document.title, "/");
    }
    if (resetToken) {
      clearSessionUI();
      document.getElementById("reset-token-input").value = resetToken;
      switchAuthTab("reset");
      window.history.replaceState({}, document.title, "/");
      return;
    }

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
