(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const LS = {
    mode: "thoth.mode",
    profile: "thoth.profile",
    histories: "thoth.histories.v2",
  };
  // Thoth preferences stored locally in the browser.
  const THEME_LS = {
    theme: "thoth.theme",
    showCompanion: "thoth.showCompanion",
    companionPrefix: "thoth.companion.",
  };
  const DEFAULT_THEME = "thoth";
  const THEMES = [
    { id: "thoth", name: "Thoth", badge: "Default",
      tagline: "Lapis, ivory and gold; ibis and scribe.",
      palette: ["#0B1B2E", "#D4AF5A", "#F5F0E4"] },
    { id: "high-speed", name: "High Speed",
      tagline: "Upgraded cockpit radar; phosphor green on charcoal.",
      palette: ["#070C0B", "#7CFF9B", "#DFE7E1"] },
    { id: "rust", name: "Rust",
      tagline: "Warm parchment, ink, rust and moss.",
      palette: ["#F6F0E3", "#9C4A2B", "#4A5D3F"] },
    { id: "high-speed-v2", name: "High Speed V2", badge: "Experimental",
      tagline: "Experimental cockpit layout.",
      palette: ["#070C0B", "#7CFF9B", "#F5B84A"] },
  ];
  const THEME_COLORS = {
    thoth: "#0B1B2E",
    "high-speed": "#070C0B",
    rust: "#F6F0E3",
    "high-speed-v2": "#070C0B",
  };
  const COMPANION_OPTIONS = {
    thoth: [
      { id: "scribe-ibis", name: "Scribe Ibis", short: "IB" },
      { id: "reed-papyrus", name: "Reed & Papyrus", short: "RP" },
    ],
    "high-speed": [
      { id: "blip", name: "Blip", short: "BL" },
      { id: "target-lock", name: "Target Lock", short: "TL" },
      { id: "missile", name: "Missile", short: "MS" },
    ],
    rust: [
      { id: "cinder-moth", name: "Cinder Moth", short: "CM" },
      { id: "granite-golem", name: "Granite Golem", short: "GG" },
      { id: "rusty-spider", name: "Rusty Spider Robot", short: "RS" },
    ],
  };
  const COMPANION_GROUPS = { "high-speed-v2": "high-speed" };
  const DEFAULT_COMPANIONS = { thoth: "scribe-ibis", "high-speed": "blip", rust: "cinder-moth" };
  const THOTH_ASCII = [
    "                        ..",
    "                    .++++++++.",
    "                   ++++::::++++",
    "                  +++        +++",
    "                 ++.          .++",
    "                ++.            .++",
    "               .+:              :+.",
    "               ++ +@@*           ++",
    "               +#@@@@@           ++",
    "             +#@@@@@@@#@@+       :+.",
    "            *@@@@@@#*+@@@@+      .+:",
    "           #@@@*+     +@@@@+     .+:",
    "          @@* .+:      +@@@@     :+.",
    "         ++    ++       *@@@@#@@@@#*",
    "               ++        @@@@@@@@@@@@#",
    "               :+:      @@@@@@@@@@@@@@*",
    "                ++     #@@@@@@@@@@@@@@+",
    "                 ++    #@@@@@@@@@@@@@*",
    "                 .++.   #@@@@@@@@@@#",
    "                   +++:.  +*#@@*+#@",
    "                    :++++++++#@  #@",
    "                       ::::  @#  *@",
  ].join("\n");

  const state = {
    profiles: [],
    profileId: null,
    mode: "chat",
    histories: { chat: [], one_shot: [] },
    models: [],
    status: null,
    streaming: null,
    seq: 1,
    elById: new Map(),
    editingId: null,
    searchResults: [],
    indexStatus: null,
    bookFiles: [],
    bookSelected: null,
    bookTemplates: [],
    bookTemplate: "rulebook",
    bookRecent: [],
    theme: DEFAULT_THEME,
    showCompanion: true,
    companions: { ...DEFAULT_COMPANIONS },
    skills: [],
    tools: [],
    modelSlots: {},
    modelSlotsLoaded: false,
    conversationIds: { chat: null, one_shot: null },
    pendingAppend: null,
    markdownFiles: [],
    appendTarget: "",
    providerWarnPending: false,
    profilesLoadError: false,
    toolsUnrestricted: false,
    storageWarned: false,
    profileSaving: false,
    skillImportBusy: false,
    skillSaveBusy: false,
    proposalBusy: new Set(),
    searchSeq: 0,
    sourceSeq: 0,
    librarySeq: 0,
    buildSeq: 0,
    logsText: "",
    logsFilename: "thoth-logs.txt",
  };
  const companion = {
    flashState: null,
    flashTimer: null,
    build: "idle",
    buildReadout: "idle",
    statusError: false,
  };

  const els = {
    statusWrap: $("status-wrap"),
    statusBtn: $("status-btn"),
    statusPopover: $("status-popover"),
    statusPopModel: $("status-pop-model"),
    statusPopAlias: $("status-pop-alias"),
    statusPopCtx: $("status-pop-ctx"),
    statusPopMem: $("status-pop-mem"),
    statusPopHealth: $("status-pop-health"),
    statusDot: $("status-dot"),
    statusText: $("status-text"),
    statusCompanionSlot: $("status-companion-slot"),
    profileSelect: $("profile-select"),
    profileRotary: $("profile-rotary"),
    profileDrums: $("profile-drums"),
    modeToggle: $("mode-toggle"),
    modeChat: $("mode-chat"),
    modePhys: $("mode-phys"),
    modeOneShot: $("mode-oneshot"),
    chat: $("chat"),
    chatFrame: $("chat-frame"),
    instVoice: $("inst-voice"),
    instVoiceValue: $("inst-voice-value"),
    instBuild: $("inst-build"),
    instBuildValue: $("inst-build-value"),
    input: $("input"),
    send: $("send"),
    stop: $("stop"),
    banner: $("banner"),
    modeHint: $("mode-hint"),
    modeHintText: $("mode-hint-text"),
    clearBtn: $("clear-btn"),
    voiceBtn: $("voice-btn"),
    voiceBtnState: $("voice-btn-state"),
    voiceModeSwitch: $("voice-mode-switch"),
    voiceModePtt: $("voice-mode-ptt"),
    voiceModeAuto: $("voice-mode-auto"),
    voiceBar: $("voice-bar"),
    voiceDot: $("voice-dot"),
    voiceStatus: $("voice-status"),
    pttBtn: $("ptt-btn"),
    brand: $("brand"),
    profilesBtn: $("profiles-btn"),
    searchBtn: $("search-btn"),
    buildBtn: $("build-btn"),
    panel: $("profiles-panel"),
    panelClose: $("panel-close"),
    panelError: $("panel-error"),
    editProfileSelect: $("edit-profile-select"),
    newProfile: $("new-profile"),
    deleteProfile: $("delete-profile"),
    pfName: $("pf-name"),
    pfDesc: $("pf-desc"),
    pfModel: $("pf-model"),
    pfTemp: $("pf-temp"),
    pfTopp: $("pf-topp"),
    pfMax: $("pf-max"),
    pfCtx: $("pf-ctx"),
    pfThink: $("pf-think"),
    pfPlanning: $("pf-planning"),
    pfPrompt: $("pf-prompt"),
    pfKind: $("pf-kind"),
    pfCardFields: $("pf-card-fields"),
    pfCardFile: $("pf-card-file"),
    pfExportCard: $("pf-export-card"),
    pfExportMd: $("pf-export-md"),
    pfSkills: $("pf-skills"),
    pfTools: $("pf-tools"),
    skillImportSource: $("skill-import-source"),
    skillImportBtn: $("skill-import-btn"),
    skillImportStatus: $("skill-import-status"),
    skName: $("sk-name"),
    skDesc: $("sk-desc"),
    skAllowed: $("sk-allowed"),
    skBody: $("sk-body"),
    skSave: $("sk-save"),
    skStatus: $("sk-status"),
    saveProfile: $("save-profile"),
    pfSaved: $("pf-saved"),
    appendToggle: $("append-toggle"),
    appendTarget: $("append-target"),
    appendPending: $("append-pending"),
    appendPendingText: $("append-pending-text"),
    appendCancelReview: $("append-cancel-review"),
    saveLogBtn: $("save-log-btn"),
    searchPanel: $("search-panel"),
    searchClose: $("search-close"),
    searchError: $("search-error"),
    searchForm: $("search-form"),
    searchInput: $("search-input"),
    searchGo: $("search-go"),
    indexStats: $("index-stats"),
    reindexBtn: $("reindex-btn"),
    searchResults: $("search-results"),
    searchTabSearch: $("search-tab-search"),
    searchTabLibrary: $("search-tab-library"),
    searchPane: $("search-pane"),
    libraryPane: $("library-pane"),
    libraryStats: $("library-stats"),
    libraryDocs: $("library-docs"),
    themesPanel: $("themes-panel"),
    themesClose: $("themes-close"),
    themeTiles: $("theme-tiles"),
    companionToggle: $("companion-toggle"),
    companionCandidates: $("companion-candidates"),
    companion: $("companion"),
    logsBtn: $("logs-btn"),
    logsPanel: $("logs-panel"),
    logsClose: $("logs-close"),
    logsRefresh: $("logs-refresh"),
    logsCopy: $("logs-copy"),
    logsDownload: $("logs-download"),
    logsStatus: $("logs-status"),
    logsOutput: $("logs-output"),
    sourcePanel: $("source-panel"),
    sourceClose: $("source-close"),
    sourceTitle: $("source-title"),
    sourceMeta: $("source-meta"),
    sourceContent: $("source-content"),
    buildPanel: $("build-panel"),
    buildClose: $("build-close"),
    buildError: $("build-error"),
    buildOutdir: $("build-outdir"),
    buildTemplate: $("build-template"),
    buildTemplateHelp: $("build-template-help"),
    buildFilter: $("build-filter"),
    buildFiles: $("build-files"),
    buildSelected: $("build-selected"),
    buildGo: $("build-go"),
    buildStatus: $("build-status"),
    buildRecent: $("build-recent"),
    providerWarning: $("provider-warning"),
    providerWarningText: $("provider-warning-text"),
    providerWarningDisable: $("provider-warning-disable"),
    providerWarningCancel: $("provider-warning-cancel"),
    providerWarningContinue: $("provider-warning-continue"),
  };

  // ---- storage -----------------------------------------------------------
  function cleanExtras(src) {
    const sources = Array.isArray(src.sources) ? src.sources.map((s) => ({
      id: String(s.id || ""), source: s.source || "vault", path: String(s.path || ""),
      start_line: s.start_line, end_line: s.end_line,
      page_start: s.page_start, page_end: s.page_end, title: String(s.title || ""),
      heading: String(s.heading || ""), excerpt: String(s.excerpt || "").slice(0, 500),
      cited: Boolean(s.cited),
    })).filter((s) => s.id && s.path) : [];
    const proposals = Array.isArray(src.proposals) ? src.proposals.map((p) => ({
      id: String(p.id || ""), kind: p.kind, path: String(p.path || ""),
      new_path: p.new_path ? String(p.new_path) : undefined,
      source: p.source ? String(p.source) : undefined,
      reason: String(p.reason || ""), diff: String(p.diff || ""),
      status: p.status || "pending", commit: p.commit || null,
      created_at: p.created_at || "", accepted_at: p.accepted_at || "",
      rejected_at: p.rejected_at || "",
    })).filter((p) => p.id) : [];
    const warnings = Array.isArray(src.warnings) ? src.warnings.map((w) => String(w)).filter(Boolean) : [];
    let citations = null;
    if (src.citations && typeof src.citations === "object") {
      citations = {
        valid: Array.isArray(src.citations.valid) ? src.citations.valid.map(String) : [],
        invalid: Array.isArray(src.citations.invalid) ? src.citations.invalid.map(String) : [],
      };
    }
    return { sources, proposals, warnings, citations };
  }

  function loadStore() {
    try {
      const m = localStorage.getItem(LS.mode);
      if (m === "chat" || m === "one_shot") state.mode = m;
      state.profileId = localStorage.getItem(LS.profile) || null;
      const raw = localStorage.getItem(LS.histories);
      if (raw) {
        const parsed = JSON.parse(raw);
        for (const key of ["chat", "one_shot"]) {
          if (Array.isArray(parsed[key])) {
            state.histories[key] = parsed[key]
              .filter((m) => m && (m.role === "user" || m.role === "assistant") && typeof m.content === "string")
              .map((m) => ({
                id: m.id || nextId(),
                role: m.role,
                content: m.content,
                reasoning: typeof m.reasoning === "string" ? m.reasoning : "",
                status: "",
                error: typeof m.error === "string" ? m.error : "",
                profileName: m.profileName || "",
                meta: m.meta || "",
                ...cleanExtras(m),
              }));
          }
        }
      }
    } catch (_) { /* storage unavailable/corrupt: start fresh */ }
    try {
      const savedTheme = localStorage.getItem(THEME_LS.theme);
      if (savedTheme && THEMES.some((t) => t.id === savedTheme)) state.theme = savedTheme;
      const savedShow = localStorage.getItem(THEME_LS.showCompanion);
      if (savedShow === "0" || savedShow === "false") state.showCompanion = false;
      for (const group of Object.keys(COMPANION_OPTIONS)) {
        const saved = localStorage.getItem(THEME_LS.companionPrefix + group);
        if (saved && COMPANION_OPTIONS[group].some((c) => c.id === saved)) {
          state.companions[group] = saved;
        }
      }
      state.appendTarget = localStorage.getItem("thoth.appendTarget") || "";
      const cidRaw = localStorage.getItem("thoth.conversationIds");
      if (cidRaw) {
        const cids = JSON.parse(cidRaw);
        for (const key of ["chat", "one_shot"]) {
          if (cids && typeof cids[key] === "string" && cids[key]) state.conversationIds[key] = cids[key];
        }
      }
    } catch (_) { /* theme prefs unavailable: use defaults */ }
    for (const key of ["chat", "one_shot"]) {
      for (const m of state.histories[key]) {
        if (!m.id) m.id = nextId();
        const n = parseInt(String(m.id).replace(/\D/g, ""), 10);
        if (!Number.isNaN(n) && n >= state.seq) state.seq = n + 1;
      }
    }
  }

  function saveStore() {
    try {
      localStorage.setItem(LS.mode, state.mode);
      if (state.profileId) localStorage.setItem(LS.profile, state.profileId);
      localStorage.setItem("thoth.conversationIds", JSON.stringify(state.conversationIds));
      const trimmed = {};
      for (const key of ["chat", "one_shot"]) {
        while (state.histories[key].length > 60) state.histories[key].shift();
        let list = state.histories[key].slice();
        trimmed[key] = list.map((m) => ({
          id: m.id, role: m.role, content: m.content || "",
          reasoning: m.reasoning || "", profileName: m.profileName || "",
          meta: m.meta || "", error: m.error || "",
          sources: m.sources || [],
          proposals: (m.proposals || []).map((p) => ({
            id: p.id, kind: p.kind, path: p.path, new_path: p.new_path,
            source: p.source, reason: p.reason, diff: p.diff,
            status: p.status, commit: p.commit, created_at: p.created_at,
            accepted_at: p.accepted_at, rejected_at: p.rejected_at,
          })),
          warnings: m.warnings || [], citations: m.citations || null,
        }));
      }
      localStorage.setItem(LS.histories, JSON.stringify(trimmed));
    } catch (_) {
      if (!state.storageWarned) {
        state.storageWarned = true;
        try { showBanner("Browser storage limit reached; older history may not persist."); } catch (_) { /* ignore */ }
      }
    }
  }

  function nextId() {
    state.seq += 1;
    return "m" + state.seq;
  }

  function newConversationId() {
    try {
      if (window.crypto && typeof window.crypto.randomUUID === "function") {
        return window.crypto.randomUUID();
      }
    } catch (_) { /* fall through */ }
    return "c-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
  }

  // ---- themes, companion preferences & status popover --------------------
  function companionGroup(themeId) {
    return COMPANION_GROUPS[themeId] || themeId;
  }

  function currentCompanionId(themeId = state.theme) {
    const group = companionGroup(themeId);
    return state.companions[group] || DEFAULT_COMPANIONS[group] || "";
  }

  function applyTheme(themeId, opts = {}) {
    if (!THEMES.some((t) => t.id === themeId)) themeId = DEFAULT_THEME;
    state.theme = themeId;
    document.documentElement.setAttribute("data-theme", themeId);
    document.documentElement.setAttribute("data-theme-skin", companionGroup(themeId) === "high-speed" ? "high-speed" : themeId);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", THEME_COLORS[themeId] || THEME_COLORS[DEFAULT_THEME]);
    if (opts.persist !== false) {
      try { localStorage.setItem(THEME_LS.theme, themeId); } catch (_) { /* ignore */ }
    }
    updateCompanionPlacement();
    if (els.profileDrums) {
      const prof = currentProfile();
      renderProfileDrums(prof ? (prof.name || prof.id) : "(no profiles)", false, true);
    }
    if (opts.persist !== false) flashCompanion("tap", 780);
    if (!els.themesPanel.classList.contains("hidden")) renderThemesPanel();
  }

  // ---- companion runtime -------------------------------------------------
  function companionBaseState() {
    if (voice.enabled) {
      if (voice.state === "listening" || voice.state === "recording") return "listening";
      if (voice.state === "transcribing" || voice.state === "thinking") return "thinking";
      if (voice.state === "speaking") return "speaking";
    }
    if (state.streaming) return "thinking";
    if (companion.build === "running") return "thinking";
    if (companion.build === "error" || companion.statusError) return "error";
    return "idle";
  }

  function ensureCompanionSprite(container) {
    if (!container) return null;
    let sprite = container.querySelector(".companion-sprite");
    if (!sprite) {
      sprite = document.createElement("div");
      sprite.className = "companion-sprite";
      sprite.setAttribute("aria-hidden", "true");
      container.appendChild(sprite);
    }
    return sprite;
  }

  function updateCompanionState() {
    if (!els.companion) return;
    els.companion.dataset.companionState = companion.flashState || companionBaseState();
  }

  function updateInstrumentReadouts() {
    if (!els.instVoice) return;
    let vState = "off";
    let vText = "OFF";
    if (voice.enabled) {
      if (voice.state === "listening" || voice.state === "recording") {
        vState = voice.state === "recording" ? "recording" : "listening";
        vText = voice.state === "recording" ? "REC" : "LISTEN";
      } else if (voice.state === "speaking") {
        vState = "speaking";
        vText = "SPEAK";
      } else if (voice.state === "transcribing" || voice.state === "thinking") {
        vState = "busy";
        vText = voice.state === "transcribing" ? "STT" : "THINK";
      } else {
        vState = "ready";
        vText = voice.mode === "ptt" ? "PTT STBY" : "AUTO STBY";
      }
    }
    els.instVoice.dataset.state = vState;
    els.instVoiceValue.textContent = vText;
    const b = companion.buildReadout || "idle";
    els.instBuild.dataset.state = b;
    els.instBuildValue.textContent = { idle: "STBY", running: "RUN", ok: "OK", error: "ERR" }[b] || "STBY";
  }

  function flashCompanion(stateName, ms = 1200) {
    companion.flashState = stateName;
    updateCompanionState();
    if (companion.flashTimer) clearTimeout(companion.flashTimer);
    companion.flashTimer = setTimeout(() => {
      companion.flashState = null;
      companion.flashTimer = null;
      updateCompanionState();
    }, ms);
  }

  function updateCompanionPlacement() {
    if (!els.companion) return;
    const v2 = state.theme === "high-speed-v2";
    const on = Boolean(state.showCompanion);
    document.documentElement.dataset.companion = on ? "on" : "off";
    if (els.chatFrame) els.chatFrame.classList.toggle("has-companion", on && !v2);
    const slot = v2 ? els.statusCompanionSlot : els.chatFrame;
    if (slot && els.companion.parentElement !== slot) slot.appendChild(els.companion);
    const sprite = ensureCompanionSprite(els.companion);
    if (sprite) sprite.style.setProperty("--comp-sheet", `url("/companions/${currentCompanionId()}.png")`);
    els.companion.classList.toggle("hidden", !on);
    updateCompanionState();
  }

  function selectCompanion(candidateId) {
    const group = companionGroup(state.theme);
    const options = COMPANION_OPTIONS[group] || [];
    if (!options.some((c) => c.id === candidateId)) return;
    state.companions[group] = candidateId;
    try { localStorage.setItem(THEME_LS.companionPrefix + group, candidateId); } catch (_) { /* ignore */ }
    renderCompanionCandidates();
    updateCompanionPlacement();
  }

  function setCompanionVisibility(show) {
    state.showCompanion = Boolean(show);
    try { localStorage.setItem(THEME_LS.showCompanion, state.showCompanion ? "1" : "0"); } catch (_) { /* ignore */ }
    updateCompanionPlacement();
  }

  function renderThemeTiles() {
    els.themeTiles.innerHTML = "";
    for (const t of THEMES) {
      const tile = document.createElement("button");
      tile.type = "button";
      tile.className = "theme-tile";
      tile.dataset.themeId = t.id;
      tile.setAttribute("aria-pressed", t.id === state.theme ? "true" : "false");
      const swatch = document.createElement("span");
      swatch.className = "theme-swatch";
      swatch.setAttribute("aria-hidden", "true");
      swatch.style.setProperty("--swatch-a", t.palette[0]);
      swatch.style.setProperty("--swatch-b", t.palette[1]);
      swatch.style.setProperty("--swatch-c", t.palette[2]);
      const info = document.createElement("span");
      info.className = "theme-info";
      const name = document.createElement("span");
      name.className = "theme-name";
      name.textContent = t.name;
      if (t.badge) {
        const badge = document.createElement("span");
        badge.className = "theme-badge";
        badge.textContent = t.badge;
        name.appendChild(badge);
      }
      const tag = document.createElement("span");
      tag.className = "theme-tagline";
      tag.textContent = t.tagline;
      info.append(name, tag);
      tile.append(swatch, info);
      tile.addEventListener("click", () => applyTheme(t.id));
      els.themeTiles.appendChild(tile);
    }
  }

  function renderCompanionCandidates() {
    const group = companionGroup(state.theme);
    const options = COMPANION_OPTIONS[group] || [];
    els.companionCandidates.innerHTML = "";
    if (state.theme === "high-speed-v2") {
      const note = document.createElement("p");
      note.className = "muted small";
      note.textContent = "High Speed V2 shares its companion with High Speed.";
      els.companionCandidates.appendChild(note);
    }
    const chosen = currentCompanionId();
    for (const c of options) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "candidate-card";
      btn.dataset.candidateId = c.id;
      btn.setAttribute("aria-pressed", c.id === chosen ? "true" : "false");
      const preview = document.createElement("span");
      preview.className = "candidate-preview";
      preview.setAttribute("aria-hidden", "true");
      const sprite = document.createElement("span");
      sprite.className = "companion-sprite";
      sprite.style.setProperty("--comp-sheet", `url("/companions/${c.id}.png")`);
      preview.appendChild(sprite);
      const label = document.createElement("span");
      label.className = "candidate-name";
      label.textContent = c.name;
      btn.append(preview, label);
      btn.addEventListener("click", () => selectCompanion(c.id));
      els.companionCandidates.appendChild(btn);
    }
  }

  function renderThemesPanel() {
    els.companionToggle.checked = state.showCompanion;
    renderThemeTiles();
    renderCompanionCandidates();
  }

  function openThemesPanel() {
    els.themesPanel.classList.remove("hidden");
    els.brand.setAttribute("aria-expanded", "true");
    renderThemesPanel();
  }

  function closeThemesPanel() {
    els.themesPanel.classList.add("hidden");
    els.brand.setAttribute("aria-expanded", "false");
  }

  function renderStatusPopover(st) {
    if (!els.statusPopModel) return;
    if (!st) {
      els.statusPopModel.textContent = "No model loaded";
      els.statusPopAlias.textContent = "";
      els.statusPopAlias.classList.add("hidden");
      els.statusPopCtx.textContent = "—";
      els.statusPopMem.textContent = "—";
      els.statusPopHealth.textContent = "Unreachable";
      return;
    }
    const label = st.model_label || shortAlias(st.alias) || "No model loaded";
    els.statusPopModel.textContent = label;
    els.statusPopAlias.textContent = st.alias || "";
    els.statusPopAlias.classList.toggle("hidden", !st.alias);
    els.statusPopCtx.textContent = st.context ? `${st.context} tokens` : "—";
    els.statusPopMem.textContent = st.free_mem_mb != null ? `${st.free_mem_mb} MB` : "—";
    els.statusPopHealth.textContent = st.healthy ? "Healthy" : (st.alias ? "Loading / unavailable" : "Idle");
  }

  function setStatusPopover(open) {
    if (!els.statusPopover || !els.statusBtn) return;
    const show = Boolean(open);
    els.statusPopover.classList.toggle("hidden", !show);
    els.statusBtn.setAttribute("aria-expanded", show ? "true" : "false");
    if (show) renderStatusPopover(state.status);
  }

  // ---- API ---------------------------------------------------------------
  async function api(path, options = {}) {
    const res = await fetch(path, {
      cache: "no-store",
      ...options,
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    });
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch (_) { data = { error: text }; }
    if (!res.ok) throw new Error((data && data.error) || `HTTP ${res.status}`);
    return data;
  }

  // ---- banner/status -----------------------------------------------------
  function showBanner(text) {
    els.banner.textContent = text;
    els.banner.classList.remove("hidden");
  }
  function hideBanner() {
    els.banner.textContent = "";
    els.banner.classList.add("hidden");
  }

  function shortAlias(alias) {
    return String(alias || "").replace(/\.gguf$/i, "").replace(/-Q4_K_M/i, "");
  }

  function setStatus(kind, text, title) {
    els.statusDot.className = "dot " + (kind === "ok" ? "dot-ok" : kind === "busy" ? "dot-busy" : kind === "err" ? "dot-err" : "dot-idle");
    els.statusText.textContent = text;
    els.statusBtn.title = title || "Model status";
  }

  let statusTimer = null;
  async function refreshStatus() {
    if (state.streaming) return;
    try {
      const st = await api("/api/status");
      state.status = st;
      if (st.index) state.indexStatus = st.index;
      if (Array.isArray(st.models) && st.models.length) state.models = st.models;
      const mem = st.free_mem_mb != null ? `${st.free_mem_mb} MB free` : "";
      if (st.alias) {
        let label = st.model_label || shortAlias(st.alias);
        const ctx = st.context ? `${Math.round(st.context / 1024)}K` : "";
        if (st.backend === "provider") {
          label += (st.provider && st.provider.local) ? " · local endpoint" : " · remote";
        }
        setStatus(st.healthy ? "ok" : "busy", [label, ctx, mem].filter(Boolean).join(" · "), st.alias || "");
      } else {
        setStatus("idle", ["No model loaded", mem].filter(Boolean).join(" · "), "Model loads when you send a message");
      }
      companion.statusError = false;
      updateCompanionState();
      renderStatusPopover(st);
    } catch (_) {
      companion.statusError = true;
      updateCompanionState();
      setStatus("err", "Thoth server unreachable");
      renderStatusPopover(null);
    }
  }

  function startStatusPolling() {
    if (statusTimer) clearInterval(statusTimer);
    statusTimer = setInterval(refreshStatus, 5000);
  }

  // ---- profiles ----------------------------------------------------------
  async function loadProfiles() {
    const res = await api("/api/profiles");
    state.profiles = res.profiles || [];
    if (!state.profileId || !state.profiles.some((p) => p.id === state.profileId)) {
      state.profileId = res.default_profile || (state.profiles[0] && state.profiles[0].id) || null;
    }
    renderProfileSelect();
    saveStore();
  }

  function currentProfile() {
    return state.profiles.find((p) => p.id === state.profileId) || null;
  }

  let profileEncoderAngle = null;
  let profileLoadSeq = 0;
  let profileDrumsName = "";
  let profileDrumCount = 0;
  let profileDrumTimer = null;

  function updateProfileKnob() {
    if (!els.profileRotary) return;
    const idx = state.profiles.findIndex((p) => p.id === state.profileId);
    const desired = idx >= 0 ? ((idx + 1) * 30) % 360 : 0;
    if (profileEncoderAngle === null) {
      profileEncoderAngle = desired;
    } else {
      let target = desired;
      const cur = profileEncoderAngle;
      while (target - cur > 180) target -= 360;
      while (cur - target > 180) target += 360;
      profileEncoderAngle = target;
    }
    els.profileRotary.style.setProperty("--encoder-angle", profileEncoderAngle.toFixed(1) + "deg");
  }

  function computeProfileDrumCount() {
    if (!els.profileDrums) return 22;
    const w = els.profileDrums.clientWidth;
    if (!w) return 22;
    const inner = Math.max(0, w - 10);
    return Math.max(8, Math.floor((inner + 1) / 12));
  }

  function renderProfileDrums(name, animate, force = false) {
    if (!els.profileDrums) return;
    const label = String(name || "").trim();
    const count = computeProfileDrumCount();
    if (!force && label === profileDrumsName && count === profileDrumCount && els.profileDrums.children.length) return;
    profileDrumsName = label;
    profileDrumCount = count;
    if (profileDrumTimer) { clearInterval(profileDrumTimer); profileDrumTimer = null; }
    els.profileDrums.innerHTML = "";
    els.profileDrums.classList.remove("tight", "compact");
    els.profileDrums.title = label;
    els.profileDrums.style.setProperty("--drum-count", String(count));

    const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const spin = Boolean(animate && !reduced);
    const chars = Array.from(label.toUpperCase());
    let targets;
    if (chars.length > count) targets = chars.slice(0, count - 1).concat("…");
    else targets = chars.slice();
    while (targets.length < count) targets.push("");

    const drums = [];
    targets.forEach((target, i) => {
      const drum = document.createElement("span");
      drum.className = "profile-drum";
      const face = document.createElement("span");
      face.className = "drum-char";
      drum.appendChild(face);
      els.profileDrums.appendChild(drum);
      drums.push({
        drum, face, target,
        delay: 40 + Math.min(i * 16, 180),
        duration: 360 + Math.min(i * 10, 120),
        done: false,
      });
    });

    if (!spin) {
      for (const s of drums) {
        if (s.target === " ") { s.drum.classList.add("space"); s.face.textContent = ""; }
        else s.face.textContent = s.target;
      }
      return;
    }

    const spinChars = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
    const start = performance.now();
    for (const s of drums) {
      s.drum.classList.add("spinning");
      s.face.textContent = spinChars[Math.floor(Math.random() * spinChars.length)];
    }
    profileDrumTimer = setInterval(() => {
      const now = performance.now();
      let allDone = true;
      for (const s of drums) {
        if (now < start + s.delay) { allDone = false; continue; }
        if (now >= start + s.delay + s.duration) {
          if (!s.done) {
            s.done = true;
            s.drum.classList.remove("spinning", "space");
            if (s.target === " ") { s.drum.classList.add("space"); s.face.textContent = ""; }
            else s.face.textContent = s.target;
          }
          continue;
        }
        allDone = false;
        s.drum.classList.add("spinning");
        s.drum.classList.remove("space");
        s.face.textContent = spinChars[Math.floor(Math.random() * spinChars.length)];
      }
      if (allDone) {
        clearInterval(profileDrumTimer);
        profileDrumTimer = null;
      }
    }, 55);
  }

  function setupProfileDrumObserver() {
    if (!els.profileDrums || typeof ResizeObserver === "undefined" || els.profileDrums.dataset.observed) return;
    els.profileDrums.dataset.observed = "1";
    const ro = new ResizeObserver(() => {
      if (!els.profileDrums || els.profileDrums.clientWidth === 0) return;
      if (computeProfileDrumCount() !== profileDrumCount) {
        const prof = currentProfile();
        renderProfileDrums(prof ? (prof.name || prof.id) : "(no profiles)", false, true);
      }
    });
    ro.observe(els.profileDrums);
  }

  function renderProfileSelect() {
    els.profileSelect.innerHTML = "";
    if (!state.profiles.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "(no profiles)";
      els.profileSelect.appendChild(opt);
      els.profileSelect.disabled = true;
      updateProfileKnob();
      renderProfileDrums("", false);
      return;
    }
    els.profileSelect.disabled = false;
    for (const p of state.profiles) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.name || p.id;
      els.profileSelect.appendChild(opt);
    }
    if (state.profileId) els.profileSelect.value = state.profileId;
    const prof = currentProfile();
    els.profileSelect.title = prof && prof.description ? prof.description : "";
    updateProfileKnob();
    renderProfileDrums(prof ? (prof.name || prof.id) : "(no profiles)", false);
  }

  function applyProfileSelection(id, opts = {}) {
    const nextId = id || null;
    const changed = nextId !== state.profileId;
    state.profileId = nextId;
    saveStore();
    if (els.profileSelect && els.profileSelect.value !== (nextId || "")) {
      els.profileSelect.value = nextId || "";
    }
    const prof = currentProfile();
    els.profileSelect.title = prof && prof.description ? prof.description : "";
    updateProfileKnob();
    renderProfileDrums(prof ? (prof.name || prof.id) : "(no profiles)", opts.animate !== false && changed);
    updateModeUI();
    if (changed) {
      state.pendingAppend = null;
      syncAppendUI();
      maybeSeedGreeting(prof);
    }
  }

  function maybeSeedGreeting(profile) {
    if (!profile || profile.kind !== "character") return;
    const hist = currentHistory();
    if (hist.length) return;
    const first = String(profile.first_message || "").trim();
    if (!first) return;
    const text = first
      .replace(/\{\{char\}\}/gi, profile.name || "Character")
      .replace(/\{\{user\}\}/gi, "You");
    hist.push({
      id: nextId(), role: "assistant", content: text, reasoning: "",
      status: "", error: "", profileName: profile.name || "", meta: "",
      sources: [], proposals: [], warnings: [], citations: null,
    });
    saveStore();
    renderChat();
  }

  function cycleProfile(delta = 1) {
    if (!state.profiles.length) return;
    const idx = state.profiles.findIndex((p) => p.id === state.profileId);
    const next = state.profiles[(idx + delta + state.profiles.length) % state.profiles.length];
    if (next && next.id !== state.profileId) applyProfileSelection(next.id, { animate: true });
  }

  async function ensureModelsLoaded() {
    if (state.models && state.models.length && state.modelSlotsLoaded) return state.models;
    try {
      const res = await api("/api/models");
      state.models = res.models || [];
      state.modelSlots = res.model_slots || {};
      state.modelSlotsLoaded = true;
    } catch (_) { /* ignore */ }
    return state.models;
  }

  // ---- chat rendering ----------------------------------------------------
  function currentHistory() {
    return state.histories[state.mode];
  }

  function scrollBottom() {
    els.chat.scrollTop = els.chat.scrollHeight;
  }

  function renderEmpty() {
    const div = document.createElement("div");
    div.className = "empty";
    const h1 = document.createElement("h1");
    h1.textContent = state.mode === "one_shot" ? "One-shot question" : "Thoth Workbench";
    const p1 = document.createElement("p");
    p1.textContent = state.mode === "one_shot"
      ? "Each message is answered independently — no earlier context is sent."
      : "Your conversation stays on this device. Messages go only to the model backend you configured.";
    const p2 = document.createElement("p");
    p2.textContent = state.mode === "one_shot"
      ? "Vault tools are available: answers can search the vault and cite real sources. Edits become proposals for your approval."
      : "Ask about vault contents or start an editing session";
    const wmAscii = document.createElement("pre");
    wmAscii.className = "empty-watermark empty-watermark-ascii";
    wmAscii.setAttribute("aria-hidden", "true");
    wmAscii.textContent = THOTH_ASCII;
    div.append(wmAscii, h1, p1, p2);
    els.chat.appendChild(div);
  }

  function sourceLocationText(source) {
    const kind = source.source || "vault";
    if (kind === "library") {
      const ps = source.page_start;
      const pe = source.page_end;
      if (ps && pe && pe !== ps) return `p.${ps}-${pe}`;
      if (ps) return `p.${ps}`;
      return "";
    }
    if (source.start_line != null && source.end_line != null) {
      return `${source.start_line}-${source.end_line}`;
    }
    return "";
  }

  function sourceButton(src) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "source-item" + (src.cited ? " cited" : "");
    const kind = src.source || "vault";
    const loc = sourceLocationText(src);
    const label = `[${src.id}] ${src.path}${loc ? " " + loc : ""}`;
    btn.dataset.sourceKind = kind;
    btn.dataset.sourcePath = src.path;
    btn.dataset.sourceStart = kind === "library" ? src.page_start : src.start_line;
    btn.dataset.sourceEnd = kind === "library" ? src.page_end : src.end_line;
    btn.dataset.sourceLabel = label;
    const text = label + (src.heading ? ` — ${src.heading}` : "") + (src.cited ? " ✓" : "");
    btn.textContent = text;
    btn.title = (src.excerpt || "").slice(0, 300) + "\n(click to open)";
    return btn;
  }

  function renderExtrasInto(container, msg) {
    container.innerHTML = "";
    if (msg.warnings && msg.warnings.length) {
      const warn = document.createElement("div");
      warn.className = "msg-warnings";
      for (const w of msg.warnings) {
        const p = document.createElement("p");
        p.textContent = w;
        warn.appendChild(p);
      }
      container.appendChild(warn);
    }
    if (msg.sources && msg.sources.length) {
      const box = document.createElement("div");
      box.className = "msg-sources";
      const title = document.createElement("div");
      title.className = "sources-title";
      title.textContent = "Sources (tap to open)";
      box.appendChild(title);
      for (const src of msg.sources) box.appendChild(sourceButton(src));
      container.appendChild(box);
    }
    if (msg.proposals && msg.proposals.length) {
      const box = document.createElement("div");
      box.className = "msg-proposals";
      const title = document.createElement("div");
      title.className = "proposals-title";
      title.textContent = "Proposals for your approval";
      box.appendChild(title);
      for (const prop of msg.proposals) {
        const card = document.createElement("div");
        card.className = "proposal";
        const head = document.createElement("div");
        head.className = "proposal-title";
        const titles = {
          edit: "Proposed edit — ",
          new_file: "Proposed new file — ",
          append: prop.source === "original"
            ? "Proposed append (original passage unchanged) — "
            : "Proposed append — ",
          move: "Proposed move — ",
          delete: "Proposed delete — ",
        };
        head.textContent = (titles[prop.kind] || "Proposed change — ") + prop.path
          + (prop.kind === "move" && prop.new_path ? ` → ${prop.new_path}` : "");
        card.appendChild(head);
        if (prop.reason) {
          const reason = document.createElement("div");
          reason.className = "proposal-reason";
          reason.textContent = prop.reason;
          card.appendChild(reason);
        }
        const diff = document.createElement("pre");
        diff.className = "proposal-diff";
        const lines = String(prop.diff || "").split("\n");
        for (const line of lines) {
          const span = document.createElement("span");
          if (line.startsWith("@@")) span.className = "diff-hunk";
          else if (line.startsWith("+++") || line.startsWith("---")) span.className = "diff-ctx";
          else if (line.startsWith("+")) span.className = "diff-add";
          else if (line.startsWith("-")) span.className = "diff-del";
          else span.className = "diff-ctx";
          span.textContent = line || " ";
          diff.appendChild(span);
        }
        card.appendChild(diff);
        const actions = document.createElement("div");
        actions.className = "proposal-actions";
        const status = document.createElement("span");
        status.className = "proposal-status " + prop.status;
        if (prop.status === "pending") {
          const accept = document.createElement("button");
          accept.type = "button";
          accept.className = "btn btn-primary btn-small";
          accept.textContent = prop.kind === "delete" ? "Accept delete" : "Accept";
          accept.dataset.proposalAction = "accept";
          accept.dataset.id = prop.id;
          const reject = document.createElement("button");
          reject.type = "button";
          reject.className = "btn btn-danger-outline btn-small";
          reject.textContent = "Reject";
          reject.dataset.proposalAction = "reject";
          reject.dataset.id = prop.id;
          actions.append(accept, reject);
          status.textContent = "Awaiting your approval";
        } else if (prop.status === "accepted") {
          status.textContent = "Accepted" + (prop.commit ? ` · commit ${prop.commit}` : "");
        } else {
          status.textContent = "Rejected";
        }
        actions.appendChild(status);
        card.appendChild(actions);
        box.appendChild(card);
      }
      container.appendChild(box);
    }
  }

  function messageElement(msg) {
    const wrap = document.createElement("article");
    wrap.className = "msg " + (msg.role === "user" ? "msg-user" : "msg-assistant") + (msg.error ? " msg-error" : "");
    wrap.dataset.id = msg.id;

    const role = document.createElement("div");
    role.className = "msg-role";

    const content = document.createElement("p");
    content.className = "msg-content";

    const reasoning = document.createElement("details");
    reasoning.className = "msg-reasoning";
    const summary = document.createElement("summary");
    summary.textContent = "Thinking";
    const pre = document.createElement("pre");
    reasoning.append(summary, pre);

    const extras = document.createElement("div");
    extras.className = "msg-extras";

    const status = document.createElement("div");
    status.className = "msg-status";
    const meta = document.createElement("div");
    meta.className = "msg-meta";

    wrap.append(role);
    if (msg.role === "assistant") wrap.appendChild(reasoning);
    wrap.append(content, extras, status, meta);
    fillMessageFields(wrap, msg);
    return wrap;
  }

  function fillMessageFields(el, msg) {
    el.classList.toggle("msg-error", Boolean(msg.error));
    const role = el.querySelector(".msg-role");
    if (role) role.textContent = msg.role === "user" ? "You" : (msg.profileName ? `Assistant · ${msg.profileName}` : "Assistant");
    const content = el.querySelector(".msg-content");
    if (content) content.textContent = msg.content || "";
    const reasoning = el.querySelector(".msg-reasoning");
    if (reasoning) {
      reasoning.classList.toggle("hidden", !msg.reasoning);
      const pre = reasoning.querySelector("pre");
      if (pre) pre.textContent = msg.reasoning || "";
      const summary = reasoning.querySelector("summary");
      if (summary) summary.textContent = `Thinking (${(msg.reasoning || "").length} chars)`;
    }
    const extras = el.querySelector(".msg-extras");
    if (extras) renderExtrasInto(extras, msg);
    const status = el.querySelector(".msg-status");
    if (status) {
      status.textContent = msg.status || "";
      status.classList.toggle("hidden", !msg.status);
    }
    const meta = el.querySelector(".msg-meta");
    if (meta) {
      meta.textContent = msg.meta || "";
      meta.classList.toggle("hidden", !msg.meta);
    }
  }

  function renderChat() {
    els.chat.innerHTML = "";
    state.elById.clear();
    const list = currentHistory();
    if (!list.length) {
      renderEmpty();
      return;
    }
    for (const msg of list) {
      const el = messageElement(msg);
      state.elById.set(msg.id, el);
      els.chat.appendChild(el);
    }
    scrollBottom();
  }

  function updateMessageEl(msg) {
    const el = state.elById.get(msg.id);
    if (!el) { renderChat(); return; }
    fillMessageFields(el, msg);
  }

  // ---- mode / profile controls -------------------------------------------
  function updateModeUI() {
    const chat = state.mode === "chat";
    els.modeChat.classList.toggle("active", chat);
    els.modeOneShot.classList.toggle("active", !chat);
    els.modeChat.setAttribute("aria-pressed", chat ? "true" : "false");
    els.modeOneShot.setAttribute("aria-pressed", chat ? "false" : "true");
    if (els.modeToggle) els.modeToggle.dataset.mode = chat ? "chat" : "one_shot";
    if (els.modePhys) els.modePhys.setAttribute("aria-label", chat ? "Switch to One-shot mode" : "Switch to Conversation mode");
    els.modeHintText.textContent = chat
      ? "Conversation keeps context across turns."
      : "One-shot: each message is independent.";
    els.clearBtn.textContent = chat ? "Clear conversation" : "Clear one-shots";
    els.input.placeholder = chat ? "Write a message…" : "Ask a one-shot question…";
    const prof = currentProfile();
    if (prof && prof.enable_thinking) {
      els.modeHintText.textContent += " Thinking is ON (slow).";
    }
  }

  function setStreamingUI(on) {
    updateCompanionState();
    els.send.classList.toggle("hidden", on);
    els.stop.classList.toggle("hidden", !on);
    els.stop.disabled = false;
    els.input.disabled = on;
    els.profileSelect.disabled = on || !state.profiles.length;
    els.modeChat.disabled = on;
    els.modeOneShot.disabled = on;
    els.clearBtn.disabled = on;
  }

  function autoResizeInput() {
    els.input.style.height = "auto";
    const h = Math.min(160, Math.max(44, els.input.scrollHeight));
    els.input.style.height = h + "px";
  }

  // ---- provider warning --------------------------------------------------
  function providerNeedsWarning() {
    const p = state.status && state.status.provider;
    return Boolean(p && p.enabled && p.warn_on_vault_send && !p.local);
  }

  async function ensureProviderStatus() {
    if (state.status && state.status.provider) return true;
    try {
      state.status = await api("/api/status");
      renderStatusPopover(state.status);
      return true;
    } catch (_) {
      showBanner("Could not verify the model backend; message not sent.");
      return false;
    }
  }

  function setProviderModalBlocking(on) {
    els.input.disabled = Boolean(on);
    els.send.disabled = Boolean(on);
  }

  function askProviderWarning() {
    return new Promise((resolve) => {
      if (!providerNeedsWarning()) return resolve(true);
      const p = state.status.provider || {};
      state.providerWarnResolver = resolve;
      state.providerWarnPreviousFocus = document.activeElement;
      els.providerWarningText.textContent =
        `You are connected to a remote provider (${p.model || "model"} at ${p.base_url || "remote URL"}). ` +
        "Your message and any vault/library content retrieved by tools will be sent off this device. " +
        "Continue with this message?";
      els.providerWarningDisable.checked = false;
      setProviderModalBlocking(true);
      els.providerWarning.classList.remove("hidden");
      try { els.providerWarningCancel.focus(); } catch (_) { /* ignore */ }
    });
  }

  function finishProviderWarning(ok) {
    if (ok && els.providerWarningDisable.checked) {
      if (state.status && state.status.provider) state.status.provider.warn_on_vault_send = false;
      api("/api/provider/preferences", {
        method: "POST", body: JSON.stringify({ warn_on_vault_send: false }),
      }).catch(() => {});
    }
    els.providerWarning.classList.add("hidden");
    setProviderModalBlocking(false);
    const prev = state.providerWarnPreviousFocus;
    state.providerWarnPreviousFocus = null;
    if (prev && typeof prev.focus === "function") { try { prev.focus(); } catch (_) { /* ignore */ } }
    const r = state.providerWarnResolver;
    state.providerWarnResolver = null;
    if (r) r(Boolean(ok));
  }

  // ---- manuscript append & session log -----------------------------------
  function syncAppendUI() {
    const on = els.appendToggle.checked;
    if (els.appendTarget) {
      els.appendTarget.disabled = !on || !state.markdownFiles.length;
    }
    if (state.pendingAppend) {
      els.appendPendingText.textContent =
        `Append review pending → ${state.pendingAppend.target}. Reply to accept edits, add as-is, or cancel.`;
      els.appendPending.classList.remove("hidden");
    } else {
      els.appendPendingText.textContent = "";
      els.appendPending.classList.add("hidden");
    }
  }

  async function loadMarkdownFiles() {
    const sel = els.appendTarget;
    const cur = state.appendTarget || sel.value || "";
    try {
      const res = await api("/api/vault/markdown");
      state.markdownFiles = res.files || [];
    } catch (err) {
      state.markdownFiles = [];
      showBanner(err.message || String(err));
    }
    sel.innerHTML = "";
    const blank = document.createElement("option");
    blank.value = "";
    blank.textContent = state.markdownFiles.length ? "Choose working document…" : "No writable Markdown files found";
    sel.appendChild(blank);
    for (const path of state.markdownFiles) {
      const opt = document.createElement("option");
      opt.value = path;
      opt.textContent = path;
      sel.appendChild(opt);
    }
    if (cur && state.markdownFiles.includes(cur)) {
      sel.value = cur;
      state.appendTarget = cur;
    } else if (cur) {
      state.appendTarget = "";
      try { localStorage.removeItem("thoth.appendTarget"); } catch (_) { /* ignore */ }
    }
    syncAppendUI();
  }

  async function saveLog() {
    if (state.streaming) return;
    if (!state.profileId) {
      showBanner("No profile selected.");
      return;
    }
    const msgs = currentHistory()
      .filter((m) => !m.error && (m.content || "").trim())
      .map((m) => ({ role: m.role, content: m.content }));
    if (!msgs.length) {
      showBanner("Nothing to save yet.");
      return;
    }
    hideBanner();
    els.saveLogBtn.disabled = true;
    els.saveLogBtn.textContent = "Saving…";
    try {
      const res = await api("/api/chat/export", {
        method: "POST",
        body: JSON.stringify({ profile_id: state.profileId, mode: state.mode, messages: msgs }),
      });
      showBanner(`Saved log to ${res.path}` + (res.commit ? ` · commit ${res.commit}` : "") +
        (res.warning ? ` · ${res.warning}` : ""));
    } catch (err) {
      showBanner(err.message || String(err));
    } finally {
      els.saveLogBtn.disabled = false;
      els.saveLogBtn.textContent = "Save log";
    }
  }

  // ---- send / stream -----------------------------------------------------
  async function sendMessage() {
    if (state.streaming || state.providerWarnPending) return;
    const text = els.input.value.trim();
    if (!text) return;
    let appendTarget = null;
    if (els.appendToggle.checked) {
      appendTarget = els.appendTarget.value;
      if (!appendTarget) {
        showBanner("Pick a working document before sending an append-to-document message.");
        return;
      }
    }
    if (voice.enabled) stopVoice();
    await sendText(text, { appendTarget });
  }

  async function sendText(text, opts = {}) {
    if (state.streaming || state.providerWarnPending) return null;
    text = String(text || "").trim();
    if (!text) return null;
    const fromVoice = Boolean(opts.fromVoice);
    if (!state.profileId) {
      showBanner("No profile selected. Open Profiles to create or choose one.");
      return null;
    }
    hideBanner();
    if (!(await ensureProviderStatus())) return null;
    if (providerNeedsWarning()) {
      state.providerWarnPending = true;
      let ok = false;
      try { ok = await askProviderWarning(); } finally { state.providerWarnPending = false; }
      if (!ok) return null;
    }
    const history = currentHistory();
    const profile = currentProfile();
    const userMsg = { id: nextId(), role: "user", content: text };
    const assistant = {
      id: nextId(), role: "assistant", content: "", reasoning: "",
      status: "Preparing…", error: "", profileName: profile ? profile.name : "",
      meta: "", sources: [], proposals: [], warnings: [], citations: null,
    };
    const apiMessages = state.mode === "one_shot"
      ? [{ role: "user", content: text }]
      : history
          .filter((m) => m.role === "user" || (m.role === "assistant" && !m.error && (m.content || "").trim()))
          .map((m) => ({ role: m.role, content: m.content }))
          .concat([{ role: "user", content: text }]);
    const newPending = opts.appendTarget
      ? { target: opts.appendTarget, original_text: text, mode: state.mode }
      : null;
    const existingPending = state.pendingAppend;
    const wasFollowup = Boolean(existingPending && !newPending);
    let sawAppendProposal = false;
    const appendPayload = newPending
      ? { append_target: newPending.target }
      : (state.pendingAppend
          ? { pending_append: {
                target: state.pendingAppend.target,
                original_text: state.pendingAppend.original_text,
              } }
          : {});
    if (newPending) {
      els.appendToggle.checked = false;
      syncAppendUI();
    }
    history.push(userMsg, assistant);
    if (!fromVoice) {
      els.input.value = "";
      autoResizeInput();
    }
    saveStore();
    renderChat();
    setStreamingUI(true);

    const controller = new AbortController();
    state.streaming = { controller, assistant };
    updateCompanionState();
    let doneSeen = false;

    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          profile_id: state.profileId, mode: state.mode, messages: apiMessages,
          conversation_id: state.conversationIds[state.mode] || null,
          ...appendPayload,
        }),
        signal: controller.signal,
      });
      if (!res.ok) {
        let msg = `HTTP ${res.status}`;
        try { const d = await res.json(); if (d && d.error) msg = d.error; } catch (_) { /* ignore */ }
        throw new Error(msg);
      }
      if (!res.body) throw new Error("streaming not supported by this browser");

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      const mergeProposals = (list) => {
        for (const p of list || []) {
          const i = assistant.proposals.findIndex((x) => x.id === p.id);
          if (i >= 0) assistant.proposals[i] = { ...assistant.proposals[i], ...p };
          else assistant.proposals.push(p);
        }
      };
      const handle = (ev) => {
        if (!ev || !ev.type) return;
        if (ev.type === "start") {
          if (ev.profile_name) assistant.profileName = ev.profile_name;
          if (newPending && ev.append_phase === "review") {
            state.pendingAppend = newPending;
            syncAppendUI();
          }
          updateMessageEl(assistant);
        } else if (ev.type === "status") {
          assistant.status = ev.message || "";
          updateMessageEl(assistant);
        } else if (ev.type === "reasoning") {
          assistant.status = "";
          assistant.reasoning = (assistant.reasoning || "") + (ev.content || "");
          updateMessageEl(assistant);
          scrollBottom();
        } else if (ev.type === "delta") {
          assistant.status = "";
          assistant.content = (assistant.content || "") + (ev.content || "");
          updateMessageEl(assistant);
          scrollBottom();
        } else if (ev.type === "proposal") {
          mergeProposals([ev.proposal]);
          if (ev.proposal && ev.proposal.kind === "append") {
            sawAppendProposal = true;
            if (state.pendingAppend && ev.proposal.path === state.pendingAppend.target) {
              state.pendingAppend = null;
              syncAppendUI();
            }
          }
          updateMessageEl(assistant);
          saveStore();
        } else if (ev.type === "done") {
          doneSeen = true;
          if (wasFollowup && !sawAppendProposal && state.pendingAppend &&
              existingPending && state.pendingAppend.target === existingPending.target &&
              state.pendingAppend.original_text === existingPending.original_text) {
            state.pendingAppend = null;
            syncAppendUI();
          }
          assistant.status = "";
          const parts = [];
          if (ev.elapsed_s != null) parts.push(`${ev.elapsed_s}s`);
          if (ev.ttft_s != null && ev.elapsed_s != null) parts.push(`first token ${ev.ttft_s}s`);
          if (ev.timings && ev.timings.predicted_per_second) parts.push(`${Math.round(ev.timings.predicted_per_second * 10) / 10} tok/s`);
          assistant.meta = parts.join(" · ");
          assistant.sources = Array.isArray(ev.sources) ? ev.sources : [];
          assistant.citations = ev.citations || null;
          assistant.warnings = Array.isArray(ev.warnings) ? ev.warnings : [];
          mergeProposals(ev.proposals);
          updateMessageEl(assistant);
          scrollBottom();
          if (!voice.enabled) flashCompanion("happy", 900);
        } else if (ev.type === "error") {
          assistant.status = "";
          assistant.error = ev.message || "Unknown error";
          updateMessageEl(assistant);
          flashCompanion("error", 1400);
        }
      };

      const consumeBlocks = (final = false) => {
        buf = buf.replace(/\r\n/g, "\n");
        let idx;
        while ((idx = buf.indexOf("\n\n")) >= 0) {
          const block = buf.slice(0, idx);
          buf = buf.slice(idx + 2);
          for (const line of block.split("\n")) {
            if (line.startsWith("data:")) {
              const payload = line.slice(5).trim();
              if (!payload) continue;
              try { handle(JSON.parse(payload)); } catch (_) { /* ignore malformed frame */ }
            }
          }
        }
        if (final && buf.trim()) {
          for (const line of buf.split("\n")) {
            if (line.startsWith("data:")) {
              const payload = line.slice(5).trim();
              if (!payload) continue;
              try { handle(JSON.parse(payload)); } catch (_) { /* ignore malformed frame */ }
            }
          }
          buf = "";
        }
      };
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        consumeBlocks();
      }
      buf += decoder.decode();
      consumeBlocks(true);
      if (!doneSeen && !assistant.error && !assistant.content) {
        assistant.content = "(no response)";
      }
    } catch (err) {
      if (err && err.name === "AbortError") {
        assistant.status = "";
        if (!assistant.content && !assistant.reasoning) assistant.content = "(stopped)";
        assistant.meta = [assistant.meta, "stopped"].filter(Boolean).join(" · ");
      } else {
        assistant.status = "";
        assistant.error = (err && err.message) || String(err);
        showBanner(assistant.error);
      }
      updateMessageEl(assistant);
    } finally {
      state.streaming = null;
      setStreamingUI(false);
      updateModeUI();
      saveStore();
      renderChat();
      refreshStatus();
      if (!fromVoice) els.input.focus();
    }
    return assistant;
  }

  function stopStreaming() {
    if (!state.streaming) return;
    els.stop.disabled = true;
    try { state.streaming.controller.abort(); } catch (_) { /* ignore */ }
  }

  function clearCurrent() {
    if (state.streaming) return;
    if (currentHistory().length && !confirm("Clear this conversation?")) return;
    state.histories[state.mode] = [];
    state.pendingAppend = null;
    state.conversationIds[state.mode] = newConversationId();
    syncAppendUI();
    saveStore();
    renderChat();
    hideBanner();
  }

  // ---- voice mode (Phase 5) ---------------------------------------------
  const voice = {
    enabled: false,
    starting: false,
    busy: false,
    mode: "ptt",           // "ptt" (default) or "auto"
    state: "off",          // off | idle | listening | recording | transcribing | thinking | speaking
    stream: null,
    audioCtx: null,
    analyser: null,
    data: null,
    timer: null,
    recorder: null,
    rec: null,
    speechFrames: 0,
    noiseFloor: 0.01,
    lastTranscript: "",
    micReady: false,
    pttPressed: false,
    abort: null,
  };

  function updateVoiceUI() {
    const on = voice.enabled || voice.starting;
    els.voiceBtn.classList.toggle("active", on);
    els.voiceBtn.setAttribute("aria-pressed", on ? "true" : "false");
    els.voiceBtnState.textContent = voice.starting ? "…" : (voice.enabled ? "ON" : "OFF");
    const ptt = voice.mode === "ptt";
    if (els.voiceModeSwitch) els.voiceModeSwitch.dataset.mode = ptt ? "ptt" : "auto";
    els.voiceModePtt.classList.toggle("active", ptt);
    els.voiceModeAuto.classList.toggle("active", !ptt);
    els.voiceModePtt.setAttribute("aria-pressed", ptt ? "true" : "false");
    els.voiceModeAuto.setAttribute("aria-pressed", ptt ? "false" : "true");
    updateCompanionState();
    updateInstrumentReadouts();
    if (!voice.enabled) {
      els.voiceBar.classList.add("hidden");
      els.voiceDot.className = "voice-dot";
      return;
    }
    els.voiceBar.classList.remove("hidden");
    let msg = "Listening… (auto)";
    let cls = "listening";
    if (voice.state === "idle") {
      msg = voice.mode === "ptt" ? "PTT mode — hold “Hold to talk”" : "Ready";
      cls = "idle";
    } else if (voice.state === "recording") {
      msg = voice.rec && voice.rec.manual ? "Recording — release to send" : "Hearing you…";
      cls = "recording";
    } else if (voice.state === "transcribing") {
      msg = "Transcribing…";
      cls = "busy";
    } else if (voice.state === "thinking") {
      msg = voice.lastTranscript ? `Heard: “${voice.lastTranscript.slice(0, 120)}” — thinking…` : "Thinking…";
      cls = "busy";
    } else if (voice.state === "speaking") {
      msg = "Speaking…";
      cls = "speaking";
    }
    els.voiceStatus.textContent = msg;
    els.voiceDot.className = "voice-dot " + cls;
    const busy = ["transcribing", "thinking", "speaking"].includes(voice.state);
    els.pttBtn.disabled = busy;
    els.pttBtn.textContent = (voice.state === "recording" && voice.rec && voice.rec.manual)
      ? "Release to send" : (voice.mode === "ptt" ? "Hold to talk (PTT)" : "Hold to talk");
  }

  async function ensureMic() {
    if (voice.stream && voice.audioCtx) {
      if (voice.audioCtx.state === "suspended") await voice.audioCtx.resume();
      voice.micReady = true;
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) {
      throw new Error("Microphone recording is not supported by this browser");
    }
    voice.stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    const AC = window.AudioContext || window.webkitAudioContext;
    voice.audioCtx = new AC();
    if (voice.audioCtx.state === "suspended") await voice.audioCtx.resume();
    const src = voice.audioCtx.createMediaStreamSource(voice.stream);
    voice.analyser = voice.audioCtx.createAnalyser();
    voice.analyser.fftSize = 2048;
    src.connect(voice.analyser);
    voice.data = new Float32Array(voice.analyser.fftSize);
    voice.noiseFloor = 0.01;
    voice.micReady = true;
  }

  function voiceRms() {
    if (!voice.analyser || !voice.data) return 0;
    try {
      voice.analyser.getFloatTimeDomainData(voice.data);
      let sum = 0;
      for (let i = 0; i < voice.data.length; i++) sum += voice.data[i] * voice.data[i];
      return Math.sqrt(sum / voice.data.length);
    } catch (_) {
      return 0;
    }
  }

  function voiceThreshold() {
    return Math.max(0.014, Math.min(0.08, voice.noiseFloor * 3.2 + 0.008));
  }

  function startVoiceListening() {
    if (!voice.enabled || voice.busy || voice.recorder) return;
    if (voice.mode !== "auto") {
      voice.state = "idle";
      voice.speechFrames = 0;
      updateVoiceUI();
      return;
    }
    voice.state = "listening";
    voice.speechFrames = 0;
    updateVoiceUI();
  }

  function voiceResume() {
    if (!voice.enabled) return;
    if (voice.mode === "auto") startVoiceListening();
    else {
      voice.state = "idle";
      voice.speechFrames = 0;
      updateVoiceUI();
    }
  }

  function voiceTick() {
    if (!voice.enabled || !voice.analyser) return;
    if (voice.mode !== "auto") return;
    const rms = voiceRms();
    const now = performance.now();
    if (voice.state === "listening") {
      if (rms < 0.03) voice.noiseFloor = voice.noiseFloor * 0.92 + rms * 0.08;
      if (rms >= voiceThreshold()) {
        voice.speechFrames += 1;
        if (voice.speechFrames >= 2) startRecording(false);
      } else {
        voice.speechFrames = 0;
      }
    } else if (voice.state === "recording" && voice.rec && !voice.rec.manual) {
      const th = voice.rec.threshold || 0.02;
      if (rms >= th) voice.rec.lastSpeechAt = now;
      const dur = now - voice.rec.startedAt;
      const silentFor = now - (voice.rec.lastSpeechAt || voice.rec.startedAt);
      if (dur > 12000 || (dur > 700 && silentFor > 1100)) stopRecording();
    }
  }

  function startRecording(manual) {
    if (!voice.enabled || voice.busy || voice.recorder || !voice.stream) return;
    try {
      const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
      let mime = "";
      if (window.MediaRecorder && MediaRecorder.isTypeSupported) {
        for (const m of candidates) {
          if (MediaRecorder.isTypeSupported(m)) { mime = m; break; }
        }
      }
      const rec = new MediaRecorder(voice.stream, mime ? { mimeType: mime } : undefined);
      const chunks = [];
      const now = performance.now();
      voice.recorder = rec;
      voice.rec = {
        manual: Boolean(manual), startedAt: now, lastSpeechAt: now,
        chunks, mime: mime || "audio/webm", threshold: voiceThreshold(), recorder: rec,
      };
      rec.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
      rec.onstop = () => {
        const data = voice.rec;
        voice.recorder = null;
        voice.rec = null;
        handleRecordingStopped(data);
      };
      rec.onerror = (e) => {
        showBanner("Recorder error: " + ((e && e.error && e.error.message) || "unknown"));
        voice.recorder = null;
        voice.rec = null;
        voiceResume();
      };
      rec.start();
      voice.state = "recording";
      updateVoiceUI();
    } catch (err) {
      voice.recorder = null;
      voice.rec = null;
      showBanner("Could not start recording: " + (err && err.message ? err.message : err));
      voiceResume();
    }
  }

  function stopRecording() {
    if (!voice.recorder) return;
    voice.state = "transcribing";
    updateVoiceUI();
    try {
      if (voice.recorder.state !== "inactive") {
        voice.recorder.stop();
      } else {
        const data = voice.rec;
        voice.recorder = null;
        voice.rec = null;
        handleRecordingStopped(data);
      }
    } catch (err) {
      voice.recorder = null;
      voice.rec = null;
      voiceResume();
    }
  }

  function browserSpeak(text) {
    return new Promise((resolve) => {
      if (!("speechSynthesis" in window)) { resolve(); return; }
      let done = false;
      const finish = () => { if (done) return; done = true; resolve(); };
      try {
        window.speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(text);
        u.onend = finish;
        u.onerror = finish;
        window.speechSynthesis.speak(u);
        setTimeout(finish, Math.min(60000, 4000 + text.length * 90));
      } catch (_) { finish(); }
    });
  }

  async function handleRecordingStopped(data) {
    if (!data) { voiceResume(); return; }
    const blob = new Blob(data.chunks, { type: data.mime || "audio/webm" });
    const dur = performance.now() - data.startedAt;
    if (!voice.enabled) { voice.state = "off"; voice.busy = false; updateVoiceUI(); return; }
    if (blob.size < 800 || (!data.manual && dur < 350)) {
      voice.busy = false;
      voiceResume();
      return;
    }
    voice.busy = true;
    voice.state = "transcribing";
    updateVoiceUI();
    const abort = new AbortController();
    voice.abort = abort;
    try {
      const res = await fetch("/api/voice/transcribe", {
        method: "POST",
        headers: { "Content-Type": blob.type || "audio/webm" },
        body: blob,
        signal: abort.signal,
      });
      let json = null;
      try { json = await res.json(); } catch (_) { json = null; }
      if (!res.ok) throw new Error((json && json.error) || `HTTP ${res.status}`);
      const text = ((json && json.text) || "").trim();
      if (!text) {
        voice.busy = false;
        voiceResume();
        return;
      }
      if (!voice.enabled) {
        voice.busy = false;
        voice.state = "off";
        updateVoiceUI();
        return;
      }
      voice.lastTranscript = text;
      voice.state = "thinking";
      updateVoiceUI();
      const assistant = await sendText(text, { fromVoice: true });
      if (!voice.enabled) {
        voice.busy = false;
        voice.state = "off";
        updateVoiceUI();
        return;
      }
      if (!assistant) {
        if (!els.input.value.trim()) {
          els.input.value = text;
          autoResizeInput();
          showBanner("Voice transcript placed in the input; another reply was still running.");
        }
        voice.busy = false;
        voiceResume();
        return;
      }
      const reply = !assistant.error ? (assistant.content || "").trim() : "";
      if (assistant.error) {
        showBanner("Voice reply error: " + assistant.error);
      }
      if (reply && voice.enabled) {
        voice.state = "speaking";
        updateVoiceUI();
        try {
          await api("/api/voice/speak", {
            method: "POST", body: JSON.stringify({ text: reply }),
            signal: abort.signal,
          });
        } catch (_) {
          if (voice.enabled) await browserSpeak(reply);
        }
      }
      voice.busy = false;
      if (voice.enabled) voiceResume();
    } catch (err) {
      voice.busy = false;
      if (!(err && err.name === "AbortError")) {
        showBanner("Voice error: " + (err && err.message ? err.message : err));
      }
      if (voice.enabled) voiceResume();
    } finally {
      if (voice.abort === abort) voice.abort = null;
      updateVoiceUI();
    }
  }

  async function toggleVoice() {
    if (voice.enabled) { stopVoice(); return; }
    if (voice.starting) return;
    if (state.streaming) {
      showBanner("Wait for the current reply to finish before starting voice.");
      return;
    }
    hideBanner();
    voice.starting = true;
    updateVoiceUI();
    try {
      const st = await api("/api/voice/status");
      if (!st.ready) throw new Error(st.error || "voice tools are not available");
      await ensureMic();
    } catch (err) {
      voice.starting = false;
      showBanner("Voice unavailable: " + (err && err.message ? err.message : err));
      stopVoice(true);
      return;
    }
    voice.starting = false;
    if (state.mode === "one_shot") {
      state.mode = "chat";
      saveStore();
      updateModeUI();
      renderChat();
    }
    voice.enabled = true;
    voice.busy = false;
    voice.lastTranscript = "";
    els.voiceBar.classList.remove("hidden");
    if (!voice.timer) voice.timer = setInterval(voiceTick, 60);
    voiceResume();
  }

  function stopVoice(silent) {
    voice.enabled = false;
    voice.starting = false;
    voice.pttPressed = false;
    if (voice.abort) { try { voice.abort.abort(); } catch (_) { /* ignore */ } voice.abort = null; }
    if ("speechSynthesis" in window) { try { window.speechSynthesis.cancel(); } catch (_) { /* ignore */ } }
    if (voice.timer) { clearInterval(voice.timer); voice.timer = null; }
    if (voice.recorder) {
      const rec = voice.recorder;
      voice.recorder = null;
      voice.rec = null;
      try { rec.ondataavailable = null; rec.onstop = null; rec.onerror = null; if (rec.state !== "inactive") rec.stop(); } catch (_) { /* ignore */ }
    }
    if (voice.stream) {
      try { voice.stream.getTracks().forEach((t) => t.stop()); } catch (_) { /* ignore */ }
      voice.stream = null;
    }
    if (voice.audioCtx) {
      try { voice.audioCtx.close(); } catch (_) { /* ignore */ }
      voice.audioCtx = null;
    }
    voice.analyser = null;
    voice.data = null;
    voice.micReady = false;
    voice.busy = false;
    voice.state = "off";
    voice.speechFrames = 0;
    els.voiceBar.classList.add("hidden");
    els.pttBtn.classList.remove("active");
    updateVoiceUI();
    if (!silent) hideBanner();
  }

  function setVoiceMode(mode) {
    if (mode !== "ptt" && mode !== "auto") return;
    if (voice.mode === mode) return;
    voice.mode = mode;
    try { localStorage.setItem("thoth.voiceMode", mode); } catch (_) { /* ignore */ }
    if (voice.enabled && !voice.busy) {
      if (mode === "ptt") {
        if (voice.state === "listening" || voice.state === "recording") {
          if (voice.recorder && voice.rec && !voice.rec.manual) {
            const rec = voice.recorder;
            voice.recorder = null;
            voice.rec = null;
            try {
              rec.ondataavailable = null; rec.onstop = null; rec.onerror = null;
              if (rec.state !== "inactive") rec.stop();
            } catch (_) { /* ignore */ }
          }
          voice.state = "idle";
          voice.speechFrames = 0;
        }
      } else if (voice.state === "idle") {
        startVoiceListening();
      }
    }
    updateVoiceUI();
  }

  function pttStart(e) {
    if (e && e.cancelable) e.preventDefault();
    if (!voice.enabled || voice.busy) return;
    if (["transcribing", "thinking", "speaking"].includes(voice.state)) return;
    if (voice.state === "recording" && voice.rec && !voice.rec.manual) return;
    if (voice.state === "recording" && voice.rec && voice.rec.manual) return;
    voice.pttPressed = true;
    if (!voice.micReady) {
      ensureMic().then(() => {
        if (!voice.enabled || !voice.pttPressed || voice.busy || voice.recorder) return;
        els.pttBtn.classList.add("active");
        startRecording(true);
      }).catch((err) => {
        voice.pttPressed = false;
        showBanner("Microphone error: " + (err && err.message ? err.message : err));
      });
      return;
    }
    els.pttBtn.classList.add("active");
    startRecording(true);
  }

  function pttEnd(e) {
    if (e && e.cancelable) e.preventDefault();
    voice.pttPressed = false;
    els.pttBtn.classList.remove("active");
    if (voice.enabled && voice.state === "recording" && voice.rec && voice.rec.manual) stopRecording();
  }

  // ---- proposals ---------------------------------------------------------
  function findProposal(id) {
    for (const key of ["chat", "one_shot"]) {
      for (const msg of state.histories[key]) {
        const p = (msg.proposals || []).find((x) => x.id === id);
        if (p) return p;
      }
    }
    return null;
  }

  function updateProposalEverywhere(updated) {
    if (!updated) return;
    for (const key of ["chat", "one_shot"]) {
      for (const msg of state.histories[key]) {
        const list = msg.proposals || [];
        const i = list.findIndex((x) => x.id === updated.id);
        if (i >= 0) list[i] = { ...list[i], ...updated };
      }
    }
  }

  async function proposalAction(action, id) {
    const prop = findProposal(id);
    if (!prop || state.proposalBusy.has(id)) return;
    state.proposalBusy.add(id);
    try {
      const res = await api(`/api/proposals/${encodeURIComponent(id)}/${action}`, {
        method: "POST", body: JSON.stringify({}),
      });
      updateProposalEverywhere(res.proposal);
      saveStore();
      renderChat();
      refreshStatus();
    } catch (err) {
      showBanner(err.message || String(err));
    } finally {
      state.proposalBusy.delete(id);
    }
  }

  // ---- source viewer / search panel --------------------------------------
  async function openSourceViewer(kind, path, start, end, label) {
    const seq = ++state.sourceSeq;
    kind = kind || "vault";
    els.sourcePanel.classList.remove("hidden");
    els.sourceTitle.textContent = label || path;
    els.sourceMeta.textContent = "Loading…";
    els.sourceContent.textContent = "";
    try {
      if (kind === "library") {
        const params = new URLSearchParams({
          path, start_page: start || "1", end_page: end || "",
        });
        const data = await api("/api/library/read?" + params.toString());
        if (seq !== state.sourceSeq) return;
        els.sourceTitle.textContent = label || data.title || data.path;
        els.sourceMeta.textContent =
          `${data.path} · pages ${data.start_page}–${data.end_page} of ${data.total_pages}` +
          (data.title ? ` · ${data.title}` : "") +
          (data.truncated ? " · (truncated for viewing)" : "");
        els.sourceContent.textContent = data.text;
      } else {
        const params = new URLSearchParams({ path, start: start || "1", end: end || "" });
        const data = await api("/api/vault/read?" + params.toString());
        if (seq !== state.sourceSeq) return;
        els.sourceTitle.textContent = label || data.path;
        els.sourceMeta.textContent = `${data.path} · lines ${data.start_line}–${data.end_line} of ${data.total_lines}`;
        els.sourceContent.textContent = data.lines
          .map((l) => String(l.n).padStart(4, " ") + "| " + l.text).join("\n");
      }
    } catch (err) {
      if (seq !== state.sourceSeq) return;
      els.sourceMeta.textContent = "";
      els.sourceContent.textContent = "Could not load source: " + (err.message || err);
    }
  }

  function closeSourceViewer() {
    els.sourcePanel.classList.add("hidden");
  }

  // ---- logs & diagnostics panel ------------------------------------------
  function clientLogInfo() {
    const prof = currentProfile();
    const lines = [
      "",
      "=== Client environment ===",
      `Browser: ${navigator.userAgent || "unknown"}`,
      `Platform: ${navigator.platform || "unknown"}`,
      `Viewport: ${window.innerWidth || 0}x${window.innerHeight || 0}`,
      `Theme: ${state.theme}`,
      `Active profile: ${prof ? (prof.id || prof.name) : "(none)"}`,
      `Mode: ${state.mode}`,
      `Local time: ${new Date().toISOString()}`,
    ];
    return lines.join("\n") + "\n";
  }

  async function loadLogs() {
    els.logsStatus.textContent = "Loading…";
    els.logsOutput.textContent = "Loading…";
    try {
      const res = await api("/api/logs");
      state.logsText = String(res.text || "") + clientLogInfo();
      state.logsFilename = res.filename || "thoth-logs.txt";
      els.logsOutput.textContent = state.logsText;
      els.logsStatus.textContent = "Updated " + (res.generated_at || new Date().toLocaleTimeString());
    } catch (err) {
      state.logsText = "";
      els.logsOutput.textContent = "Could not load logs: " + ((err && err.message) || err);
      els.logsStatus.textContent = "";
    }
  }

  async function openLogsPanel() {
    els.logsPanel.classList.remove("hidden");
    await loadLogs();
  }

  function closeLogsPanel() {
    els.logsPanel.classList.add("hidden");
  }

  async function copyLogs() {
    if (!state.logsText) {
      els.logsStatus.textContent = "No logs loaded.";
      return;
    }
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(state.logsText);
        els.logsStatus.textContent = "Copied to clipboard";
        return;
      }
    } catch (_) { /* fall through */ }
    try {
      const ta = document.createElement("textarea");
      ta.value = state.logsText;
      ta.setAttribute("readonly", "true");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      els.logsStatus.textContent = ok ? "Copied to clipboard" : "Copy blocked — select the text manually";
    } catch (_) {
      els.logsStatus.textContent = "Copy blocked — select the text manually";
    }
  }

  function downloadLogs() {
    if (!state.logsText) {
      els.logsStatus.textContent = "No logs loaded.";
      return;
    }
    downloadText(state.logsFilename, state.logsText, "text/plain;charset=utf-8");
    els.logsStatus.textContent = "Downloaded " + state.logsFilename;
  }

  function searchPanelError(msg) {
    if (!msg) {
      els.searchError.textContent = "";
      els.searchError.classList.add("hidden");
    } else {
      els.searchError.textContent = msg;
      els.searchError.classList.remove("hidden");
    }
  }

  function renderIndexStats(index, library) {
    let text = "";
    if (!index) text = "vault index unavailable";
    else if (!index.exists) text = "vault index not built — press Reindex";
    else {
      const size = index.size_mb != null ? ` · ${index.size_mb} MB` : "";
      text = `Vault: ${index.files} files · ${index.chunks} chunks${size}`;
    }
    const lib = library || state.libraryStatus;
    if (lib) {
      if (!lib.exists) text += " · Library: not synced";
      else {
        const sem = lib.embedded ? ` (${lib.embedded} embedded)` : "";
        text += ` · Library: ${lib.docs} docs · ${lib.chunks} chunks${sem}`;
      }
    }
    els.indexStats.textContent = text;
  }

  function renderSearchResults(results) {
    els.searchResults.innerHTML = "";
    if (!results.length) {
      const p = document.createElement("p");
      p.className = "muted";
      p.textContent = "No matches.";
      els.searchResults.appendChild(p);
      return;
    }
    for (const r of results) {
      const kind = r.source || "vault";
      const loc = sourceLocationText(r);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "search-result";
      btn.dataset.sourceKind = kind;
      btn.dataset.sourcePath = r.path;
      btn.dataset.sourceStart = kind === "library" ? r.page_start : r.start_line;
      btn.dataset.sourceEnd = kind === "library" ? r.page_end : r.end_line;
      btn.dataset.sourceLabel = `${r.path}${loc ? " " + loc : ""}`;
      const path = document.createElement("div");
      path.className = "search-result-path";
      const badge = document.createElement("span");
      badge.className = "search-source-badge";
      badge.textContent = kind === "library" ? "Library" : "Vault";
      path.appendChild(badge);
      path.appendChild(document.createTextNode(
        `${r.path}${loc ? " " + loc : ""}` +
        (kind === "library" && r.title ? ` — ${r.title}` : "") +
        (r.heading ? ` — ${r.heading}` : "") +
        (kind === "library" && r.match ? ` (${r.match})` : "")
      ));
      const snip = document.createElement("div");
      snip.className = "search-result-snip";
      snip.textContent = r.snippet || "";
      btn.append(path, snip);
      els.searchResults.appendChild(btn);
    }
  }

  async function runSearch() {
    const q = els.searchInput.value.trim();
    const seq = ++state.searchSeq;
    if (!q) { els.searchResults.innerHTML = ""; return; }
    searchPanelError("");
    els.searchResults.textContent = "Searching…";
    try {
      const res = await api("/api/search?q=" + encodeURIComponent(q) + "&limit=12");
      if (seq !== state.searchSeq) return;
      state.searchResults = res.results || [];
      state.indexStatus = res.index || state.indexStatus;
      state.libraryStatus = res.library || state.libraryStatus;
      renderIndexStats(res.index, res.library);
      renderSearchResults(state.searchResults);
    } catch (err) {
      if (seq !== state.searchSeq) return;
      searchPanelError(err.message || String(err));
      els.searchResults.innerHTML = "";
    }
  }

  async function reindexVault() {
    searchPanelError("");
    els.reindexBtn.disabled = true;
    const old = els.reindexBtn.textContent;
    els.reindexBtn.textContent = "Reindexing…";
    try {
      const res = await api("/api/reindex", { method: "POST", body: JSON.stringify({}) });
      state.indexStatus = { exists: true, ...res };
      renderIndexStats(state.indexStatus, state.libraryStatus);
      if (els.searchInput.value.trim()) await runSearch();
    } catch (err) {
      searchPanelError(err.message || String(err));
    } finally {
      els.reindexBtn.disabled = false;
      els.reindexBtn.textContent = old;
    }
  }

  async function openSearchPanel() {
    els.searchPanel.classList.remove("hidden");
    searchPanelError("");
    showSearchTab("search");
    try {
      const st = await api("/api/status");
      state.indexStatus = st.index || null;
      state.libraryStatus = st.library || null;
      renderIndexStats(state.indexStatus, state.libraryStatus);
    } catch (_) { renderIndexStats(null, null); }
    els.searchInput.focus();
  }

  function showSearchTab(tab) {
    const search = tab !== "library";
    els.searchTabSearch.classList.toggle("active", search);
    els.searchTabLibrary.classList.toggle("active", !search);
    els.searchTabSearch.setAttribute("aria-pressed", search ? "true" : "false");
    els.searchTabLibrary.setAttribute("aria-pressed", search ? "false" : "true");
    els.searchPane.classList.toggle("hidden", !search);
    els.libraryPane.classList.toggle("hidden", search);
    if (!search) loadLibraryDocs();
  }

  async function loadLibraryDocs() {
    const seq = ++state.librarySeq;
    els.libraryDocs.textContent = "Loading…";
    try {
      const res = await api("/api/library/docs");
      if (seq !== state.librarySeq) return;
      const docs = res.docs || [];
      state.libraryStatus = res.status || state.libraryStatus;
      if (state.libraryStatus) renderIndexStats(state.indexStatus, state.libraryStatus);
      const lib = res.status || {};
      els.libraryStats.textContent = docs.length
        ? `${docs.length} docs · ${lib.chunks || 0} chunks · ${lib.embedded || 0} embedded · ${lib.indexed_at || ""}`
        : "Library is empty — use the local library ingest/index pipeline.";
      els.libraryDocs.innerHTML = "";
      for (const d of docs) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "search-result";
        btn.dataset.sourceKind = "library";
        btn.dataset.sourcePath = d.text_path;
        btn.dataset.sourceStart = "1";
        btn.dataset.sourceEnd = String(d.pages || 1);
        btn.dataset.sourceLabel = d.title || d.text_path;
        const path = document.createElement("div");
        path.className = "search-result-path";
        path.textContent = `${d.title} — ${d.collection} · ${d.pages} pages` +
          (d.image_count ? ` · ${d.image_count} images` : "") +
          (d.needs_ocr ? " · needs OCR" : "");
        const snip = document.createElement("div");
        snip.className = "search-result-snip";
        snip.textContent = d.source_file + (d.chars ? ` · ${d.chars} chars` : "");
        btn.append(path, snip);
        els.libraryDocs.appendChild(btn);
      }
    } catch (err) {
      if (seq !== state.librarySeq) return;
      els.libraryStats.textContent = "";
      els.libraryDocs.textContent = "Could not load library: " + (err.message || err);
    }
  }

  function closeSearchPanel() {
    els.searchPanel.classList.add("hidden");
  }

  // ---- build PDF panel ---------------------------------------------------
  const BUILD_TEMPLATE_FALLBACK = [
    { id: "rulebook", name: "Rulebook",
      description: "Rulebook house style: parchment pages, cover/TOC, rust callouts and ornaments." },
    { id: "general", name: "General",
      description: "Clean general document style for any Markdown: neutral headings, no cover or house-style ornaments." },
  ];

  function bookTemplateName(id) {
    const found = (state.bookTemplates || []).find((t) => t.id === id)
      || BUILD_TEMPLATE_FALLBACK.find((t) => t.id === id);
    return found ? found.name : (id || "");
  }

  function updateBuildTemplateHelp() {
    const tpl = (state.bookTemplates || []).find((t) => t.id === state.bookTemplate)
      || BUILD_TEMPLATE_FALLBACK.find((t) => t.id === state.bookTemplate);
    els.buildTemplateHelp.textContent = tpl ? (tpl.description || "") : "";
  }

  function renderBookTemplates(templates, defaultId) {
    const list = Array.isArray(templates) && templates.length ? templates : BUILD_TEMPLATE_FALLBACK;
    state.bookTemplates = list;
    let saved = null;
    try { saved = localStorage.getItem("thoth.buildTemplate"); } catch (_) { /* ignore */ }
    if (saved && list.some((t) => t.id === saved)) state.bookTemplate = saved;
    else if (defaultId && list.some((t) => t.id === defaultId) && !list.some((t) => t.id === state.bookTemplate)) state.bookTemplate = defaultId;
    else if (!list.some((t) => t.id === state.bookTemplate)) state.bookTemplate = defaultId && list.some((t) => t.id === defaultId) ? defaultId : list[0].id;
    els.buildTemplate.innerHTML = "";
    for (const t of list) {
      const opt = document.createElement("option");
      opt.value = t.id;
      opt.textContent = t.name || t.id;
      els.buildTemplate.appendChild(opt);
    }
    els.buildTemplate.value = state.bookTemplate;
    updateBuildTemplateHelp();
  }

  function selectBookTemplate(id) {
    if (!(state.bookTemplates || []).some((t) => t.id === id)) return;
    state.bookTemplate = id;
    try { localStorage.setItem("thoth.buildTemplate", id); } catch (_) { /* ignore */ }
    updateBuildTemplateHelp();
  }

  function buildError(message) {
    if (!message) {
      els.buildError.textContent = "";
      els.buildError.classList.add("hidden");
    } else {
      els.buildError.textContent = message;
      els.buildError.classList.remove("hidden");
    }
  }

  function renderBookFiles() {
    const q = (els.buildFilter.value || "").trim().toLowerCase();
    els.buildFiles.innerHTML = "";
    const files = state.bookFiles.filter((f) => !q || f.path.toLowerCase().includes(q));
    if (!files.length) {
      const p = document.createElement("p");
      p.className = "muted";
      p.style.padding = "8px";
      p.textContent = state.bookFiles.length ? "No matching files." : "No Markdown files found.";
      els.buildFiles.appendChild(p);
    }
    for (const f of files) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "build-file" + (f.path === state.bookSelected ? " selected" : "");
      btn.dataset.path = f.path;
      const p = document.createElement("div");
      p.className = "build-file-path";
      p.textContent = f.path;
      const meta = document.createElement("div");
      meta.className = "build-file-meta";
      meta.textContent = `${f.size_kb} KB · edited ${f.mtime}`;
      btn.append(p, meta);
      els.buildFiles.appendChild(btn);
    }
    updateBuildSelectionUI();
  }

  function updateBuildSelectionUI() {
    const f = state.bookFiles.find((x) => x.path === state.bookSelected);
    els.buildSelected.textContent = f ? f.path : "No file selected";
    const building = els.buildGo.dataset.busy === "1";
    els.buildGo.disabled = !f || building || !state.bookPdfReady;
    els.buildTemplate.disabled = building;
  }

  function selectBookFile(path) {
    state.bookSelected = path || null;
    renderBookFiles();
  }

  function renderRecentBuilds(builds) {
    els.buildRecent.innerHTML = "";
    if (!builds || !builds.length) {
      const p = document.createElement("p");
      p.className = "muted";
      p.textContent = "No builds yet.";
      els.buildRecent.appendChild(p);
      return;
    }
    for (const b of builds) {
      const item = document.createElement("div");
      item.className = "recent-item";
      const info = document.createElement("div");
      info.className = "recent-info";
      const name = document.createElement("div");
      name.className = "recent-name";
      name.textContent = b.filename || "PDF";
      const meta = document.createElement("div");
      meta.className = "recent-meta";
      const bits = [];
      if (b.template) bits.push(bookTemplateName(b.template) + " template");
      if (b.source) bits.push(b.source);
      if (b.pages) bits.push(`${b.pages} pages`);
      if (b.size_bytes) bits.push(`${Math.round(b.size_bytes / 1024)} KB`);
      if (b.built_at) bits.push(b.built_at);
      meta.textContent = bits.join(" · ");
      info.append(name, meta);
      const a = document.createElement("a");
      a.className = "btn btn-small recent-open";
      a.href = b.output_url || ("/api/book/pdf?file=" + encodeURIComponent(b.filename || ""));
      a.target = "_blank";
      a.rel = "noopener";
      a.textContent = "Open PDF";
      item.append(info, a);
      els.buildRecent.appendChild(item);
    }
  }

  async function openBuildPanel() {
    const seq = ++state.buildSeq;
    els.buildPanel.classList.remove("hidden");
    buildError("");
    els.buildStatus.classList.add("hidden");
    els.buildStatus.textContent = "";
    els.buildFilter.value = "";
    renderBookTemplates(state.bookTemplates, "rulebook");
    try {
      const [files, recent, status] = await Promise.all([
        api("/api/book/files"),
        api("/api/book/recent"),
        api("/api/status").catch(() => null),
      ]);
      if (seq !== state.buildSeq) return;
      if (status) {
        state.status = status;
        state.bookPdfReady = !(status.tools && status.tools.pdf && status.tools.pdf.ready === false);
        const pdfTip = status.tools && status.tools.pdf ? status.tools.pdf.message : "";
        if (!state.bookPdfReady) buildError((pdfTip || "PDF tools are not installed") + " — run `thoth setup` or install Pandoc and Tectonic to enable Build PDF.");
      } else {
        state.bookPdfReady = true;
      }
      state.bookFiles = files.files || [];
      renderBookTemplates(files.templates, files.default_template || "rulebook");
      if (files.output_rel) els.buildOutdir.textContent = files.output_rel;
      if (!state.bookSelected || !state.bookFiles.some((f) => f.path === state.bookSelected)) {
        const preferred = state.bookFiles.find((f) => f.path === "README.md") || state.bookFiles[0];
        state.bookSelected = preferred ? preferred.path : null;
      }
      state.bookRecent = recent.builds || [];
      renderBookFiles();
      renderRecentBuilds(state.bookRecent);
    } catch (err) {
      if (seq !== state.buildSeq) return;
      buildError(err.message || String(err));
    }
  }

  function closeBuildPanel() {
    els.buildPanel.classList.add("hidden");
    buildError("");
  }

  async function runBuild() {
    const path = state.bookSelected;
    if (!path) return;
    buildError("");
    els.buildStatus.className = "build-status";
    els.buildStatus.textContent = "Building PDF… this can take a few seconds.";
    els.buildStatus.classList.remove("hidden");
    els.buildGo.dataset.busy = "1";
    els.buildGo.textContent = "Building…";
    updateBuildSelectionUI();
    companion.build = "running";
    companion.buildReadout = "running";
    updateCompanionState();
    updateInstrumentReadouts();
    try {
      const template = state.bookTemplate || "rulebook";
      const res = await api("/api/book/build", {
        method: "POST", body: JSON.stringify({ path, template }),
      });
      const bits = [];
      if (res.template) bits.push(bookTemplateName(res.template) + " template");
      bits.push(res.filename);
      if (res.pages) bits.push(`${res.pages} pages`);
      if (res.elapsed_s != null) bits.push(`${res.elapsed_s}s`);
      els.buildStatus.className = "build-status ok";
      els.buildStatus.textContent = "Built " + bits.join(" · ") + " ";
      const a = document.createElement("a");
      a.href = res.output_url || ("/api/book/pdf?file=" + encodeURIComponent(res.filename));
      a.target = "_blank";
      a.rel = "noopener";
      a.textContent = "Open PDF";
      els.buildStatus.appendChild(a);
      const recent = await api("/api/book/recent");
      state.bookRecent = recent.builds || [];
      renderRecentBuilds(state.bookRecent);
      companion.build = "idle";
      companion.buildReadout = "ok";
      updateInstrumentReadouts();
      flashCompanion("happy", 1800);
    } catch (err) {
      els.buildStatus.className = "build-status err";
      els.buildStatus.textContent = err.message || String(err);
      buildError(err.message || String(err));
      companion.build = "idle";
      companion.buildReadout = "error";
      updateInstrumentReadouts();
      flashCompanion("error", 2400);
    } finally {
      els.buildGo.dataset.busy = "";
      els.buildGo.textContent = "Build PDF";
      updateBuildSelectionUI();
      companion.build = "idle";
      updateCompanionState();
    }
  }

  // ---- profiles panel ----------------------------------------------------
  function panelError(message) {
    if (!message) {
      els.panelError.textContent = "";
      els.panelError.classList.add("hidden");
    } else {
      els.panelError.textContent = message;
      els.panelError.classList.remove("hidden");
    }
  }

  function populateModelSelect() {
    els.pfModel.innerHTML = "";
    const models = state.models && state.models.length ? state.models : [];
    const byId = new Map(models.map((m) => [m.id, m]));
    const slots = state.modelSlots || {};
    const used = new Set();
    for (const slot of Object.keys(slots)) {
      const resolved = slots[slot];
      if (!byId.has(resolved)) continue;
      const opt = document.createElement("option");
      opt.value = slot;
      opt.textContent = `Slot: ${slot} (${byId.get(resolved).label || resolved})`;
      els.pfModel.appendChild(opt);
      used.add(resolved);
    }
    for (const m of models) {
      const opt = document.createElement("option");
      opt.value = m.id;
      opt.textContent = (m.label || m.id) + (used.has(m.id) ? "" : "");
      els.pfModel.appendChild(opt);
    }
  }

  function populateEditSelect(selected) {
    els.editProfileSelect.innerHTML = "";
    const blank = document.createElement("option");
    blank.value = "";
    blank.textContent = "(new profile)";
    els.editProfileSelect.appendChild(blank);
    for (const p of state.profiles) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.name || p.id;
      els.editProfileSelect.appendChild(opt);
    }
    els.editProfileSelect.value = selected || "";
  }

  const CARD_FIELDS = [
    "role", "appearance", "background", "personality", "voice", "goals",
    "relationships", "boundaries", "scenario", "first_message", "example_dialogue",
    "pov", "tense", "tone", "content_rating", "prose_style", "agency_rules",
    "continuity_notes", "tags", "alternate_greetings", "creator_notes",
    "archetype", "motifs", "writing_rules", "private_notes",
  ];
  const CARD_LIST_FIELDS = new Set(["tags", "alternate_greetings"]);

  function cardFieldEl(key) {
    return document.getElementById("pf-card-" + key);
  }

  function applyProfileTypeUI() {
    const character = els.pfKind.value === "character";
    els.pfCardFields.classList.toggle("hidden", !character);
  }

  async function loadSkillsRemote() {
    const res = await api("/api/skills");
    state.skills = res.skills || [];
  }

  async function loadToolsRemote() {
    const res = await api("/api/tools");
    state.tools = res.tools || [];
  }

  function selectedSkillIds() {
    return Array.from(els.pfSkills.querySelectorAll("input.skill-check:checked")).map((i) => i.value);
  }

  function selectedToolIds() {
    return Array.from(els.pfTools.querySelectorAll("input.tool-check:checked")).map((i) => i.value);
  }

  function renderSkills(selectedIds) {
    const selected = new Set(selectedIds || []);
    els.pfSkills.innerHTML = "";
    if (!state.skills.length) {
      const p = document.createElement("p");
      p.className = "muted small";
      p.textContent = "No skills found.";
      els.pfSkills.appendChild(p);
      return;
    }
    for (const sk of state.skills) {
      const row = document.createElement("div");
      row.className = "checklist-row";
      const label = document.createElement("label");
      label.className = "check checklist-main";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.className = "skill-check";
      cb.value = sk.id;
      cb.checked = selected.has(sk.id);
      const text = document.createElement("span");
      text.className = "checklist-text";
      const title = document.createElement("span");
      title.className = "checklist-title";
      const strong = document.createElement("strong");
      strong.textContent = sk.name || sk.id;
      const badge = document.createElement("span");
      badge.className = "badge skill-badge " + (sk.source || "user");
      badge.textContent = sk.source === "builtin" ? "built-in" : "custom";
      title.append(strong, badge);
      const desc = document.createElement("span");
      desc.className = "muted small checklist-desc";
      desc.textContent = sk.description || "";
      text.append(title, desc);
      if (sk.allowed_tools && sk.allowed_tools.length) {
        const tools = document.createElement("span");
        tools.className = "muted small checklist-tools";
        tools.textContent = "Allowed tools: " + sk.allowed_tools.join(", ");
        text.appendChild(tools);
      }
      label.append(cb, text);
      row.appendChild(label);
      if (sk.source === "user") {
        const actions = document.createElement("span");
        actions.className = "checklist-actions";
        const edit = document.createElement("button");
        edit.type = "button";
        edit.className = "btn btn-small";
        edit.textContent = "Edit";
        edit.dataset.skillEdit = sk.id;
        const del = document.createElement("button");
        del.type = "button";
        del.className = "btn btn-danger-outline btn-small";
        del.textContent = "Delete";
        del.dataset.skillDelete = sk.id;
        actions.append(edit, del);
        row.appendChild(actions);
      }
      els.pfSkills.appendChild(row);
    }
  }

  function renderTools(selectedIds) {
    const selected = selectedIds == null ? null : new Set(selectedIds);
    els.pfTools.innerHTML = "";
    if (!state.tools.length) {
      const p = document.createElement("p");
      p.className = "muted small";
      p.textContent = "No tools registered.";
      els.pfTools.appendChild(p);
      return;
    }
    for (const tool of state.tools) {
      const row = document.createElement("div");
      row.className = "checklist-row";
      const label = document.createElement("label");
      label.className = "check checklist-main";
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.className = "tool-check";
      cb.value = tool.id;
      cb.checked = selected == null ? true : selected.has(tool.id);
      const text = document.createElement("span");
      text.className = "checklist-text";
      const title = document.createElement("span");
      title.className = "checklist-title";
      const strong = document.createElement("strong");
      strong.textContent = tool.name || tool.id;
      const badge = document.createElement("span");
      badge.className = "badge tool-badge risk-" + (tool.risk || "read");
      badge.textContent = tool.risk || "read";
      title.append(strong, badge);
      const desc = document.createElement("span");
      desc.className = "muted small checklist-desc";
      desc.textContent = tool.description || "";
      text.append(title, desc);
      label.append(cb, text);
      row.appendChild(label);
      els.pfTools.appendChild(row);
    }
  }

  function fillForm(p) {
    els.pfName.value = p.name || "";
    els.pfDesc.value = p.description || "";
    els.pfModel.value = p.model || "";
    els.pfTemp.value = p.temperature != null ? p.temperature : 0.7;
    els.pfTopp.value = p.top_p != null ? p.top_p : 0.9;
    els.pfMax.value = p.max_tokens != null ? p.max_tokens : 1200;
    els.pfCtx.value = p.context != null ? p.context : 16384;
    els.pfThink.checked = Boolean(p.enable_thinking);
    els.pfPlanning.checked = Boolean(p.planning);
    els.pfPrompt.value = p.system_prompt || "";
    els.pfKind.value = p.kind === "character" ? "character" : "assistant";
    const card = p.card || {};
    for (const key of CARD_FIELDS) {
      const el = cardFieldEl(key);
      if (!el) continue;
      const val = card[key];
      if (CARD_LIST_FIELDS.has(key)) {
        if (Array.isArray(val)) el.value = val.join(key === "tags" ? ", " : "\n");
        else el.value = val || "";
      } else {
        el.value = val || "";
      }
    }
    renderSkills(p.skills || []);
    state.toolsUnrestricted = p.tools == null;
    renderTools(p.tools == null ? null : (p.tools || []));
    applyProfileTypeUI();
    els.pfSaved.textContent = "";
  }

  function newProfileForm() {
    profileLoadSeq += 1;
    state.editingId = null;
    const models = state.models || [];
    fillForm({
      name: "New profile", description: "", model: models[0] ? models[0].id : "",
      temperature: 0.7, top_p: 0.9, max_tokens: 1200, context: 16384,
      enable_thinking: false, planning: false, system_prompt: "", kind: "assistant",
      skills: [], tools: null, card: {},
    });
    els.editProfileSelect.value = "";
    els.deleteProfile.disabled = true;
  }

  async function loadProfileIntoForm(id) {
    panelError("");
    const seq = ++profileLoadSeq;
    if (!id) { newProfileForm(); return; }
    try {
      const prof = await api("/api/profiles/" + encodeURIComponent(id));
      if (seq !== profileLoadSeq) return;
      state.editingId = prof.id;
      fillForm(prof);
      els.deleteProfile.disabled = state.profiles.length <= 1;
    } catch (err) {
      if (seq !== profileLoadSeq) return;
      state.editingId = null;
      panelError(err.message || String(err));
    }
  }

  async function openProfilesPanel() {
    els.panel.classList.remove("hidden");
    panelError("");
    let loadFailed = false;
    const fail = (err) => { loadFailed = true; panelError(err.message || String(err)); };
    const loads = [ensureModelsLoaded().catch(fail)];
    loads.push(loadSkillsRemote().catch(fail));
    loads.push(loadToolsRemote().catch(fail));
    await Promise.all(loads);
    populateModelSelect();
    try {
      await loadProfiles();
    } catch (err) {
      fail(err);
    }
    state.profilesLoadError = loadFailed;
    els.saveProfile.disabled = loadFailed;
    const selected = state.profileId || (state.profiles[0] && state.profiles[0].id) || "";
    populateEditSelect(selected);
    await loadProfileIntoForm(selected);
  }

  function closeProfilesPanel() {
    els.panel.classList.add("hidden");
    panelError("");
  }

  function collectCard() {
    const card = {};
    for (const key of CARD_FIELDS) {
      const el = cardFieldEl(key);
      if (!el) continue;
      const raw = el.value || "";
      if (key === "tags") {
        const tags = raw.split(",").map((x) => x.trim()).filter(Boolean);
        if (tags.length) card.tags = tags;
      } else if (key === "alternate_greetings") {
        const lines = raw.split(/\n+/).map((x) => x.trim()).filter(Boolean);
        if (lines.length) card.alternate_greetings = lines;
      } else if (raw.trim()) {
        card[key] = raw;
      }
    }
    return card;
  }

  async function saveProfile() {
    if (state.profileSaving || state.profilesLoadError) return null;
    panelError("");
    els.pfSaved.textContent = "";
    const chosenTools = selectedToolIds();
    const toolsValue = (state.toolsUnrestricted && chosenTools.length === state.tools.length)
      ? null : chosenTools;
    const payload = {
      name: els.pfName.value.trim(),
      description: els.pfDesc.value.trim(),
      model: els.pfModel.value,
      temperature: Number(els.pfTemp.value),
      top_p: Number(els.pfTopp.value),
      max_tokens: Number(els.pfMax.value),
      context: Number(els.pfCtx.value),
      enable_thinking: els.pfThink.checked,
      planning: els.pfPlanning.checked,
      system_prompt: els.pfPrompt.value,
      kind: els.pfKind.value,
      skills: selectedSkillIds(),
      tools: toolsValue,
      card: collectCard(),
    };
    state.profileSaving = true;
    els.saveProfile.disabled = true;
    try {
      let result;
      if (state.editingId) {
        result = await api("/api/profiles/" + encodeURIComponent(state.editingId), {
          method: "PUT", body: JSON.stringify(payload),
        });
      } else {
        result = await api("/api/profiles", { method: "POST", body: JSON.stringify(payload) });
      }
      state.editingId = result.id;
      await loadProfiles();
      populateEditSelect(result.id);
      fillForm(result);
      els.deleteProfile.disabled = state.profiles.length <= 1;
      els.pfSaved.textContent = "Saved";
      updateModeUI();
      refreshStatus();
      return result;
    } catch (err) {
      panelError(err.message || String(err));
      return null;
    } finally {
      state.profileSaving = false;
      els.saveProfile.disabled = state.profilesLoadError;
    }
  }

  function downloadText(filename, content, mime) {
    const blob = new Blob([content], { type: mime || "text/plain" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  }

  async function exportProfile(fmt) {
    const result = await saveProfile();
    if (!result) return;
    try {
      const res = await api(`/api/profiles/${encodeURIComponent(result.id)}/export?format=${encodeURIComponent(fmt)}`);
      downloadText(res.filename, res.content, fmt === "md" ? "text/markdown" : "application/json");
      els.pfSaved.textContent = fmt === "md" ? "Exported Markdown" : "Exported JSON card";
    } catch (err) {
      panelError(err.message || String(err));
    }
  }

  function readFileAsDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(new Error("could not read file"));
      reader.readAsDataURL(file);
    });
  }

  async function importCharacterCard(file) {
    if (!file) return;
    panelError("");
    try {
      const dataUrl = await readFileAsDataUrl(file);
      const b64 = dataUrl.includes(",") ? dataUrl.split(",")[1] : dataUrl;
      const result = await api("/api/characters/import", {
        method: "POST",
        body: JSON.stringify({ filename: file.name, content_base64: b64 }),
      });
      state.editingId = result.id;
      await loadProfiles();
      populateEditSelect(result.id);
      fillForm(result);
      els.pfSaved.textContent = "Imported character card";
      updateModeUI();
      refreshStatus();
    } catch (err) {
      panelError(err.message || String(err));
    } finally {
      els.pfCardFile.value = "";
    }
  }

  async function importSkillSource() {
    if (state.skillImportBusy) return;
    const source = els.skillImportSource.value.trim();
    if (!source) {
      els.skillImportStatus.textContent = "Enter a folder, .zip path, or Git URL first.";
      return;
    }
    const selected = selectedSkillIds();
    state.skillImportBusy = true;
    els.skillImportStatus.textContent = "Importing…";
    try {
      const res = await api("/api/skills/import", {
        method: "POST", body: JSON.stringify({ source }),
      });
      await loadSkillsRemote();
      renderSkills(selected);
      els.skillImportSource.value = "";
      els.skillImportStatus.textContent = "Imported: " + (res.imported || []).join(", ");
    } catch (err) {
      els.skillImportStatus.textContent = "";
      panelError(err.message || String(err));
    } finally {
      state.skillImportBusy = false;
    }
  }

  async function saveSkillEditor() {
    if (state.skillSaveBusy) return;
    panelError("");
    const name = els.skName.value.trim().toLowerCase();
    const description = els.skDesc.value.trim();
    const body = els.skBody.value;
    const allowed = els.skAllowed.value.trim();
    if (!name || !description) {
      els.skStatus.textContent = "Name and description are required.";
      return;
    }
    const selected = selectedSkillIds();
    state.skillSaveBusy = true;
    els.skStatus.textContent = "Saving…";
    try {
      await api("/api/skills/" + encodeURIComponent(name), {
        method: "PUT",
        body: JSON.stringify({ name, description, body, allowed_tools: allowed }),
      });
      await loadSkillsRemote();
      if (!selected.includes(name)) selected.push(name);
      renderSkills(selected);
      els.skStatus.textContent = "Saved skill " + name;
    } catch (err) {
      els.skStatus.textContent = "";
      panelError(err.message || String(err));
    } finally {
      state.skillSaveBusy = false;
    }
  }

  async function editSkillIntoEditor(id) {
    panelError("");
    try {
      const sk = await api("/api/skills/" + encodeURIComponent(id));
      els.skName.value = sk.id;
      els.skDesc.value = sk.description || "";
      els.skAllowed.value = (sk.allowed_tools || []).join(" ");
      els.skBody.value = sk.body || "";
      const details = els.skSave.closest("details");
      if (details) details.open = true;
      els.skStatus.textContent = sk.source === "builtin"
        ? "Built-in skills are read-only. Change the name to save a custom copy."
        : "Editing " + sk.id;
    } catch (err) {
      panelError(err.message || String(err));
    }
  }

  async function deleteSkill(id) {
    if (state.skillImportBusy) return;
    if (!confirm(`Delete custom skill "${id}"?`)) return;
    panelError("");
    const selected = selectedSkillIds().filter((x) => x !== id);
    try {
      await api("/api/skills/" + encodeURIComponent(id), { method: "DELETE" });
      await loadSkillsRemote();
      renderSkills(selected);
      els.skillImportStatus.textContent = "Deleted " + id;
    } catch (err) {
      panelError(err.message || String(err));
    }
  }

  async function deleteProfile() {
    if (!state.editingId || state.profileSaving) return;
    const name = els.pfName.value.trim() || state.editingId;
    if (!confirm(`Delete profile "${name}"? This deletes its Markdown file from the vault.`)) return;
    panelError("");
    try {
      await api("/api/profiles/" + encodeURIComponent(state.editingId), { method: "DELETE" });
      state.editingId = null;
      await loadProfiles();
      const next = state.profileId || (state.profiles[0] && state.profiles[0].id) || "";
      populateEditSelect(next);
      await loadProfileIntoForm(next);
      els.pfSaved.textContent = "Deleted";
      updateModeUI();
      refreshStatus();
    } catch (err) {
      panelError(err.message || String(err));
    }
  }

  // ---- events ------------------------------------------------------------
  function bindEvents() {
    els.providerWarningContinue.addEventListener("click", () => finishProviderWarning(true));
    els.providerWarningCancel.addEventListener("click", () => finishProviderWarning(false));
    els.providerWarning.addEventListener("click", (e) => {
      if (e.target === els.providerWarning) finishProviderWarning(false);
    });
    els.send.addEventListener("click", sendMessage);
    els.stop.addEventListener("click", stopStreaming);
    els.input.addEventListener("input", autoResizeInput);
    els.input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        sendMessage();
      }
    });
    els.clearBtn.addEventListener("click", clearCurrent);
    els.brand.addEventListener("click", openThemesPanel);
    if (els.companion) els.companion.addEventListener("click", (e) => { e.stopPropagation(); flashCompanion("tap", 900); });
    els.themesClose.addEventListener("click", closeThemesPanel);
    els.themesPanel.addEventListener("click", (e) => {
      if (e.target === els.themesPanel) closeThemesPanel();
    });
    els.companionToggle.addEventListener("change", () => setCompanionVisibility(els.companionToggle.checked));
    els.statusBtn.addEventListener("click", () => {
      setStatusPopover(els.statusPopover.classList.contains("hidden"));
    });
    document.addEventListener("click", (e) => {
      if (els.statusPopover.classList.contains("hidden")) return;
      if (els.statusWrap.contains(e.target)) return;
      setStatusPopover(false);
    });
    els.voiceBtn.addEventListener("click", toggleVoice);
    els.voiceModePtt.addEventListener("click", () => setVoiceMode("ptt"));
    els.voiceModeAuto.addEventListener("click", () => setVoiceMode("auto"));
    els.pttBtn.addEventListener("pointerdown", pttStart);
    els.pttBtn.addEventListener("pointerup", pttEnd);
    els.pttBtn.addEventListener("pointercancel", pttEnd);
    els.pttBtn.addEventListener("pointerleave", pttEnd);
    els.pttBtn.addEventListener("keydown", (e) => {
      if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); pttStart(e); }
    });
    els.pttBtn.addEventListener("keyup", (e) => {
      if (e.key === " " || e.key === "Enter") { e.preventDefault(); pttEnd(e); }
    });
    window.addEventListener("beforeunload", () => stopVoice(true));

    els.profileSelect.addEventListener("change", () => {
      applyProfileSelection(els.profileSelect.value || null);
    });
    if (els.profileRotary) {
      els.profileRotary.addEventListener("click", () => cycleProfile(1));
    }
    els.modeChat.addEventListener("click", () => {
      if (state.streaming) return;
      state.mode = "chat";
      state.pendingAppend = null;
      syncAppendUI();
      saveStore();
      updateModeUI();
      renderChat();
    });
    els.modeOneShot.addEventListener("click", () => {
      if (state.streaming) return;
      state.mode = "one_shot";
      state.pendingAppend = null;
      syncAppendUI();
      saveStore();
      updateModeUI();
      renderChat();
    });
    if (els.modePhys) {
      els.modePhys.addEventListener("click", () => {
        if (state.streaming) return;
        state.mode = state.mode === "chat" ? "one_shot" : "chat";
        state.pendingAppend = null;
        syncAppendUI();
        saveStore();
        updateModeUI();
        renderChat();
      });
    }

    // chat delegation: sources and proposals
    els.chat.addEventListener("click", (e) => {
      const src = e.target.closest("[data-source-path]");
      if (src) {
        openSourceViewer(src.dataset.sourceKind || "vault", src.dataset.sourcePath,
                         src.dataset.sourceStart, src.dataset.sourceEnd,
                         src.dataset.sourceLabel);
        return;
      }
      const pbtn = e.target.closest("[data-proposal-action]");
      if (pbtn) {
        proposalAction(pbtn.dataset.proposalAction, pbtn.dataset.id);
      }
    });

    els.profilesBtn.addEventListener("click", openProfilesPanel);
    els.panelClose.addEventListener("click", closeProfilesPanel);
    els.editProfileSelect.addEventListener("change", () => {
      loadProfileIntoForm(els.editProfileSelect.value);
    });
    els.newProfile.addEventListener("click", newProfileForm);
    els.saveProfile.addEventListener("click", saveProfile);
    els.deleteProfile.addEventListener("click", deleteProfile);
    els.pfKind.addEventListener("change", applyProfileTypeUI);
    els.pfCardFile.addEventListener("change", () => importCharacterCard(els.pfCardFile.files[0]));
    els.pfExportCard.addEventListener("click", () => exportProfile("json"));
    els.pfExportMd.addEventListener("click", () => exportProfile("md"));
    els.skillImportBtn.addEventListener("click", importSkillSource);
    els.skSave.addEventListener("click", saveSkillEditor);
    els.pfSkills.addEventListener("click", (e) => {
      const edit = e.target.closest("[data-skill-edit]");
      if (edit) { editSkillIntoEditor(edit.dataset.skillEdit); return; }
      const del = e.target.closest("[data-skill-delete]");
      if (del) deleteSkill(del.dataset.skillDelete);
    });
    els.panel.addEventListener("click", (e) => {
      if (e.target === els.panel) closeProfilesPanel();
    });

    els.appendToggle.addEventListener("change", () => {
      syncAppendUI();
      if (els.appendToggle.checked) loadMarkdownFiles();
    });
    els.appendTarget.addEventListener("change", () => {
      state.appendTarget = els.appendTarget.value;
      try {
        if (state.appendTarget) localStorage.setItem("thoth.appendTarget", state.appendTarget);
        else localStorage.removeItem("thoth.appendTarget");
      } catch (_) { /* ignore */ }
    });
    els.appendCancelReview.addEventListener("click", () => {
      state.pendingAppend = null;
      syncAppendUI();
      showBanner("Pending append review cancelled.");
    });
    els.saveLogBtn.addEventListener("click", saveLog);

    els.searchBtn.addEventListener("click", openSearchPanel);
    els.searchClose.addEventListener("click", closeSearchPanel);
    els.searchForm.addEventListener("submit", (e) => { e.preventDefault(); runSearch(); });
    els.reindexBtn.addEventListener("click", reindexVault);
    els.searchResults.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-source-path]");
      if (btn) openSourceViewer(btn.dataset.sourceKind || "vault", btn.dataset.sourcePath,
                                btn.dataset.sourceStart, btn.dataset.sourceEnd,
                                btn.dataset.sourceLabel);
    });
    els.libraryDocs.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-source-path]");
      if (btn) openSourceViewer("library", btn.dataset.sourcePath,
                                btn.dataset.sourceStart, btn.dataset.sourceEnd,
                                btn.dataset.sourceLabel);
    });
    els.searchTabSearch.addEventListener("click", () => showSearchTab("search"));
    els.searchTabLibrary.addEventListener("click", () => showSearchTab("library"));
    els.searchPanel.addEventListener("click", (e) => {
      if (e.target === els.searchPanel) closeSearchPanel();
    });
    els.logsBtn.addEventListener("click", openLogsPanel);
    els.logsClose.addEventListener("click", closeLogsPanel);
    els.logsRefresh.addEventListener("click", loadLogs);
    els.logsCopy.addEventListener("click", copyLogs);
    els.logsDownload.addEventListener("click", downloadLogs);
    els.logsPanel.addEventListener("click", (e) => {
      if (e.target === els.logsPanel) closeLogsPanel();
    });
    els.buildBtn.addEventListener("click", openBuildPanel);
    els.buildClose.addEventListener("click", closeBuildPanel);
    els.buildTemplate.addEventListener("change", () => selectBookTemplate(els.buildTemplate.value));
    els.buildFilter.addEventListener("input", renderBookFiles);
    els.buildFiles.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-path]");
      if (btn) selectBookFile(btn.dataset.path);
    });
    els.buildGo.addEventListener("click", runBuild);
    els.buildPanel.addEventListener("click", (e) => {
      if (e.target === els.buildPanel) closeBuildPanel();
    });
    els.sourceClose.addEventListener("click", closeSourceViewer);
    els.sourcePanel.addEventListener("click", (e) => {
      if (e.target === els.sourcePanel) closeSourceViewer();
    });

    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      if (!els.providerWarning.classList.contains("hidden")) { finishProviderWarning(false); return; }
      if (!els.statusPopover.classList.contains("hidden")) setStatusPopover(false);
      else if (!els.themesPanel.classList.contains("hidden")) closeThemesPanel();
      else if (!els.sourcePanel.classList.contains("hidden")) closeSourceViewer();
      else if (!els.logsPanel.classList.contains("hidden")) closeLogsPanel();
      else if (!els.buildPanel.classList.contains("hidden")) closeBuildPanel();
      else if (!els.searchPanel.classList.contains("hidden")) closeSearchPanel();
      else if (!els.panel.classList.contains("hidden")) closeProfilesPanel();
    });
    window.addEventListener("focus", () => {
      if (state.streaming) return;
      refreshStatus();
      loadProfiles().then(() => { renderProfileSelect(); updateModeUI(); }).catch(() => {});
    });
  }

  async function init() {
    loadStore();
    for (const key of ["chat", "one_shot"]) {
      if (!state.conversationIds[key]) state.conversationIds[key] = newConversationId();
    }
    applyTheme(state.theme, { persist: false });
    els.companionToggle.checked = state.showCompanion;
    try {
      const vm = localStorage.getItem("thoth.voiceMode");
      if (vm === "ptt" || vm === "auto") voice.mode = vm;
    } catch (_) { /* ignore */ }
    bindEvents();
    setupProfileDrumObserver();
    updateVoiceUI();
    updateCompanionState();
    updateInstrumentReadouts();
    updateModeUI();
    autoResizeInput();
    renderChat();
    syncAppendUI();
    startStatusPolling();
    try {
      await loadProfiles();
    } catch (err) {
      showBanner("Could not load profiles: " + (err.message || err));
    }
    maybeSeedGreeting(currentProfile());
    updateModeUI();
    await refreshStatus();
  }

  init();
})();
