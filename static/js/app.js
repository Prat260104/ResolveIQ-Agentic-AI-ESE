/* ============================================================================
   ResolveIQ Frontend Application (Vanilla ES6, zero build step)
   Features: Auth/RBAC, SSE Streaming Chat, Markdown, Citations, HITL Approval,
   Reasoning Trace Timeline, Tickets CRUD, KB Management, Admin Chart.js Dashboard
   ============================================================================ */

const state = {
  token: localStorage.getItem("riq_token") || "",
  user: JSON.parse(localStorage.getItem("riq_user") || "null"),
  threadId: localStorage.getItem("riq_thread") || "",
  theme: localStorage.getItem("riq_theme") || "dark",
  sourceChart: null,
  categoryChart: null,
};

document.documentElement.setAttribute("data-theme", state.theme);

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
function escapeHtml(s = "") {
  return String(s).replace(/[&<>'"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" }[c]));
}

function toast(msg, type = "ok") {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  document.getElementById("toastContainer").appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

function authHeaders(extra = {}) {
  const h = { ...extra };
  if (state.token) h["Authorization"] = `Bearer ${state.token}`;
  return h;
}

async function apiFetch(url, opts = {}) {
  const res = await fetch(url, { ...opts, headers: authHeaders(opts.headers || {}) });
  const isJson = (res.headers.get("content-type") || "").includes("application/json");
  const data = isJson ? await res.json() : await res.text();
  if (!res.ok) throw new Error((data && data.detail) || `HTTP ${res.status}`);
  return data;
}

function renderMarkdown(md = "") {
  // Handle fenced code blocks first
  const codeBlocks = [];
  let text = escapeHtml(md).replace(/```(\w*)\n?([\s\S]*?)```/g, (_, lang, code) => {
    const id = codeBlocks.length;
    codeBlocks.push(`<div class="code-block"><button class="copy-code-btn" onclick="copyCode(this)">Copy</button><pre><code>${code.trim()}</code></pre></div>`);
    return `@@CODEBLOCK_${id}@@`;
  });
  text = text
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\*(.+?)\*/g, "<em>$1</em>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\[(\d+)\]/g, '<span class="badge neutral">[$1]</span>');

  const lines = text.split("\n");
  const out = [];
  let inList = false;
  for (const raw of lines) {
    const line = raw.trim();
    if (line.startsWith("- ")) {
      if (!inList) { out.push("<ul>"); inList = true; }
      out.push(`<li>${line.slice(2)}</li>`);
    } else if (/^\d+\.\s+/.test(line)) {
      if (!inList) { out.push("<ul>"); inList = true; }
      out.push(`<li>${line.replace(/^\d+\.\s+/, "")}</li>`);
    } else {
      if (inList) { out.push("</ul>"); inList = false; }
      if (line) out.push(`<p>${line}</p>`);
    }
  }
  if (inList) out.push("</ul>");
  let html = out.join("");
  codeBlocks.forEach((blk, idx) => { html = html.replace(`@@CODEBLOCK_${idx}@@`, blk); });
  return html;
}

window.copyCode = (btn) => {
  const code = btn.nextElementSibling.innerText;
  navigator.clipboard.writeText(code).then(() => { btn.textContent = "Copied!"; setTimeout(() => (btn.textContent = "Copy"), 1500); });
};

// ---------------------------------------------------------------------------
// Theme & Navigation
// ---------------------------------------------------------------------------
function updateThemeIcon() {
  document.getElementById("themeIcon").textContent = state.theme === "dark" ? "☀️" : "🌙";
}
updateThemeIcon();

document.getElementById("themeToggleBtn").onclick = () => {
  state.theme = state.theme === "dark" ? "light" : "dark";
  localStorage.setItem("riq_theme", state.theme);
  document.documentElement.setAttribute("data-theme", state.theme);
  updateThemeIcon();
};

document.getElementById("traceToggleBtn").onclick = () => {
  document.getElementById("view-chat").classList.toggle("trace-hidden");
};

document.getElementById("mobileMenuBtn").onclick = () => {
  document.getElementById("sidebar").classList.toggle("open");
};

const VIEW_TITLES = {
  chat: "Copilot Chat",
  tickets: "ITSM Tickets",
  knowledge: "Knowledge Base",
  admin: "Admin Dashboard",
};

function switchView(name) {
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
  document.getElementById("viewTitle").textContent = VIEW_TITLES[name] || "ResolveIQ";
  document.getElementById("sidebar").classList.remove("open");
  if (name === "tickets") loadTickets();
  if (name === "knowledge") loadKnowledgeDocs();
  if (name === "admin") loadAdminDashboard();
}

document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => switchView(btn.dataset.view));
});

// ---------------------------------------------------------------------------
// Auth & Session
// ---------------------------------------------------------------------------
function applyUserSession(user, token = "") {
  state.user = user;
  state.token = token;
  localStorage.setItem("riq_user", JSON.stringify(user));
  if (token) localStorage.setItem("riq_token", token);
  else localStorage.removeItem("riq_token");

  document.getElementById("loginView").classList.add("hidden");
  document.getElementById("appShell").classList.remove("hidden");
  document.getElementById("userName").textContent = user.full_name || user.username;
  document.getElementById("userRole").textContent = user.role;
  const initials = (user.full_name || user.username).split(" ").map((w) => w[0]).join("").slice(0, 2).toUpperCase();
  document.getElementById("userAvatar").textContent = initials;

  const isAgentOrAdmin = user.role === "admin" || user.role === "it_agent";
  const isAdminStrict = user.role === "admin";
  document.querySelectorAll(".agent-or-admin").forEach((el) => el.classList.toggle("hidden", !isAgentOrAdmin));
  document.querySelectorAll(".admin-strict").forEach((el) => el.classList.toggle("hidden", !isAdminStrict));
  const navLbl = document.getElementById("adminNavLabel");
  if (navLbl) navLbl.textContent = isAdminStrict ? "Admin Dashboard" : "Service Desk Ops";
  // Ensure IT Agent lands on Approvals tab instead of Admin-only Audit tab
  if (!isAdminStrict && isAgentOrAdmin) {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === "approvals"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "tab-approvals"));
  }
  checkHealth();
}

async function login(username, password) {
  try {
    const res = await apiFetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    applyUserSession(res.user, res.access_token);
    toast(`Signed in as ${res.user.full_name} (${res.user.role})`);
  } catch (e) {
    toast(e.message, "error");
  }
}

document.querySelectorAll(".role-card").forEach((card) => {
  card.addEventListener("click", () => login(card.dataset.user, card.dataset.pass));
});

document.getElementById("tabBtnSignIn").onclick = () => {
  document.getElementById("tabBtnSignIn").classList.add("active");
  document.getElementById("tabBtnSignUp").classList.remove("active");
  document.getElementById("loginForm").classList.remove("hidden");
  document.getElementById("registerForm").classList.add("hidden");
};
document.getElementById("tabBtnSignUp").onclick = () => {
  document.getElementById("tabBtnSignUp").classList.add("active");
  document.getElementById("tabBtnSignIn").classList.remove("active");
  document.getElementById("registerForm").classList.remove("hidden");
  document.getElementById("loginForm").classList.add("hidden");
};

document.getElementById("loginForm").addEventListener("submit", (e) => {
  e.preventDefault();
  login(document.getElementById("loginUsername").value.trim(), document.getElementById("loginPassword").value);
});

document.getElementById("registerForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await apiFetch("/api/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        full_name: document.getElementById("regFullName").value.trim(),
        username: document.getElementById("regUsername").value.trim(),
        email: document.getElementById("regEmail").value.trim(),
        department: document.getElementById("regDepartment").value.trim() || "General",
        password: document.getElementById("regPassword").value,
      }),
    });
    applyUserSession(res.user, res.access_token);
    toast(`Welcome ${res.user.full_name}! Account created.`);
  } catch (err) {
    toast(err.message, "error");
  }
});

document.getElementById("guestLoginBtn").onclick = () => {
  applyUserSession({ username: "guest", full_name: "Guest Employee", role: "employee" }, "");
  toast("Continuing as Guest Employee");
};

document.getElementById("logoutBtn").onclick = () => {
  localStorage.removeItem("riq_token");
  localStorage.removeItem("riq_user");
  state.token = "";
  state.user = null;
  document.getElementById("appShell").classList.add("hidden");
  document.getElementById("loginView").classList.remove("hidden");
};

document.getElementById("newChatBtn").onclick = () => {
  state.threadId = "";
  localStorage.removeItem("riq_thread");
  const container = document.getElementById("chatMessages");
  container.innerHTML = "";
  container.appendChild(document.getElementById("emptyState") || createEmptyState());
  switchView("chat");
};

function createEmptyState() {
  const div = document.createElement("div");
  div.className = "empty-state";
  div.id = "emptyState";
  div.innerHTML = `<h3>New conversation started</h3><p>Ask ResolveIQ about IT policies, tickets, or governed actions.</p>`;
  return div;
}

async function checkHealth() {
  try {
    const h = await apiFetch("/api/health");
    document.getElementById("providerStatus").textContent = `${h.llm_provider.toUpperCase()} • ${h.vectorstore_provider.toUpperCase()}`;
  } catch {
    document.getElementById("providerStatus").textContent = "Offline";
  }
}

// Restore session automatically on reload
if (state.user) {
  applyUserSession(state.user, state.token);
}

// ---------------------------------------------------------------------------
// Chat & SSE Streaming
// ---------------------------------------------------------------------------
const chatMessages = document.getElementById("chatMessages");
const questionInput = document.getElementById("questionInput");
const sendBtn = document.getElementById("sendBtn");

function scrollToBottom() {
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

function appendUserMessage(text) {
  const empty = document.getElementById("emptyState");
  if (empty) empty.remove();
  const row = document.createElement("div");
  row.className = "msg-row user";
  row.innerHTML = `<div class="msg-bubble"><div class="msg-content">${escapeHtml(text).replace(/\n/g, "<br>")}</div></div>`;
  chatMessages.appendChild(row);
  scrollToBottom();
}

function createAssistantPlaceholder() {
  const row = document.createElement("div");
  row.className = "msg-row assistant";
  row.innerHTML = `
    <div class="msg-avatar">IQ</div>
    <div class="msg-bubble" style="flex:1;">
      <div class="msg-meta"></div>
      <div class="msg-content"><div class="typing-dots"><span></span><span></span><span></span></div></div>
      <div class="msg-extras"></div>
    </div>`;
  chatMessages.appendChild(row);
  scrollToBottom();
  return row;
}

function renderTraceTimeline(steps = [], meta = {}) {
  const panel = document.getElementById("traceTimeline");
  if (!steps.length) {
    panel.innerHTML = '<div class="trace-empty">No trace steps recorded.</div>';
    return;
  }
  panel.innerHTML = steps.map((s) => `
    <div class="trace-step ${escapeHtml(s.status || "ok")}">
      <div class="trace-step-head"><span>${escapeHtml(s.stage)}</span><span>${s.duration_ms || 0} ms</span></div>
      <div class="trace-step-detail">${escapeHtml(s.detail)}</div>
    </div>`).join("");

  const badge = document.getElementById("traceSourceBadge");
  const src = meta.source_used || "—";
  badge.textContent = src.replace(/_/g, " ");
  badge.className = `badge ${src.includes("kb") ? "kb" : src.includes("web") ? "web" : src.includes("tool") || src.includes("approval") ? "tool" : "warn"}`;

  document.getElementById("statConfidence").textContent = meta.confidence != null ? `${Math.round(meta.confidence * 100)}%` : "—";
  document.getElementById("statLatency").textContent = meta.latency_ms != null ? `${meta.latency_ms} ms` : "—";
  document.getElementById("statIntent").textContent = meta.intent || "—";
  document.getElementById("statUrgency").textContent = meta.urgency || "—";
}

function decorateAssistantMessage(row, data, userQuestion) {
  const metaEl = row.querySelector(".msg-meta");
  const contentEl = row.querySelector(".msg-content");
  const extrasEl = row.querySelector(".msg-extras");

  const src = data.source_used || "direct";
  const conf = Math.round((data.confidence || 0) * 100);
  const srcBadge =
    src === "private_kb" ? `<span class="badge kb">Private KB</span>` :
    src === "web_search" ? `<span class="badge web">External Web</span>` :
    src.startsWith("tool:") ? `<span class="badge tool">Tool: ${escapeHtml(src.slice(5))}</span>` :
    src === "awaiting_approval" ? `<span class="badge web">Approval Required</span>` :
    src === "blocked_injection" ? `<span class="badge warn">Injection Blocked</span>` :
    `<span class="badge neutral">${escapeHtml(src.replace(/_/g, " "))}</span>`;

  const confBadge = `<span class="badge ${conf >= 70 ? "kb" : conf >= 50 ? "web" : "warn"}">Confidence ${conf}%</span>`;
  const piiBadge = (data.redactions && data.redactions.length) ? `<span class="badge web">PII Redacted</span>` : "";
  metaEl.innerHTML = `${srcBadge}${confBadge}${piiBadge}`;
  contentEl.innerHTML = renderMarkdown(data.answer || "");

  let extras = "";
  if (src === "web_search") {
    extras += `<div class="external-warning"><strong>⚠ External Web Source:</strong> This answer came from outside NovaRetail's private KB. Verify with IT before making changes to company-managed devices.</div>`;
  }

  if (data.citations && data.citations.length) {
    extras += `<div class="citations-grid">${data.citations.map((c) => `
      <div class="cite-card ${c.type === "external_web" ? "external" : "private"}">
        <div class="cite-head">
          <span>[${c.index}] ${c.url ? `<a href="${escapeHtml(c.url)}" target="_blank" rel="noopener">${escapeHtml(c.title)}</a>` : escapeHtml(c.title)}</span>
          <span class="badge ${c.type === "external_web" ? "web" : "kb"}">${c.type === "external_web" ? "WEB" : "KB"}</span>
        </div>
        <div class="cite-snippet">${escapeHtml(c.section || "")}${c.snippet ? " — " + escapeHtml(c.snippet) : ""}</div>
      </div>`).join("")}</div>`;
  }

  if (data.pending_approval) {
    const a = data.pending_approval;
    extras += `
      <div class="approval-card" id="apr-${escapeHtml(a.approval_id)}">
        <h4>⚠ Human Approval Required — <code>${escapeHtml(a.tool_name)}</code></h4>
        <div class="small muted">Approval ID: <strong>${escapeHtml(a.approval_id)}</strong> • Risk: <strong>WRITE</strong></div>
        <div class="approval-args">${escapeHtml(JSON.stringify(a.tool_args, null, 2))}</div>
        <div class="approval-actions">
          <button class="btn-approve" onclick="decideApproval('${escapeHtml(a.approval_id)}', 'approved', this)">Approve &amp; Execute</button>
          <button class="btn-danger" onclick="decideApproval('${escapeHtml(a.approval_id)}', 'rejected', this)">Reject &amp; Cancel</button>
        </div>
      </div>`;
  }

  // Message actions (copy, feedback, create ticket)
  extras += `
    <div class="msg-actions">
      <button class="action-btn" onclick="navigator.clipboard.writeText(this.closest('.msg-bubble').querySelector('.msg-content').innerText).then(()=>toast('Copied!'))">Copy</button>
      <button class="action-btn" onclick='sendFeedback("up", ${JSON.stringify(userQuestion)}, ${JSON.stringify(data.answer || "")}, ${JSON.stringify(src)}, ${data.audit_id || "null"})'>👍 Helpful</button>
      <button class="action-btn" onclick='sendFeedback("down", ${JSON.stringify(userQuestion)}, ${JSON.stringify(data.answer || "")}, ${JSON.stringify(src)}, ${data.audit_id || "null"})'>👎 Needs Work</button>
      <button class="action-btn" onclick='openTicketWithText(${JSON.stringify(userQuestion)})'>🎫 Create Ticket</button>
    </div>`;

  extrasEl.innerHTML = extras;
  scrollToBottom();
}

window.decideApproval = async (approvalId, decision, btn) => {
  const card = btn.closest(".approval-card");
  card.querySelectorAll("button").forEach((b) => (b.disabled = true));
  try {
    const res = await apiFetch(`/api/approvals/${approvalId}/decide`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision, note: "Decided via ResolveIQ UI" }),
    });
    card.innerHTML = `<h4>${decision === "approved" ? "✓ Approved & Executed" : "✕ Rejected & Cancelled"}</h4><div class="small">${renderMarkdown(res.message)}</div>`;
    toast(`Approval ${approvalId}: ${decision}`, decision === "approved" ? "ok" : "warn");
  } catch (e) {
    toast(e.message, "error");
    card.querySelectorAll("button").forEach((b) => (b.disabled = false));
  }
};

window.sendFeedback = async (rating, question, answer, sourceUsed, auditId) => {
  try {
    let comment = "";
    if (rating === "down") comment = prompt("Optional: What was missing or incorrect?") || "";
    await apiFetch("/api/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, answer, rating, comment, source_used: sourceUsed, audit_id: auditId }),
    });
    toast(rating === "up" ? "Thanks for the feedback!" : "Logged for Knowledge Gap Report.");
  } catch (e) {
    toast(e.message, "error");
  }
};

window.openTicketWithText = (text) => {
  document.getElementById("tTitle").value = (text || "").slice(0, 90);
  document.getElementById("tDesc").value = text || "";
  document.getElementById("ticketModal").classList.remove("hidden");
};

let activeAbort = null;
const stopBtn = document.getElementById("stopBtn");

function cancelActiveRequest() {
  if (activeAbort) {
    activeAbort.abort();
    activeAbort = null;
  }
}
stopBtn.onclick = cancelActiveRequest;

async function askResolveIQ(question) {
  cancelActiveRequest();
  activeAbort = new AbortController();
  appendUserMessage(question);
  questionInput.value = "";
  sendBtn.disabled = true;
  stopBtn.classList.remove("hidden");
  const row = createAssistantPlaceholder();
  const contentEl = row.querySelector(".msg-content");
  const liveSteps = [];
  let streamed = "";

  try {
    const res = await fetch("/api/chat/stream", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ question, thread_id: state.threadId || undefined }),
      signal: activeAbort.signal,
    });
    if (!res.ok) throw new Error(`Request failed (${res.status})`);

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() || "";

      for (const blk of blocks) {
        const evMatch = blk.match(/^event:\s*(.+)$/m);
        const dataMatch = blk.match(/^data:\s*(.+)$/m);
        if (!evMatch || !dataMatch) continue;
        const ev = evMatch[1].trim();
        const payload = JSON.parse(dataMatch[1]);

        if (ev === "trace") {
          liveSteps.push(payload);
          renderTraceTimeline(liveSteps, {});
        } else if (ev === "token") {
          streamed += payload.text;
          contentEl.innerHTML = renderMarkdown(streamed);
          scrollToBottom();
        } else if (ev === "done") {
          state.threadId = payload.thread_id || state.threadId;
          localStorage.setItem("riq_thread", state.threadId);
          renderTraceTimeline(payload.trace_steps || liveSteps, payload);
          decorateAssistantMessage(row, payload, question);
        } else if (ev === "error") {
          throw new Error(payload.detail || "Stream error");
        }
      }
    }
  } catch (e) {
    if (e.name === "AbortError") {
      contentEl.innerHTML = `<p class="muted"><em>⏹ Request cancelled by user.</em></p>`;
      toast("Request cancelled", "warn");
    } else {
      contentEl.innerHTML = `<p style="color:var(--danger)">Error: ${escapeHtml(e.message)}</p>`;
      toast(e.message, "error");
    }
  } finally {
    activeAbort = null;
    sendBtn.disabled = false;
    stopBtn.classList.add("hidden");
    questionInput.focus();
  }
}

document.getElementById("chatForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const q = questionInput.value.trim();
  if (q) askResolveIQ(q);
});
questionInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    const q = questionInput.value.trim();
    if (q) askResolveIQ(q);
  }
});
document.querySelectorAll(".prompt-chip").forEach((c) => {
  c.addEventListener("click", () => askResolveIQ(c.dataset.q));
});
document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    switchView("chat");
    questionInput.focus();
  } else if (e.key === "Escape" && activeAbort) {
    cancelActiveRequest();
  }
});

// ---------------------------------------------------------------------------
// Tickets View
// ---------------------------------------------------------------------------
async function loadTickets() {
  const st = document.getElementById("ticketStatusFilter").value;
  const pr = document.getElementById("ticketPriorityFilter").value;
  const mine = document.getElementById("ticketMineFilter").checked;
  const qs = new URLSearchParams();
  if (st) qs.set("status", st);
  if (pr) qs.set("priority", pr);
  if (mine) qs.set("mine", "true");
  try {
    const data = await apiFetch(`/api/tickets?${qs.toString()}`);
    const body = document.getElementById("ticketsTableBody");
    body.innerHTML = data.tickets.map((t) => `
      <tr onclick='openTicketDrawer(${JSON.stringify(t)})'>
        <td><strong>${escapeHtml(t.ticket_id)}</strong></td>
        <td>${escapeHtml(t.title)}</td>
        <td>${escapeHtml(t.category)}</td>
        <td><span class="badge ${t.priority === "critical" || t.priority === "high" ? "warn" : t.priority === "medium" ? "web" : "neutral"}">${escapeHtml(t.priority)}</span></td>
        <td><span class="badge ${t.status === "resolved" || t.status === "closed" ? "kb" : t.status === "escalated" ? "warn" : "tool"}">${escapeHtml(t.status)}</span></td>
        <td>${escapeHtml(t.created_by)}</td>
        <td>${escapeHtml(t.assigned_to)}</td>
      </tr>`).join("") || '<tr><td colspan="7" class="muted">No tickets found.</td></tr>';
  } catch (e) {
    toast(e.message, "error");
  }
}

window.openTicketDrawer = (t) => {
  const canEdit = state.user && (state.user.role === "admin" || state.user.role === "it_agent");
  document.getElementById("drawerTicketId").textContent = t.ticket_id;
  document.getElementById("drawerBody").innerHTML = `
    <div><span class="badge tool">${escapeHtml(t.status)}</span> <span class="badge ${t.priority === "high" || t.priority === "critical" ? "warn" : "neutral"}">${escapeHtml(t.priority)}</span></div>
    <h4>${escapeHtml(t.title)}</h4>
    <p>${escapeHtml(t.description)}</p>
    <div class="mini-stat"><span>Category</span><strong>${escapeHtml(t.category)}</strong></div>
    <div class="mini-stat"><span>Created By</span><strong>${escapeHtml(t.created_by)}</strong></div>
    <div class="mini-stat"><span>Assigned To</span><strong>${escapeHtml(t.assigned_to)}</strong></div>
    ${t.context_summary ? `<div class="mini-stat"><span>Context Summary</span><p class="small muted">${escapeHtml(t.context_summary)}</p></div>` : ""}
    ${canEdit ? `
      <div class="mini-stat">
        <span>Agent / Admin Status Update</span>
        <div style="display:flex;gap:8px;margin-top:6px;">
          <select id="drawerStatusSelect">
            ${["open", "in_progress", "pending_user", "escalated", "resolved", "closed"].map((s) => `<option value="${s}" ${t.status === s ? "selected" : ""}>${s}</option>`).join("")}
          </select>
          <button class="btn-primary sm" onclick="updateTicketStatusUI('${escapeHtml(t.ticket_id)}')">Save</button>
        </div>
      </div>` : ""}`;
  document.getElementById("ticketDrawer").classList.remove("hidden");
};
window.updateTicketStatusUI = async (ticketId) => {
  const status = document.getElementById("drawerStatusSelect").value;
  try {
    const res = await apiFetch(`/api/tickets/${encodeURIComponent(ticketId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    toast(`Updated ${ticketId} -> ${status}`);
    openTicketDrawer(res.ticket);
    loadTickets();
  } catch (e) {
    toast(e.message, "error");
  }
};
document.getElementById("closeDrawerBtn").onclick = () => document.getElementById("ticketDrawer").classList.add("hidden");
document.getElementById("openTicketModalBtn").onclick = () => document.getElementById("ticketModal").classList.remove("hidden");
document.getElementById("refreshTicketsBtn").onclick = loadTickets;
["ticketStatusFilter", "ticketPriorityFilter", "ticketMineFilter"].forEach((id) => {
  document.getElementById(id).addEventListener("change", loadTickets);
});

document.getElementById("createTicketForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await apiFetch("/api/tickets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: document.getElementById("tTitle").value.trim(),
        description: document.getElementById("tDesc").value.trim(),
        priority: document.getElementById("tPriority").value,
        category: document.getElementById("tCategory").value,
      }),
    });
    document.getElementById("ticketModal").classList.add("hidden");
    e.target.reset();
    toast(`Created ticket ${res.ticket.ticket_id}`);
    loadTickets();
  } catch (err) {
    toast(err.message, "error");
  }
});

// ---------------------------------------------------------------------------
// Knowledge Base View
// ---------------------------------------------------------------------------
async function loadKnowledgeDocs() {
  try {
    const data = await apiFetch("/api/kb/docs");
    const isAdminStrict = state.user && state.user.role === "admin";
    document.getElementById("kbSummaryBar").innerHTML = `
      <div class="kpi-card"><span>Indexed Docs</span><strong>${data.documents.length}</strong></div>
      <div class="kpi-card"><span>Total Chunks</span><strong>${data.total_chunks}</strong></div>`;
    document.getElementById("kbTableBody").innerHTML = data.documents.map((d) => `
      <tr>
        <td><strong>${escapeHtml(d.filename)}</strong></td>
        <td>${escapeHtml(d.category)}</td>
        <td>${escapeHtml(d.owner)}</td>
        <td><span class="badge ${d.access_level === "admin" ? "warn" : d.access_level === "it_agent" ? "tool" : "kb"}">${escapeHtml(d.access_level)}</span></td>
        <td>${d.chunk_count}</td>
        <td>${escapeHtml(d.last_updated || "—")}</td>
        ${isAdminStrict ? `<td><button class="btn-ghost sm" onclick="deleteKbDoc('${escapeHtml(d.filename)}')">Delete</button></td>` : ""}
      </tr>`).join("");
  } catch (e) {
    toast(e.message, "error");
  }
}

window.deleteKbDoc = async (fname) => {
  if (!confirm(`Delete ${fname} from index?`)) return;
  try {
    await apiFetch(`/api/kb/docs/${encodeURIComponent(fname)}`, { method: "DELETE" });
    toast(`Deleted ${fname}`);
    loadKnowledgeDocs();
  } catch (e) {
    toast(e.message, "error");
  }
};

document.getElementById("openUploadModalBtn").onclick = () => document.getElementById("uploadModal").classList.remove("hidden");
document.getElementById("reindexBtn").onclick = async () => {
  try {
    const r = await apiFetch("/api/kb/reindex", { method: "POST" });
    toast(`Re-indexed ${r.total_chunks} chunks`);
    loadKnowledgeDocs();
  } catch (e) {
    toast(e.message, "error");
  }
};

document.getElementById("uploadForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const status = document.getElementById("uploadStatus");
  const file = document.getElementById("uFile").files[0];
  if (!file) return;
  status.textContent = "Indexing...";
  const fd = new FormData();
  fd.append("file", file);
  fd.append("category", document.getElementById("uCategory").value);
  fd.append("access_level", document.getElementById("uAccess").value);
  try {
    const r = await apiFetch("/api/ingest", { method: "POST", body: fd });
    status.textContent = `Indexed ${r.file} (${r.chunks} chunks).`;
    toast(`Indexed ${r.file}`);
    loadKnowledgeDocs();
  } catch (err) {
    status.textContent = `Error: ${err.message}`;
    toast(err.message, "error");
  }
});

// Close modals
document.querySelectorAll("[data-close]").forEach((b) => {
  b.addEventListener("click", () => document.getElementById(b.dataset.close).classList.add("hidden"));
});

// ---------------------------------------------------------------------------
// Admin Dashboard
// ---------------------------------------------------------------------------
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${btn.dataset.tab}`));
  });
});

async function loadAdminDashboard() {
  try {
    const m = await apiFetch("/api/admin/metrics");
    document.getElementById("adminKpis").innerHTML = `
      <div class="kpi-card"><span>Total Queries</span><strong>${m.total_queries}</strong></div>
      <div class="kpi-card"><span>Tickets Deflected</span><strong>${m.tickets_deflected}</strong><small>${m.resolution_rate_pct}% rate</small></div>
      <div class="kpi-card"><span>Avg Latency</span><strong>${m.avg_latency_ms} ms</strong></div>
      <div class="kpi-card"><span>PII Redactions</span><strong>${m.pii_redactions}</strong></div>
      <div class="kpi-card"><span>Pending Approvals</span><strong>${m.approvals.pending}</strong></div>
      <div class="kpi-card"><span>Est. LLM Cost</span><strong>$${m.estimated_cost_usd}</strong><small>${m.total_tokens} tokens</small></div>`;

    const pb = document.getElementById("pendingBadge");
    pb.textContent = m.approvals.pending;
    pb.classList.toggle("hidden", m.approvals.pending === 0);

    if (window.Chart) {
      if (state.sourceChart) state.sourceChart.destroy();
      state.sourceChart = new Chart(document.getElementById("sourceChart"), {
        type: "doughnut",
        data: {
          labels: ["Private KB", "Web Fallback", "Direct", "Abstained/Escalated"],
          datasets: [{ data: [m.kb_hits, m.web_fallbacks, m.direct_answers, m.abstained], backgroundColor: ["#14b8a6", "#f59e0b", "#38bdf8", "#ef4444"] }],
        },
        options: { plugins: { legend: { position: "bottom" } } },
      });

      if (state.categoryChart) state.categoryChart.destroy();
      state.categoryChart = new Chart(document.getElementById("categoryChart"), {
        type: "bar",
        data: {
          labels: m.top_categories.map((c) => c.category),
          datasets: [{ label: "Tickets", data: m.top_categories.map((c) => c.count), backgroundColor: "#0d9488", borderRadius: 6 }],
        },
        options: { plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: { stepSize: 1 } } } },
      });
    }

    const isAdminStrict = state.user && state.user.role === "admin";
    const tasks = [loadApprovalsQueue(), loadFeedback(), loadKnowledgeGaps()];
    if (isAdminStrict) tasks.unshift(loadAuditLogs());
    await Promise.all(tasks);
  } catch (e) {
    toast(e.message, "error");
  }
}

async function loadAuditLogs() {
  const qs = new URLSearchParams();
  const s = document.getElementById("auditSearch").value.trim();
  const ev = document.getElementById("auditEventFilter").value;
  if (s) qs.set("search", s);
  if (ev) qs.set("event_type", ev);
  const data = await apiFetch(`/api/admin/audit?${qs.toString()}`);
  document.getElementById("auditTableBody").innerHTML = data.logs.map((l) => `
    <tr>
      <td class="small muted">${escapeHtml((l.timestamp || "").slice(11, 19))}</td>
      <td>${escapeHtml(l.user)} <span class="badge neutral">${escapeHtml(l.role)}</span></td>
      <td>${escapeHtml(l.event_type)}</td>
      <td class="small">${escapeHtml((l.question || JSON.stringify(l.inputs)).slice(0, 70))}</td>
      <td>${escapeHtml(l.source_used || "—")}</td>
      <td>${l.confidence ? Math.round(l.confidence * 100) + "%" : "—"}</td>
      <td>${l.latency_ms} ms</td>
      <td>${l.redactions && l.redactions.length ? `<span class="badge web">${escapeHtml(l.redactions.join(","))}</span>` : "—"}</td>
    </tr>`).join("") || '<tr><td colspan="8" class="muted">No logs yet.</td></tr>';
}

async function loadApprovalsQueue() {
  const data = await apiFetch("/api/approvals");
  const isAgentOnly = state.user && state.user.role === "it_agent";
  const container = document.getElementById("approvalsList");
  container.innerHTML = data.approvals.map((a) => {
    const adminRequired = a.tool_name === "reset_password" && isAgentOnly;
    return `
    <div class="approval-card" style="margin-top:0;border-color:${a.status === "pending" ? "var(--amber)" : "var(--border)"};background:var(--bg-elev);">
      <h4>${escapeHtml(a.tool_name)} <span class="badge ${a.status === "pending" ? "web" : a.status === "approved" ? "kb" : "warn"}">${escapeHtml(a.status)}</span></h4>
      <div class="small muted">${escapeHtml(a.approval_id)} • By ${escapeHtml(a.requested_by)}</div>
      <div class="approval-args">${escapeHtml(JSON.stringify(a.tool_args, null, 2))}</div>
      ${a.status === "pending" ? (adminRequired ? `<div class="small muted">🔒 Requires <strong>Admin</strong> approval</div>` : `
        <div class="approval-actions">
          <button class="btn-approve" onclick="decideApproval('${escapeHtml(a.approval_id)}','approved',this).then(loadAdminDashboard)">Approve</button>
          <button class="btn-danger" onclick="decideApproval('${escapeHtml(a.approval_id)}','rejected',this).then(loadAdminDashboard)">Reject</button>
        </div>`) : `<div class="small muted">Decided by ${escapeHtml(a.decided_by || "—")}</div>`}
    </div>`;
  }).join("") || '<div class="muted">No approval requests yet.</div>';
}

async function loadFeedback() {
  const data = await apiFetch("/api/feedback");
  document.getElementById("feedbackTableBody").innerHTML = data.feedback.map((f) => `
    <tr>
      <td class="small muted">${escapeHtml((f.created_at || "").slice(0, 16).replace("T", " "))}</td>
      <td>${escapeHtml(f.user)}</td>
      <td>${f.rating === "up" ? "👍" : "👎"}</td>
      <td>${escapeHtml((f.question || "").slice(0, 70))}</td>
      <td>${escapeHtml(f.source_used)}</td>
      <td>${escapeHtml(f.comment || "—")}</td>
    </tr>`).join("") || '<tr><td colspan="6" class="muted">No feedback yet.</td></tr>';
}

async function loadKnowledgeGaps() {
  const data = await apiFetch("/api/admin/knowledge-gaps");
  document.getElementById("gapsTableBody").innerHTML = data.gaps.map((g) => `
    <tr>
      <td class="small muted">${escapeHtml((g.timestamp || "").slice(0, 16).replace("T", " "))}</td>
      <td>${escapeHtml(g.user)}</td>
      <td>${escapeHtml((g.question || "").slice(0, 80))}</td>
      <td><span class="badge web">${escapeHtml(g.reason)}</span></td>
      <td>${g.confidence ? Math.round(g.confidence * 100) + "%" : "—"}</td>
      <td>${escapeHtml(g.comment || "—")}</td>
    </tr>`).join("") || '<tr><td colspan="6" class="muted">No knowledge gaps detected yet.</td></tr>';
}

document.getElementById("refreshAdminBtn").onclick = loadAdminDashboard;
document.getElementById("applyAuditFilter").onclick = loadAuditLogs;
document.getElementById("exportAuditBtn").onclick = async () => {
  try {
    const csv = await apiFetch("/api/admin/audit/export");
    const blob = new Blob([csv], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "resolveiq_audit_log.csv";
    a.click();
    URL.revokeObjectURL(url);
    toast("Exported resolveiq_audit_log.csv");
  } catch (e) {
    toast(e.message, "error");
  }
};
