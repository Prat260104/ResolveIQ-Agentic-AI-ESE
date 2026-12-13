/* ResolveIQ Frontend Controller
 * Authentic Enterprise IT Copilot workspace:
 * - Clean JWT Auth + Demo Role selector + Self-registration
 * - 10 cohesive sidebar views with .view.active routing
 * - SSE Chat streaming with AbortController Stop/Esc cancel
 * - Citations Inspector + Live Reasoning Trace pipeline & confidence bar
 * - Support Tickets + Detail Drawer + Triage Kanban Board
 * - Knowledge Base (Inspect, Upload, Re-index, Compare Diff, Hybrid Retrieval Test)
 * - HITL Approvals Queue, Analytics & Knowledge Gaps, Users & RBAC, Audit CSV, System & Eval
 */
(() => {
  "use strict";

  const state = {
    token: localStorage.getItem("resolveiq_token") || "",
    user: null,
    threadId: null,
    activeView: "home",
    abortController: null,
    isStreaming: false,
    charts: { source: null, category: null },
    kbCache: [],
  };

  const VIEW_TITLES = {
    home: "Overview",
    chat: "AI Copilot",
    requests: "Support Tickets",
    knowledge: "Knowledge Base",
    inbox: "Triage Board",
    approvals: "Approvals Queue",
    insights: "Analytics & Gaps",
    users: "Users & RBAC",
    audit: "Audit Log",
    eval: "System & Eval",
  };

  const $ = (id) => document.getElementById(id);
  const qs = (sel, root = document) => root.querySelector(sel);
  const qsa = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(message, type = "info") {
    let container = $("toastContainer");
    if (!container) {
      container = document.createElement("div");
      container.id = "toastContainer";
      container.style.cssText =
        "position:fixed;bottom:20px;right:20px;z-index:9999;display:flex;flex-direction:column;gap:8px;max-width:360px;";
      document.body.appendChild(container);
    }
    const toast = document.createElement("div");
    const bg =
      type === "error"
        ? "#dc2626"
        : type === "success"
          ? "#0f766e"
          : "#1e293b";
    toast.style.cssText = `background:${bg};color:#fff;padding:10px 14px;border-radius:8px;font-size:13px;font-weight:500;box-shadow:0 8px 24px rgba(0,0,0,.22);border:1px solid rgba(255,255,255,.15);`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 3600);
  }

  async function apiFetch(url, options = {}) {
    const headers = new Headers(options.headers || {});
    if (state.token) {
      headers.set("Authorization", `Bearer ${state.token}`);
    }
    if (
      options.body &&
      !(options.body instanceof FormData) &&
      !headers.has("Content-Type")
    ) {
      headers.set("Content-Type", "application/json");
    }
    const resp = await fetch(url, { ...options, headers });
    if (resp.status === 401 && !url.includes("/api/auth/")) {
      logout(true);
      throw new Error("Session expired. Please sign in again.");
    }
    const ct = resp.headers.get("content-type") || "";
    const data = ct.includes("application/json") ? await resp.json() : await resp.text();
    if (!resp.ok) {
      const msg =
        (data && typeof data === "object" && (data.detail || data.message)) ||
        `Request failed (${resp.status})`;
      throw new Error(msg);
    }
    return data;
  }

  /* ── Theme Toggle ────────────────────────────────────────────────────── */
  function initTheme() {
    const saved = localStorage.getItem("resolveiq_theme") || "light";
    applyTheme(saved);
    $("themeToggleBtn")?.addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme") || "light";
      applyTheme(current === "dark" ? "light" : "dark");
    });
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("resolveiq_theme", theme);
    if ($("themeIcon")) $("themeIcon").textContent = theme === "dark" ? "☀" : "☾";
    if ($("themeLabel")) $("themeLabel").textContent = theme === "dark" ? "Light" : "Dark";
  }

  /* ── Health Indicator ────────────────────────────────────────────────── */
  async function checkHealth() {
    const pill = $("providerStatus");
    if (!pill) return;
    try {
      const h = await apiFetch("/api/health");
      pill.textContent = `● ${String(h.llm_provider || "ready").toUpperCase()} · ${String(h.vectorstore_provider || "kb").toUpperCase()}`;
      pill.title = `${h.service || "ResolveIQ"} v${h.version || "1"} (${h.embedding_provider})`;
    } catch {
      pill.textContent = "● Offline";
    }
  }

  /* ── Auth ────────────────────────────────────────────────────────────── */
  function initAuth() {
    const tabIn = $("tabBtnSignIn");
    const tabUp = $("tabBtnSignUp");
    const formIn = $("loginForm");
    const formUp = $("registerForm");

    if (tabIn && tabUp && formIn && formUp) {
      tabIn.addEventListener("click", () => {
        tabIn.classList.add("active");
        tabUp.classList.remove("active");
        formIn.classList.remove("hidden");
        formUp.classList.add("hidden");
      });
      tabUp.addEventListener("click", () => {
        tabUp.classList.add("active");
        tabIn.classList.remove("active");
        formUp.classList.remove("hidden");
        formIn.classList.add("hidden");
      });
    }

    formIn?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const username = ($("loginUsername")?.value || "").trim();
      const password = $("loginPassword")?.value || "";
      if (!username || !password) return showToast("Enter username and password", "error");
      await performLogin(username, password);
    });

    formUp?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const payload = {
        full_name: ($("regFullName")?.value || "").trim(),
        username: ($("regUsername")?.value || "").trim(),
        email: ($("regEmail")?.value || "").trim(),
        department: ($("regDepartment")?.value || "General").trim(),
        password: $("regPassword")?.value || "",
      };
      try {
        const data = await apiFetch("/api/auth/register", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        completeAuth(data);
        showToast("Account created and signed in", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    $("guestLoginBtn")?.addEventListener("click", () =>
      performLogin("alex.employee", "demo123")
    );

    qsa(".demo-role-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const u = btn.dataset.user;
        const p = btn.dataset.pass;
        if (u && p) performLogin(u, p);
      });
    });

    $("logoutBtn")?.addEventListener("click", () => logout(false));
  }

  async function performLogin(username, password) {
    try {
      const data = await apiFetch("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      completeAuth(data);
      showToast(`Signed in as ${data.user.full_name || data.user.username}`, "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function completeAuth(data) {
    state.token = data.access_token;
    state.user = data.user;
    localStorage.setItem("resolveiq_token", state.token);
    localStorage.setItem("resolveiq_user", JSON.stringify(state.user));
    enterAppShell();
  }

  function resetChatUI() {
    if (state.isStreaming && state.abortController) {
      state.abortController.abort();
      state.abortController = null;
    }
    setStreamingUI(false);
    state.threadId = null;
    const box = $("chatMessages");
    if (box) {
      qsa(".msg-card", box).forEach((n) => n.remove());
      $("emptyState")?.classList.remove("hidden");
    }
    if ($("questionInput")) $("questionInput").value = "";
    resetPipelineUI();
  }

  function logout(silent = false) {
    resetChatUI();
    state.token = "";
    state.user = null;
    state.kbCache = [];
    updatePendingBadgeCount(0);
    localStorage.removeItem("resolveiq_token");
    localStorage.removeItem("resolveiq_user");
    $("appShell")?.classList.add("hidden");
    $("loginView")?.classList.remove("hidden");
    if (!silent) showToast("Signed out");
  }

  function enterAppShell() {
    if (!state.user) return;
    resetChatUI();
    $("loginView")?.classList.add("hidden");
    $("appShell")?.classList.remove("hidden");

    const role = state.user.role || "employee";
    const isAgentOrAdmin = role === "it_agent" || role === "admin";
    const isAdmin = role === "admin";

    if ($("userName")) $("userName").textContent = state.user.full_name || state.user.username;
    if ($("userRoleBadge")) $("userRoleBadge").textContent = role.toUpperCase();
    if ($("userMetaSub")) {
      $("userMetaSub").textContent = `${state.user.department || "IT"} · @${state.user.username}`;
    }

    qsa(".agent-or-admin").forEach((el) => el.classList.toggle("hidden", !isAgentOrAdmin));
    qsa(".admin-strict").forEach((el) => el.classList.toggle("hidden", !isAdmin));

    checkHealth();
    switchView("home");
    refreshPendingBadge();
  }

  /* ── Navigation & Routing ────────────────────────────────────────────── */
  function initNavigation() {
    qsa("[data-view]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const view = btn.getAttribute("data-view");
        if (view) switchView(view);
        $("sidebar")?.classList.remove("open");
      });
    });

    qsa("[data-go]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const view = btn.getAttribute("data-go");
        if (view) switchView(view);
      });
    });

    $("mobileMenuBtn")?.addEventListener("click", () => {
      $("sidebar")?.classList.toggle("open");
    });
  }

  function switchView(view) {
    if (!VIEW_TITLES[view]) view = "home";
    state.activeView = view;

    qsa(".nav-item").forEach((el) => {
      el.classList.toggle("active", el.getAttribute("data-view") === view);
    });
    qsa(".view").forEach((section) => {
      section.classList.toggle("active", section.id === `view-${view}`);
    });
    if ($("viewTitle")) $("viewTitle").textContent = VIEW_TITLES[view];

    switch (view) {
      case "home":
        loadOverview();
        break;
      case "requests":
        loadTickets();
        break;
      case "knowledge":
        loadKnowledge();
        break;
      case "inbox":
        loadKanban();
        break;
      case "approvals":
        loadApprovals();
        break;
      case "insights":
        loadInsights();
        break;
      case "users":
        loadUsers();
        break;
      case "audit":
        loadAudit();
        break;
      case "eval":
        loadSettings();
        break;
      default:
        break;
    }
  }

  /* ── Overview ────────────────────────────────────────────────────────── */
  async function loadOverview() {
    const role = state.user?.role || "employee";
    if ($("homeRoleStamp")) $("homeRoleStamp").textContent = `${role.toUpperCase()} WORKSPACE`;
    if ($("homeGreeting")) {
      const first = (state.user?.full_name || state.user?.username || "User").split(" ")[0];
      $("homeGreeting").textContent = `Welcome back, ${first}`;
    }
    if ($("homeSubline")) {
      $("homeSubline").textContent =
        `${state.user?.department || "Enterprise IT"} · Role-aware IT support workspace`;
    }

    // Build role-appropriate Quick Actions
    const shortcuts = [
      { label: "Ask IT Copilot a question", hint: "AI Copilot →", action: () => switchView("chat") },
      { label: "Browse ACL-filtered IT Knowledge Base", hint: "Knowledge Base →", action: () => switchView("knowledge") },
      { label: "Submit or track support tickets", hint: "Support Tickets →", action: () => switchView("requests") },
    ];
    if (role === "it_agent" || role === "admin") {
      shortcuts.push({
        label: "Review pending HITL approvals & triage board",
        hint: "Approvals →",
        action: () => switchView("approvals"),
      });
    }
    if (role === "admin") {
      shortcuts.push({
        label: "Run 22-case golden evaluation & tune RAG",
        hint: "System & Eval →",
        action: () => switchView("eval"),
      });
    }

    const scBox = $("homeShortcuts");
    if (scBox) {
      scBox.innerHTML = shortcuts
        .map(
          (s, idx) => `
          <button type="button" class="shortcut-btn" data-sc="${idx}">
            <span>${escapeHtml(s.label)}</span>
            <span class="mono-sm muted">${escapeHtml(s.hint)}</span>
          </button>`
        )
        .join("");
      scBox.querySelectorAll("[data-sc]").forEach((btn) => {
        btn.addEventListener("click", () => shortcuts[Number(btn.getAttribute("data-sc"))]?.action());
      });
    }

    try {
      const ov = await apiFetch("/api/overview");
      const kpis = [
        { label: "Accessible Docs", value: ov.accessible_policies ?? 0, tone: "" },
        { label: "My Conversations", value: ov.my_conversations ?? 0, tone: "" },
        { label: "My Open Tickets", value: ov.my_tickets ?? 0, tone: "accent" },
        { label: "Pending Approvals", value: ov.pending_approvals ?? 0, tone: "warn" },
        { label: "Open Escalations", value: ov.open_escalations ?? 0, tone: "" },
        { label: "Avg Groundedness", value: `${ov.avg_confidence_pct ?? 0}%`, tone: "good" },
      ];
      const strip = $("homeKpiStrip");
      if (strip) {
        strip.innerHTML = kpis
          .map(
            (k) => `
            <div class="kpi-card ${k.tone}">
              <div class="kpi-label">${escapeHtml(k.label)}</div>
              <div class="kpi-value">${escapeHtml(k.value)}</div>
            </div>`
          )
          .join("");
      }

      const actBox = $("homeRecentActivity");
      if (actBox) {
        const threads = ov.recent_threads || [];
        if (!threads.length) {
          actBox.innerHTML = `<div class="muted small">No recent conversations yet. Open AI Copilot to ask your first IT question.</div>`;
        } else {
          actBox.innerHTML = threads
            .map(
              (t) => `
              <div class="activity-row">
                <div class="activity-title">${escapeHtml((t.content || "").slice(0, 95))}</div>
                <div class="mono-sm muted">${escapeHtml(t.thread_id || "")} · ${escapeHtml((t.created_at || "").slice(0, 16))}</div>
              </div>`
            )
            .join("");
        }
      }

      const auditPreview = $("homeAuditPreview");
      const auditRows = $("homeAuditRows");
      const recentAudit = ov.recent_audit || [];
      if (auditPreview && auditRows) {
        if (recentAudit.length) {
          auditPreview.classList.remove("hidden");
          auditRows.innerHTML = recentAudit
            .map(
              (a) =>
                `<div class="audit-mini-row">#${escapeHtml(a.id)} · ${escapeHtml(a.event_type)} · ${escapeHtml(a.user)} (${escapeHtml(a.source_used || "-")})</div>`
            )
            .join("");
        } else {
          auditPreview.classList.add("hidden");
        }
      }
      updatePendingBadgeCount(ov.pending_approvals ?? 0);
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function refreshPendingBadge() {
    if (!state.user || state.user.role === "employee") return;
    try {
      const data = await apiFetch("/api/approvals");
      const pending = (data.approvals || []).filter((a) => a.status === "pending").length;
      updatePendingBadgeCount(pending);
    } catch {
      // ignore quietly
    }
  }

  function updatePendingBadgeCount(count) {
    const badge = $("pendingBadge");
    if (!badge) return;
    badge.textContent = String(count);
    badge.classList.toggle("hidden", !count);
  }

  /* ── AI Copilot Chat, SSE Stream & Stop/Cancel ───────────────────────── */
  function initChat() {
    $("evidenceToggleBtn")?.addEventListener("click", () => {
      $("view-chat")?.classList.toggle("panel-hidden");
    });

    $("clearThreadBtn")?.addEventListener("click", () => {
      resetChatUI();
      showToast("Started a fresh conversation");
    });

    qsa(".prompt-chip[data-q]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const q = btn.getAttribute("data-q") || "";
        if ($("questionInput")) $("questionInput").value = q;
        submitChatQuestion(q);
      });
    });

    qsa(".panel-tab[data-ptab]").forEach((tab) => {
      tab.addEventListener("click", () => {
        const target = tab.getAttribute("data-ptab");
        qsa(".panel-tab[data-ptab]").forEach((t) =>
          t.classList.toggle("active", t === tab)
        );
        $("ptab-passport")?.classList.toggle("hidden", target !== "passport");
        $("ptab-trace")?.classList.toggle("hidden", target !== "trace");
      });
    });

    const input = $("questionInput");
    input?.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        const val = input.value.trim();
        if (val && !state.isStreaming) submitChatQuestion(val);
      }
    });

    $("chatForm")?.addEventListener("submit", (e) => {
      e.preventDefault();
      const val = ($("questionInput")?.value || "").trim();
      if (val && !state.isStreaming) submitChatQuestion(val);
    });

    $("stopBtn")?.addEventListener("click", stopChatStream);
  }

  function stopChatStream() {
    if (state.abortController) {
      state.abortController.abort();
      state.abortController = null;
    }
    setStreamingUI(false);
    showToast("Stopped active response");
  }

  function setStreamingUI(active) {
    state.isStreaming = active;
    $("sendBtn")?.classList.toggle("hidden", active);
    $("stopBtn")?.classList.toggle("hidden", !active);
    if ($("questionInput")) $("questionInput").disabled = active;
  }

  function resetPipelineUI() {
    ["node-guard", "node-route", "node-retrieve", "node-verify", "node-act"].forEach((id) => {
      $(id)?.classList.remove("done");
    });
    if ($("traceTimeline")) {
      $("traceTimeline").innerHTML = `<div class="muted small">Live LangGraph execution timeline will stream here.</div>`;
    }
    if ($("passportList")) {
      $("passportList").innerHTML =
        `<div class="muted small">Ask a question to inspect retrieved source documents, sections, ACL tags, and snippets.</div>`;
    }
    if ($("citeCountBadge")) $("citeCountBadge").textContent = "0";
    if ($("traceSourceBadge")) $("traceSourceBadge").textContent = "IDLE";
    if ($("statConfidence")) $("statConfidence").textContent = "—";
    if ($("statLatency")) $("statLatency").textContent = "—";
    if ($("statIntent")) $("statIntent").textContent = "—";
    if ($("statUrgency")) $("statUrgency").textContent = "—";
    if ($("gaugeFill")) $("gaugeFill").style.width = "0%";
  }

  function highlightPipelineStage(stage) {
    const s = String(stage || "").toLowerCase();
    const map = [
      ["guard", "node-guard"],
      ["route", "node-route"],
      ["retriev", "node-retrieve"],
      ["grade", "node-retrieve"],
      ["web", "node-retrieve"],
      ["verif", "node-verify"],
      ["ground", "node-verify"],
      ["tool", "node-act"],
      ["approv", "node-act"],
      ["escalat", "node-act"],
    ];
    for (const [key, nodeId] of map) {
      if (s.includes(key)) $(nodeId)?.classList.add("done");
    }
  }

  function renderMarkdown(text) {
    let html = escapeHtml(text || "");
    html = html.replace(/```([\s\S]*?)```/g, (_, code) => {
      return `<pre class="code-block"><code>${code.trim()}</code></pre>`;
    });
    html = html.replace(/`([^`]+)`/g, "<code>$1</code>");
    html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    html = html.replace(/\[(\d+)\]/g, `<span class="cite-pin">[$1]</span>`);
    html = html.replace(/\n/g, "<br>");
    return html;
  }

  function appendUserBubble(text) {
    $("emptyState")?.classList.add("hidden");
    const box = $("chatMessages");
    if (!box) return;
    const card = document.createElement("div");
    card.className = "msg-card msg-user";
    card.innerHTML = `<div class="msg-meta"><span>YOU</span></div><div class="msg-body">${escapeHtml(text)}</div>`;
    box.appendChild(card);
    box.scrollTop = box.scrollHeight;
  }

  function createAssistantPlaceholder() {
    const box = $("chatMessages");
    if (!box) return null;
    const card = document.createElement("div");
    card.className = "msg-card msg-assistant";
    card.innerHTML = `
      <div class="msg-meta">
        <span>RESOLVEIQ COPILOT</span>
        <span class="msg-badges"></span>
      </div>
      <div class="msg-body"><span class="muted">Retrieving &amp; verifying grounded evidence…</span></div>
      <div class="msg-actions hidden"></div>
    `;
    box.appendChild(card);
    box.scrollTop = box.scrollHeight;
    return card;
  }

  async function submitChatQuestion(question) {
    if (!question) return;
    if ($("questionInput")) $("questionInput").value = "";
    appendUserBubble(question);
    const assistantCard = createAssistantPlaceholder();
    resetPipelineUI();
    if ($("traceTimeline")) $("traceTimeline").innerHTML = "";
    setStreamingUI(true);

    const controller = new AbortController();
    state.abortController = controller;

    let fullText = "";
    const bodyEl = assistantCard ? qs(".msg-body", assistantCard) : null;
    const badgesEl = assistantCard ? qs(".msg-badges", assistantCard) : null;
    const actionsEl = assistantCard ? qs(".msg-actions", assistantCard) : null;

    try {
      const resp = await fetch("/api/chat/stream", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${state.token}`,
        },
        body: JSON.stringify({ question, thread_id: state.threadId }),
        signal: controller.signal,
      });

      if (!resp.ok) {
        const errText = await resp.text();
        throw new Error(errText || `HTTP ${resp.status}`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let currentEvent = "message";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const rawLine of lines) {
          const line = rawLine.trimEnd();
          if (!line || line.startsWith(":")) continue;
          if (line.startsWith("event:")) {
            currentEvent = line.slice(6).trim();
            continue;
          }
          if (line.startsWith("data:")) {
            const payloadStr = line.slice(5).trim();
            if (!payloadStr) continue;
            let payload;
            try {
              payload = JSON.parse(payloadStr);
            } catch {
              continue;
            }

            if (currentEvent === "trace") {
              appendTraceStep(payload);
              highlightPipelineStage(payload.stage);
            } else if (currentEvent === "token") {
              fullText += payload.text || "";
              if (bodyEl) bodyEl.innerHTML = renderMarkdown(fullText);
              const msgBox = $("chatMessages");
              if (msgBox) msgBox.scrollTop = msgBox.scrollHeight;
            } else if (currentEvent === "done") {
              finalizeAssistantCard(assistantCard, bodyEl, badgesEl, actionsEl, payload, question);
            } else if (currentEvent === "error") {
              if (bodyEl) {
                bodyEl.innerHTML = `<span class="error-text">${escapeHtml(payload.detail || "Workflow error")}</span>`;
              }
            }
          }
        }
      }
    } catch (err) {
      if (err.name === "AbortError") {
        if (bodyEl) bodyEl.innerHTML += `<div class="muted small" style="margin-top:6px;">[Cancelled by user]</div>`;
      } else {
        if (bodyEl) bodyEl.innerHTML = `<span class="error-text">${escapeHtml(err.message)}</span>`;
        showToast(err.message, "error");
      }
    } finally {
      state.abortController = null;
      setStreamingUI(false);
    }
  }

  function appendTraceStep(step) {
    const timeline = $("traceTimeline");
    if (!timeline) return;
    const div = document.createElement("div");
    div.className = "trace-step";
    div.innerHTML = `
      <div class="trace-head">
        <strong>${escapeHtml(step.stage || "Step")}</strong>
        <span class="mono-sm muted">${escapeHtml(step.duration_ms ?? 0)} ms</span>
      </div>
      <div class="trace-detail">${escapeHtml(step.detail || step.status || "")}</div>
    `;
    timeline.appendChild(div);
  }

  function finalizeAssistantCard(card, bodyEl, badgesEl, actionsEl, data, question) {
    if (data.thread_id) state.threadId = data.thread_id;
    const answerText = data.answer || "";
    if (bodyEl) bodyEl.innerHTML = renderMarkdown(answerText);

    const confPct = Math.round((Number(data.confidence) || 0) * 100);
    const srcLabel = String(data.source_used || "kb").toUpperCase();

    if (badgesEl) {
      badgesEl.innerHTML = `
        <span class="badge badge-teal">${escapeHtml(srcLabel)}</span>
        <span class="badge badge-neutral">${confPct}% CONF</span>
      `;
    }

    if ($("traceSourceBadge")) $("traceSourceBadge").textContent = srcLabel;
    if ($("statConfidence")) $("statConfidence").textContent = `${confPct}%`;
    if ($("statLatency")) $("statLatency").textContent = `${data.latency_ms ?? 0} ms`;
    if ($("statIntent")) $("statIntent").textContent = data.intent || "—";
    if ($("statUrgency")) $("statUrgency").textContent = data.urgency || "low";
    if ($("gaugeFill")) $("gaugeFill").style.width = `${Math.max(0, Math.min(100, confPct))}%`;

    const citations = data.citations || [];
    if ($("citeCountBadge")) $("citeCountBadge").textContent = String(citations.length);
    const passport = $("passportList");
    if (passport) {
      if (!citations.length) {
        passport.innerHTML = `<div class="muted small">No KB/web citations needed for this reply.</div>`;
      } else {
        passport.innerHTML = citations
          .map(
            (c, idx) => `
            <div class="passport-card">
              <div class="passport-head">
                <span class="cite-pin">[${idx + 1}]</span>
                <strong>${escapeHtml(c.source || c.filename || "Source")}</strong>
                <span class="badge-mini">${escapeHtml(c.source_type || "PRIVATE KB")}</span>
              </div>
              <div class="mono-sm muted">${escapeHtml(c.section || c.category || "")}</div>
              <p class="passport-snippet">${escapeHtml((c.snippet || "").slice(0, 220))}</p>
            </div>`
          )
          .join("");
      }
    }

    const timeline = $("traceTimeline");
    if (timeline && !timeline.children.length && Array.isArray(data.trace_steps)) {
      data.trace_steps.forEach((s) => {
        appendTraceStep(s);
        highlightPipelineStage(s.stage);
      });
    }

    if (data.source_used === "web" && card) {
      const warn = document.createElement("div");
      warn.className = "ext-warning";
      warn.textContent = "External Web Fallback: verified outside private IT KB. Review before applying.";
      card.insertBefore(warn, actionsEl);
    }

    if (data.pending_approval && card) {
      const ap = data.pending_approval;
      const role = state.user?.role || "employee";
      const canApprove =
        role === "admin" || (role === "it_agent" && ap.tool_name !== "reset_password");
      const reqNote =
        ap.tool_name === "reset_password"
          ? "Sent to IT Admin Approvals Queue (Admin sign-off required)."
          : "Sent to IT Operations Approvals Queue (IT Agent or Admin sign-off required).";
      const box = document.createElement("div");
      box.className = "approval-inline-card";
      box.innerHTML = `
        <div class="approval-head">
          <strong>Approval Required · ${escapeHtml(ap.tool_name)}</strong>
          <span class="badge badge-amber">${escapeHtml((ap.risk_level || "write").toUpperCase())}</span>
        </div>
        <pre class="code-block">${escapeHtml(JSON.stringify(ap.args || ap.tool_args || {}, null, 2))}</pre>
        ${canApprove ? "" : `<div class="muted small" style="margin-bottom:6px;">${escapeHtml(reqNote)}</div>`}
        <div class="approval-btns">
          ${canApprove ? `<button type="button" class="btn btn-primary btn-sm" data-decide="approved">Approve &amp; Execute</button>` : ""}
          <button type="button" class="btn btn-secondary btn-sm" data-decide="rejected">${canApprove ? "Reject" : "Cancel Request"}</button>
        </div>
      `;
      box.querySelectorAll("[data-decide]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const decision = btn.getAttribute("data-decide");
          try {
            const res = await apiFetch(`/api/approvals/${ap.approval_id}/decide`, {
              method: "POST",
              body: JSON.stringify({ decision, note: "Decided from AI Copilot" }),
            });
            box.innerHTML = `<div class="small">Action <strong>${escapeHtml(decision)}</strong>: ${escapeHtml(res.message || "Recorded")}</div>`;
            refreshPendingBadge();
            showToast(`Approval ${decision}`, "success");
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
      card.insertBefore(box, actionsEl);
      refreshPendingBadge();
    }

    if (actionsEl) {
      actionsEl.classList.remove("hidden");
      actionsEl.innerHTML = `
        <button type="button" class="action-chip" data-act="copy">Copy</button>
        <button type="button" class="action-chip" data-act="up">👍 Helpful</button>
        <button type="button" class="action-chip" data-act="down">👎 Needs Work</button>
        <button type="button" class="action-chip" data-act="ticket">+ Create Ticket</button>
      `;
      actionsEl.querySelector('[data-act="copy"]')?.addEventListener("click", () => {
        navigator.clipboard?.writeText(answerText);
        showToast("Copied response");
      });
      actionsEl.querySelector('[data-act="up"]')?.addEventListener("click", () =>
        submitFeedback(data.audit_id, "up", question)
      );
      actionsEl.querySelector('[data-act="down"]')?.addEventListener("click", () =>
        submitFeedback(data.audit_id, "down", question)
      );
      actionsEl.querySelector('[data-act="ticket"]')?.addEventListener("click", () => {
        if ($("tTitle")) $("tTitle").value = question.slice(0, 80);
        if ($("tDesc")) $("tDesc").value = `Question: ${question}\n\nCopilot Note:\n${answerText.slice(0, 500)}`;
        openModal("ticketModal");
      });
    }

    const msgBox = $("chatMessages");
    if (msgBox) msgBox.scrollTop = msgBox.scrollHeight;
  }

  async function submitFeedback(auditId, rating, question) {
    try {
      await apiFetch("/api/feedback", {
        method: "POST",
        body: JSON.stringify({ audit_id: auditId, rating, comment: "", question }),
      });
      showToast("Feedback saved", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  /* ── Tickets & Kanban ────────────────────────────────────────────────── */
  function initTickets() {
    $("openTicketModalBtn")?.addEventListener("click", () => openModal("ticketModal"));
    $("refreshTicketsBtn")?.addEventListener("click", loadTickets);
    $("refreshMyApprovalsBtn")?.addEventListener("click", loadMyApprovals);
    $("ticketStatusFilter")?.addEventListener("change", loadTickets);
    $("ticketPriorityFilter")?.addEventListener("change", loadTickets);
    $("ticketMineFilter")?.addEventListener("change", loadTickets);
    $("refreshKanbanBtn")?.addEventListener("click", loadKanban);
    $("closeDrawerBtn")?.addEventListener("click", () => $("ticketDrawer")?.classList.add("hidden"));

    $("createTicketForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await apiFetch("/api/tickets", {
          method: "POST",
          body: JSON.stringify({
            title: $("tTitle")?.value || "",
            description: $("tDesc")?.value || "",
            priority: $("tPriority")?.value || "medium",
            category: $("tCategory")?.value || "General",
          }),
        });
        closeAllModals();
        e.target.reset();
        showToast("Ticket created", "success");
        loadTickets();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }

  async function loadTickets() {
    const params = new URLSearchParams();
    const st = $("ticketStatusFilter")?.value || "";
    const pr = $("ticketPriorityFilter")?.value || "";
    const mine = $("ticketMineFilter")?.checked ? "true" : "";
    if (st) params.set("status", st);
    if (pr) params.set("priority", pr);
    if (mine) params.set("mine", "true");

    try {
      const data = await apiFetch(`/api/tickets?${params.toString()}`);
      const list = data.tickets || [];
      const tbody = $("ticketsTableBody");
      if (tbody) {
        if (!list.length) {
          tbody.innerHTML = `<tr><td colspan="7" class="muted small">No tickets match filters.</td></tr>`;
        } else {
          tbody.innerHTML = list
            .map(
              (t) => `
          <tr class="clickable-row" data-tid="${escapeHtml(t.ticket_id)}">
            <td><code>${escapeHtml(t.ticket_id)}</code></td>
            <td>${escapeHtml(t.title)}</td>
            <td><span class="status-chip">${escapeHtml(t.priority)}</span></td>
            <td>${escapeHtml(t.category)}</td>
            <td><span class="status-chip status-${escapeHtml(t.status)}">${escapeHtml(t.status)}</span></td>
            <td>${escapeHtml(t.created_by)}</td>
            <td class="mono-sm muted">${escapeHtml((t.created_at || "").slice(0, 10))}</td>
          </tr>`
        )
        .join("");

          tbody.querySelectorAll("tr[data-tid]").forEach((row) => {
            row.addEventListener("click", () => {
              const item = list.find((x) => x.ticket_id === row.getAttribute("data-tid"));
              if (item) openTicketDrawer(item);
            });
          });
        }
      }
    } catch (err) {
      showToast(err.message, "error");
    }
    await loadMyApprovals();
  }

  async function loadMyApprovals() {
    const tbody = $("myApprovalsTableBody");
    if (!tbody) return;
    try {
      const data = await apiFetch("/api/approvals");
      const list = data.approvals || [];
      updatePendingBadgeCount(list.filter((a) => a.status === "pending").length);
      if (!list.length) {
        tbody.innerHTML = `<tr><td colspan="7" class="muted small">No approval requests submitted yet.</td></tr>`;
        return;
      }
      tbody.innerHTML = list
        .map((a) => {
          let details = a.tool_args_json || "{}";
          try {
            const parsed = JSON.parse(details);
            details = Object.entries(parsed)
              .map(([k, v]) => `${k}: ${v}`)
              .join(" · ");
          } catch {
            // leave raw string
          }
          return `
            <tr>
              <td><code>${escapeHtml(a.approval_id)}</code></td>
              <td><code>${escapeHtml(a.tool_name)}</code></td>
              <td class="small">${escapeHtml(details)}</td>
              <td><span class="status-chip status-${escapeHtml(a.status)}">${escapeHtml(a.status)}</span></td>
              <td>${escapeHtml(a.decided_by || "Pending Review")}</td>
              <td class="small muted">${escapeHtml(a.decision_note || "—")}</td>
              <td>${
                a.status === "pending"
                  ? `<button type="button" class="btn-xs" data-mycancel="${escapeHtml(a.approval_id)}">Cancel</button>`
                  : ""
              }</td>
            </tr>`;
        })
        .join("");

      tbody.querySelectorAll("[data-mycancel]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await apiFetch(`/api/approvals/${btn.getAttribute("data-mycancel")}/decide`, {
              method: "POST",
              body: JSON.stringify({ decision: "rejected", note: "Cancelled by requester" }),
            });
            showToast("Request cancelled", "success");
            loadMyApprovals();
            refreshPendingBadge();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="7" class="error-text small">${escapeHtml(err.message)}</td></tr>`;
    }
  }

  function openTicketDrawer(t) {
    const drawer = $("ticketDrawer");
    if (!drawer) return;
    if ($("drawerTicketId")) $("drawerTicketId").textContent = t.ticket_id;
    const isAgent = state.user?.role === "it_agent" || state.user?.role === "admin";
    if ($("drawerBody")) {
      $("drawerBody").innerHTML = `
        <h4 style="margin-top:0;">${escapeHtml(t.title)}</h4>
        <div class="mono-sm muted" style="margin-bottom:10px;">Priority: ${escapeHtml(t.priority)} · Status: ${escapeHtml(t.status)} · Category: ${escapeHtml(t.category)}</div>
        <p>${escapeHtml(t.description || "")}</p>
        ${t.context_summary ? `<div class="context-box"><strong>L2 Escalation Context</strong><pre>${escapeHtml(t.context_summary)}</pre></div>` : ""}
        ${
          isAgent
            ? `<div class="drawer-actions">
                 <button type="button" class="btn btn-secondary btn-sm" data-st="in_progress">Mark In Progress</button>
                 <button type="button" class="btn btn-primary btn-sm" data-st="resolved">Mark Resolved</button>
               </div>`
            : ""
        }
      `;
      $("drawerBody").querySelectorAll("[data-st]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await apiFetch(`/api/tickets/${t.ticket_id}`, {
              method: "PATCH",
              body: JSON.stringify({ status: btn.getAttribute("data-st") }),
            });
            drawer.classList.add("hidden");
            showToast("Ticket updated", "success");
            loadTickets();
            if (state.activeView === "inbox") loadKanban();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
    }
    drawer.classList.remove("hidden");
  }

  async function loadKanban() {
    const wrap = $("ticketsKanbanWrap");
    if (!wrap) return;
    try {
      const data = await apiFetch("/api/tickets");
      const list = data.tickets || [];
      const cols = [
        { key: "open", label: "Open" },
        { key: "in_progress", label: "In Progress" },
        { key: "escalated", label: "Escalated L2" },
        { key: "resolved", label: "Resolved" },
      ];
      wrap.innerHTML = cols
        .map((col) => {
          const cards = list.filter((t) => t.status === col.key);
          return `
            <div class="kanban-col">
              <div class="kanban-col-head">
                <strong>${escapeHtml(col.label)}</strong>
                <span class="badge-mini">${cards.length}</span>
              </div>
              <div class="kanban-cards">
                ${
                  cards.length
                    ? cards
                        .map(
                          (c) => `
                          <div class="kanban-card">
                            <div class="mono-sm muted">${escapeHtml(c.ticket_id)} · ${escapeHtml(c.priority)}</div>
                            <div class="kanban-title">${escapeHtml(c.title)}</div>
                            <div class="kanban-meta">@${escapeHtml(c.created_by)} · ${escapeHtml(c.category)}</div>
                            <div class="kanban-actions">
                              ${col.key !== "in_progress" ? `<button type="button" class="btn-xs" data-kact="in_progress" data-kid="${escapeHtml(c.ticket_id)}">Start</button>` : ""}
                              ${col.key !== "resolved" ? `<button type="button" class="btn-xs" data-kact="resolved" data-kid="${escapeHtml(c.ticket_id)}">Resolve</button>` : ""}
                            </div>
                          </div>`
                        )
                        .join("")
                    : `<div class="muted small">Empty</div>`
                }
              </div>
            </div>`;
        })
        .join("");

      wrap.querySelectorAll("[data-kact]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await apiFetch(`/api/tickets/${btn.getAttribute("data-kid")}`, {
              method: "PATCH",
              body: JSON.stringify({ status: btn.getAttribute("data-kact") }),
            });
            showToast("Updated ticket status", "success");
            loadKanban();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  /* ── Knowledge Base, Retrieval Inspector & Compare Modal ─────────────── */
  function initKnowledge() {
    $("openUploadModalBtn")?.addEventListener("click", () => openModal("uploadModal"));
    $("openCompareModalBtn")?.addEventListener("click", async () => {
      await loadDiffSelectors();
      openModal("compareModal");
    });
    $("reindexBtn")?.addEventListener("click", async () => {
      try {
        const res = await apiFetch("/api/kb/reindex", { method: "POST" });
        showToast(`Re-indexed ${res.total_chunks || 0} chunks`, "success");
        loadKnowledge();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    $("uploadForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const file = $("uFile")?.files?.[0];
      if (!file) return showToast("Choose a file first", "error");
      const fd = new FormData();
      fd.append("file", file);
      fd.append("category", $("uCategory")?.value || "IT Policy");
      fd.append("access_level", $("uAccess")?.value || "employee");
      if ($("uploadStatus")) $("uploadStatus").textContent = "Indexing document…";
      try {
        const res = await apiFetch("/api/ingest", { method: "POST", body: fd });
        if ($("uploadStatus")) $("uploadStatus").textContent = `Indexed ${res.chunks_indexed || 0} chunks.`;
        showToast(`Uploaded ${res.filename}`, "success");
        closeAllModals();
        loadKnowledge();
      } catch (err) {
        if ($("uploadStatus")) $("uploadStatus").textContent = err.message;
        showToast(err.message, "error");
      }
    });

    $("debugForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const query = ($("debugQuery")?.value || "").trim();
      if (!query) return showToast("Enter a query", "error");
      try {
        const res = await apiFetch("/api/debug/retrieve", {
          method: "POST",
          body: JSON.stringify({
            query,
            role_override: $("debugRoleOverride")?.value || null,
            top_k: 6,
          }),
        });
        if ($("debugMeta")) {
          $("debugMeta").innerHTML = `Role: <strong>${escapeHtml(res.effective_role)}</strong> · Allowed ACLs: <code>${escapeHtml((res.allowed_acl || []).join(", "))}</code> · Hybrid: ${res.hybrid_enabled ? "ON" : "OFF"}`;
        }
        const box = $("debugResults");
        if (box) {
          const rows = res.results || [];
          box.innerHTML = rows.length
            ? rows
                .map(
                  (r) => `
                  <div class="debug-card">
                    <div class="debug-head">
                      <span>#${escapeHtml(r.rank)} · <strong>${escapeHtml(r.filename)}</strong></span>
                      <span class="badge-mini">score ${escapeHtml(r.score)} · ACL ${escapeHtml(r.access_level)}</span>
                    </div>
                    <div class="mono-sm muted">${escapeHtml(r.section || r.category || "")}</div>
                    <p>${escapeHtml(r.snippet || "")}</p>
                  </div>`
                )
                .join("")
            : `<div class="muted small">No chunks returned for this ACL role/query.</div>`;
        }
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    $("runDiffBtn")?.addEventListener("click", runPolicyDiff);
  }

  async function loadKnowledge() {
    try {
      const data = await apiFetch("/api/kb/docs");
      const docs = data.documents || [];
      state.kbCache = docs;
      if ($("kbSummaryBar")) {
        $("kbSummaryBar").innerHTML = `
          <div class="kpi-card"><div class="kpi-label">Accessible Documents</div><div class="kpi-value">${docs.length}</div></div>
          <div class="kpi-card accent"><div class="kpi-label">Indexed Chunks</div><div class="kpi-value">${data.total_chunks || 0}</div></div>
          <div class="kpi-card"><div class="kpi-label">Active ACL Role</div><div class="kpi-value">${escapeHtml((state.user?.role || "employee").toUpperCase())}</div></div>
        `;
      }
      const grid = $("kbShelfGrid");
      if (!grid) return;
      const isAdmin = state.user?.role === "admin";
      grid.innerHTML = docs
        .map(
          (d) => `
          <div class="kb-book-card">
            <div class="kb-book-top">
              <span class="badge badge-teal">${escapeHtml(d.access_level)}</span>
              <span class="mono-sm muted">${escapeHtml(d.chunk_count)} chunks</span>
            </div>
            <h4 class="kb-book-title">${escapeHtml(d.filename)}</h4>
            <div class="mono-sm muted">${escapeHtml(d.category)} · ${escapeHtml(d.owner || "IT Ops")}</div>
            <div class="kb-book-actions">
              <button type="button" class="btn btn-secondary btn-sm" data-read="${escapeHtml(d.filename)}">Inspect</button>
              ${isAdmin ? `<button type="button" class="btn btn-danger btn-sm" data-del="${escapeHtml(d.filename)}">Delete</button>` : ""}
            </div>
          </div>`
        )
        .join("");

      grid.querySelectorAll("[data-read]").forEach((btn) => {
        btn.addEventListener("click", () => viewPolicyDoc(btn.getAttribute("data-read")));
      });
      grid.querySelectorAll("[data-del]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const fn = btn.getAttribute("data-del");
          try {
            await apiFetch(`/api/kb/docs/${encodeURIComponent(fn)}`, { method: "DELETE" });
            showToast(`Deleted ${fn}`, "success");
            loadKnowledge();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function viewPolicyDoc(filename) {
    try {
      const doc = await apiFetch(`/api/kb/docs/${encodeURIComponent(filename)}`);
      if ($("docViewerTitle")) $("docViewerTitle").textContent = doc.filename;
      if ($("docViewerMeta")) {
        const m = doc.metadata || {};
        $("docViewerMeta").textContent = `Category: ${m.category || "general"} · ACL: ${m.access_level || "employee"} · Chunks: ${(doc.chunks || []).length}`;
      }
      if ($("docViewerBody")) $("docViewerBody").textContent = doc.content || "";
      openModal("docViewerModal");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function loadDiffSelectors() {
    try {
      const docs = state.kbCache.length
        ? state.kbCache
        : (await apiFetch("/api/kb/docs")).documents || [];
      const selA = $("diffFileA");
      const selB = $("diffFileB");
      if (!selA || !selB) return;
      const opts = docs
        .map((d) => `<option value="${escapeHtml(d.filename)}">${escapeHtml(d.filename)}</option>`)
        .join("");
      selA.innerHTML = opts;
      selB.innerHTML = opts;
      if (docs.length > 1) selB.selectedIndex = 1;
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function runPolicyDiff() {
    const fileA = $("diffFileA")?.value;
    const fileB = $("diffFileB")?.value;
    if (!fileA || !fileB) return showToast("Select two documents to compare", "error");
    try {
      const res = await apiFetch("/api/kb/diff", {
        method: "POST",
        body: JSON.stringify({ file_a: fileA, file_b: fileB }),
      });
      if ($("diffStats")) {
        $("diffStats").textContent = `+${res.added || 0} additions · -${res.removed || 0} removals`;
      }
      const out = $("diffOutput");
      if (out) {
        const lines = res.diff || [];
        out.innerHTML = lines.length
          ? lines
              .map((line) => {
                const cls = line.startsWith("+")
                  ? "diff-add"
                  : line.startsWith("-")
                    ? "diff-del"
                    : "diff-ctx";
                return `<div class="${cls}">${escapeHtml(line)}</div>`;
              })
              .join("")
          : `<div class="muted small">Files are identical.</div>`;
      }
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  /* ── Approvals & Insights ────────────────────────────────────────────── */
  function initApprovalsAndInsights() {
    $("refreshApprovalsBtn")?.addEventListener("click", loadApprovals);
    $("refreshInsightsBtn")?.addEventListener("click", loadInsights);
  }

  async function loadApprovals() {
    try {
      const data = await apiFetch("/api/approvals");
      const list = data.approvals || [];
      updatePendingBadgeCount(list.filter((a) => a.status === "pending").length);
      const box = $("approvalsList");
      if (!box) return;
      if (!list.length) {
        box.innerHTML = `<div class="card panel-box muted small">No approval records found.</div>`;
        return;
      }
      box.innerHTML = list
        .map(
          (a) => `
          <div class="approval-row-card">
            <div class="approval-head">
              <div>
                <strong>${escapeHtml(a.tool_name)}</strong>
                <span class="mono-sm muted"> · ${escapeHtml(a.approval_id)} · requested by @${escapeHtml(a.requested_by)}</span>
              </div>
              <span class="status-chip status-${escapeHtml(a.status)}">${escapeHtml(a.status)}</span>
            </div>
            <pre class="code-block">${escapeHtml(a.tool_args_json || "{}")}</pre>
            ${
              a.status === "pending"
                ? (() => {
                    const role = state.user?.role || "employee";
                    const canApprove =
                      role === "admin" || (role === "it_agent" && a.tool_name !== "reset_password");
                    return `<div class="approval-btns">
                      ${
                        canApprove
                          ? `<button type="button" class="btn btn-primary btn-sm" data-ap="${escapeHtml(a.approval_id)}" data-dec="approved">Approve</button>`
                          : `<span class="badge badge-amber">Admin Sign-off Required</span>`
                      }
                      <button type="button" class="btn btn-secondary btn-sm" data-ap="${escapeHtml(a.approval_id)}" data-dec="rejected">Reject</button>
                    </div>`;
                  })()
                : `<div class="mono-sm muted">Decided by ${escapeHtml(a.decided_by || "-")} · ${escapeHtml(a.decision_note || "")}</div>`
            }
          </div>`
        )
        .join("");

      box.querySelectorAll("[data-ap]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await apiFetch(`/api/approvals/${btn.getAttribute("data-ap")}/decide`, {
              method: "POST",
              body: JSON.stringify({
                decision: btn.getAttribute("data-dec"),
                note: "Reviewed in Approvals Queue",
              }),
            });
            showToast("Decision recorded", "success");
            loadApprovals();
            refreshPendingBadge();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function loadInsights() {
    try {
      const [metrics, gapsData, fbData] = await Promise.all([
        apiFetch("/api/admin/metrics"),
        apiFetch("/api/admin/knowledge-gaps"),
        apiFetch("/api/feedback"),
      ]);

      const kpiBox = $("opsKpis");
      if (kpiBox) {
        const pendingCount = metrics.approvals?.pending ?? 0;
        updatePendingBadgeCount(pendingCount);
        const cards = [
          { label: "Total Requests", value: metrics.total_queries ?? 0 },
          { label: "Deflection Rate", value: `${metrics.resolution_rate_pct ?? 0}%` },
          { label: "Avg Latency", value: `${metrics.avg_latency_ms ?? 0} ms` },
          { label: "Pending Approvals", value: pendingCount },
        ];
        kpiBox.innerHTML = cards
          .map(
            (c) => `<div class="kpi-card"><div class="kpi-label">${escapeHtml(c.label)}</div><div class="kpi-value">${escapeHtml(c.value)}</div></div>`
          )
          .join("");
      }

      renderInsightsCharts(metrics);

      const gapsBody = $("gapsTableBody");
      if (gapsBody) {
        const gaps = gapsData.gaps || gapsData.knowledge_gaps || [];
        gapsBody.innerHTML = gaps.length
          ? gaps
              .map(
                (g) =>
                  `<tr><td class="mono-sm muted">${escapeHtml((g.timestamp || "").slice(0, 16))}</td><td>${escapeHtml(g.user)}</td><td><span class="badge-mini">${escapeHtml(g.reason || g.source_used || "-")}</span></td><td>${escapeHtml(g.question)}</td></tr>`
              )
              .join("")
          : `<tr><td colspan="4" class="muted small">No knowledge gaps logged yet.</td></tr>`;
      }

      const fbBody = $("feedbackTableBody");
      if (fbBody) {
        const fbs = fbData.feedback || [];
        fbBody.innerHTML = fbs.length
          ? fbs
              .map(
                (f) =>
                  `<tr><td class="mono-sm muted">${escapeHtml((f.created_at || f.timestamp || "").slice(0, 16))}</td><td>${escapeHtml(f.user)}</td><td>${escapeHtml(f.rating)}</td><td>${escapeHtml(f.comment || "-")}</td></tr>`
              )
              .join("")
          : `<tr><td colspan="4" class="muted small">No feedback submitted yet.</td></tr>`;
      }
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function renderInsightsCharts(metrics) {
    if (typeof Chart === "undefined") return;
    const srcCanvas = $("sourceChart");
    const catCanvas = $("categoryChart");

    if (srcCanvas) {
      state.charts.source?.destroy();
      const kb = Number(metrics.kb_hits) || 0;
      const web = Number(metrics.web_fallbacks) || 0;
      const direct = Number(metrics.direct_answers) || 0;
      const abst = Number(metrics.abstained) || 0;
      const total = kb + web + direct + abst;
      state.charts.source = new Chart(srcCanvas, {
        type: "doughnut",
        data: {
          labels: ["Private KB", "Web Fallback", "Direct", "Abstained"],
          datasets: [
            {
              data: total ? [kb, web, direct, abst] : [1, 0, 0, 0],
              backgroundColor: ["#0f766e", "#d97706", "#2563eb", "#dc2626"],
            },
          ],
        },
        options: {
          responsive: true,
          plugins: { legend: { position: "bottom" } },
        },
      });
    }

    if (catCanvas) {
      state.charts.category?.destroy();
      const cats = Array.isArray(metrics.top_categories)
        ? metrics.top_categories
        : Object.entries(metrics.top_categories || {}).map(([category, count]) => ({
            category,
            count,
          }));
      state.charts.category = new Chart(catCanvas, {
        type: "bar",
        data: {
          labels: cats.length ? cats.map((c) => c.category) : ["No data"],
          datasets: [
            {
              label: "Tickets",
              data: cats.length ? cats.map((c) => c.count) : [0],
              backgroundColor: "#0f766e",
              borderRadius: 6,
            },
          ],
        },
        options: {
          responsive: true,
          plugins: { legend: { display: false } },
          scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
        },
      });
    }
  }

  /* ── Admin: Users, Audit, Settings & Eval ────────────────────────────── */
  function initAdmin() {
    $("refreshUsersBtn")?.addEventListener("click", loadUsers);
    $("applyAuditFilter")?.addEventListener("click", loadAudit);
    $("exportAuditBtn")?.addEventListener("click", exportAuditCsv);
    $("runEvalBtn")?.addEventListener("click", runEvalSuite);

    const slider = $("setThreshold");
    slider?.addEventListener("input", () => {
      if ($("threshValLabel")) $("threshValLabel").textContent = slider.value;
    });

    $("settingsForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await apiFetch("/api/admin/settings", {
          method: "PATCH",
          body: JSON.stringify({
            confidence_threshold: Number($("setThreshold")?.value || 0.55),
            top_k: Number($("setTopK")?.value || 4),
            enable_hybrid_search: Boolean($("setHybrid")?.checked),
            enable_web_search: Boolean($("setWeb")?.checked),
          }),
        });
        showToast("Runtime settings saved", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }

  async function loadUsers() {
    try {
      const data = await apiFetch("/api/admin/users");
      const users = data.users || [];
      const tbody = $("usersTableBody");
      if (!tbody) return;
      tbody.innerHTML = users
        .map(
          (u) => `
          <tr>
            <td><code>${escapeHtml(u.username)}</code></td>
            <td>${escapeHtml(u.full_name || "")}</td>
            <td>${escapeHtml(u.email || "-")}</td>
            <td>${escapeHtml(u.department || "-")}</td>
            <td><span class="status-chip">${escapeHtml(u.role)}</span></td>
            <td>
              <select class="role-select" data-uname="${escapeHtml(u.username)}">
                <option value="employee" ${u.role === "employee" ? "selected" : ""}>employee</option>
                <option value="it_agent" ${u.role === "it_agent" ? "selected" : ""}>it_agent</option>
                <option value="admin" ${u.role === "admin" ? "selected" : ""}>admin</option>
              </select>
            </td>
          </tr>`
        )
        .join("");

      tbody.querySelectorAll(".role-select").forEach((sel) => {
        sel.addEventListener("change", async () => {
          try {
            await apiFetch(
              `/api/admin/users/${encodeURIComponent(sel.getAttribute("data-uname"))}/role`,
              { method: "PATCH", body: JSON.stringify({ role: sel.value }) }
            );
            showToast("User role updated", "success");
            loadUsers();
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function loadAudit() {
    const params = new URLSearchParams();
    const s = ($("auditSearch")?.value || "").trim();
    const ev = $("auditEventFilter")?.value || "";
    if (s) params.set("search", s);
    if (ev) params.set("event_type", ev);
    try {
      const data = await apiFetch(`/api/admin/audit?${params.toString()}`);
      const logs = data.logs || [];
      const tbody = $("auditTableBody");
      if (!tbody) return;
      tbody.innerHTML = logs.length
        ? logs
            .map(
              (l) => `
              <tr>
                <td class="mono-sm muted">${escapeHtml((l.timestamp || "").slice(0, 19))}</td>
                <td>${escapeHtml(l.user)} (${escapeHtml(l.role)})</td>
                <td><code>${escapeHtml(l.event_type)}</code></td>
                <td>${escapeHtml(l.source_used || "-")}</td>
                <td>${l.confidence != null ? Math.round(l.confidence * 100) + "%" : "-"}</td>
                <td class="mono-sm muted">${escapeHtml(l.latency_ms ?? 0)} ms</td>
              </tr>`
            )
            .join("")
        : `<tr><td colspan="6" class="muted small">No audit events recorded.</td></tr>`;
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function exportAuditCsv() {
    try {
      const resp = await fetch("/api/admin/audit/export", {
        headers: { Authorization: `Bearer ${state.token}` },
      });
      if (!resp.ok) throw new Error(`Export failed (${resp.status})`);
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "resolveiq_audit.csv";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function loadSettings() {
    try {
      const [mem, cfg] = await Promise.all([
        apiFetch("/api/admin/memory"),
        apiFetch("/api/admin/settings"),
      ]);
      if ($("adminSysRow")) {
        $("adminSysRow").innerHTML = `
          <div class="kpi-card"><div class="kpi-label">Container RSS</div><div class="kpi-value">${escapeHtml(mem.rss_mb ?? "?")} MB</div></div>
          <div class="kpi-card accent"><div class="kpi-label">LLM Provider</div><div class="kpi-value">${escapeHtml(String(mem.llm_provider || "-").toUpperCase())}</div></div>
          <div class="kpi-card"><div class="kpi-label">Embeddings</div><div class="kpi-value">${escapeHtml(String(mem.embedding_provider || "-").toUpperCase())}</div></div>
          <div class="kpi-card"><div class="kpi-label">Vector Store</div><div class="kpi-value">${escapeHtml(String(mem.vectorstore_provider || "-").toUpperCase())}</div></div>
        `;
      }
      if ($("setThreshold")) $("setThreshold").value = String(cfg.confidence_threshold ?? 0.55);
      if ($("threshValLabel")) $("threshValLabel").textContent = String(cfg.confidence_threshold ?? 0.55);
      if ($("setTopK")) $("setTopK").value = String(cfg.top_k ?? 4);
      if ($("setHybrid")) $("setHybrid").checked = Boolean(cfg.enable_hybrid_search);
      if ($("setWeb")) $("setWeb").checked = Boolean(cfg.enable_web_search);
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function runEvalSuite() {
    const box = $("evalSummaryBox");
    if (box) box.textContent = "Running 22 golden evaluation cases…";
    try {
      const res = await apiFetch("/api/admin/eval/run", { method: "POST" });
      if (box) {
        box.innerHTML = `<strong>${escapeHtml(res.passed)}/${escapeHtml(res.total)}</strong> cases passed (<strong>${escapeHtml(res.accuracy_pct)}%</strong>) · Provider: <code>${escapeHtml(res.provider)}</code>`;
      }
      const tbody = $("evalTableBody");
      if (tbody) {
        tbody.innerHTML = (res.results || [])
          .map(
            (r) => `
            <tr>
              <td><code>${escapeHtml(r.id)}</code></td>
              <td>${escapeHtml(r.category)}</td>
              <td>${escapeHtml(r.expected)}</td>
              <td>${escapeHtml(r.actual)}</td>
              <td>${Math.round((r.confidence || 0) * 100)}%</td>
              <td class="mono-sm muted">${escapeHtml(r.latency_ms)} ms</td>
              <td><span class="status-chip ${r.passed ? "status-resolved" : "status-escalated"}">${r.passed ? "PASS" : "FAIL"}</span></td>
            </tr>`
          )
          .join("");
      }
      showToast("Evaluation complete", "success");
    } catch (err) {
      if (box) box.textContent = err.message;
      showToast(err.message, "error");
    }
  }

  /* ── Modals & Ctrl+K Quick Jump ──────────────────────────────────────── */
  function openModal(id) {
    $(id)?.classList.remove("hidden");
  }

  function closeAllModals() {
    ["cmdModal", "ticketModal", "uploadModal", "compareModal", "docViewerModal"].forEach((id) =>
      $(id)?.classList.add("hidden")
    );
  }

  function initModalsAndSearch() {
    qsa("[data-close]").forEach((btn) => {
      btn.addEventListener("click", closeAllModals);
    });

    $("cmdSearchBtn")?.addEventListener("click", openCommandModal);

    document.addEventListener("keydown", (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openCommandModal();
      } else if (e.key === "Escape") {
        if (state.isStreaming) stopChatStream();
        closeAllModals();
        $("ticketDrawer")?.classList.add("hidden");
      }
    });

    $("cmdInput")?.addEventListener("input", () =>
      renderCommandResults($("cmdInput")?.value || "")
    );
  }

  function openCommandModal() {
    openModal("cmdModal");
    const inp = $("cmdInput");
    if (inp) {
      inp.value = "";
      inp.focus();
    }
    renderCommandResults("");
  }

  function renderCommandResults(query) {
    const q = query.trim().toLowerCase();
    const role = state.user?.role || "employee";
    const items = Object.entries(VIEW_TITLES)
      .filter(([key]) => {
        if (["inbox", "approvals", "insights"].includes(key)) {
          return role === "it_agent" || role === "admin";
        }
        if (["users", "audit", "eval"].includes(key)) {
          return role === "admin";
        }
        return true;
      })
      .map(([key, title]) => ({ type: "Page", title, action: () => switchView(key) }));

    (state.kbCache || []).forEach((doc) => {
      items.push({
        type: "Doc",
        title: doc.filename,
        action: () => viewPolicyDoc(doc.filename),
      });
    });

    const filtered = items
      .filter((it) => !q || it.title.toLowerCase().includes(q))
      .slice(0, 12);
    const list = $("cmdList");
    if (!list) return;
    list.innerHTML = filtered
      .map(
        (it, idx) =>
          `<button type="button" class="cmd-item" data-cidx="${idx}"><span class="badge-mini">${escapeHtml(it.type)}</span> <span>${escapeHtml(it.title)}</span></button>`
      )
      .join("");
    list.querySelectorAll("[data-cidx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const it = filtered[Number(btn.getAttribute("data-cidx"))];
        closeAllModals();
        it?.action();
      });
    });
  }

  /* ── Boot ────────────────────────────────────────────────────────────── */
  function boot() {
    initTheme();
    initAuth();
    initNavigation();
    initChat();
    initTickets();
    initKnowledge();
    initApprovalsAndInsights();
    initAdmin();
    initModalsAndSearch();

    if (state.token) {
      const cachedUser = localStorage.getItem("resolveiq_user");
      if (cachedUser) {
        try {
          state.user = JSON.parse(cachedUser);
          enterAppShell();
          return;
        } catch {
          logout(true);
        }
      }
    }
    checkHealth();
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
