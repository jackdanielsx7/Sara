/* J.A.R.V.I.S. Command Center Frontend Logic */

const state = {
  activeView: "chat",
  activeProjectId: null,
  activeConversationId: null,
  taskStatusFilter: "",
  projects: [],
  tasks: [],
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      msg = err.detail || msg;
    } catch (_) {}
    throw new Error(msg);
  }
  return res.json();
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

function toast(message) {
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = message;
  $("#toastContainer").appendChild(el);
  setTimeout(() => el.remove(), 3400);
}

function switchView(viewName) {
  state.activeView = viewName;
  $$(".nav-btn").forEach((btn) => btn.classList.toggle("active", btn.dataset.view === viewName));
  $$(".view").forEach((sec) => sec.classList.toggle("active", sec.id === `view-${viewName}`));
  if (viewName === "projects") loadProjectsAndTasks();
  if (viewName === "memory") loadMemories();
  if (viewName === "briefing") loadBriefing();
  if (viewName === "system") loadSettings();
}

async function refreshHealth() {
  try {
    const h = await api("/api/health");
    const online = h.ollama?.connected;
    $("#reactorRing").classList.toggle("offline", !online);
    $("#engineStatusText").textContent = online ? `Ollama Online (${h.active_model})` : "Local Fallback Mode";
    $("#miniCpu").textContent = `${h.system.cpu_percent}%`;
    $("#miniRam").textContent = `${h.system.memory_percent}%`;
    $("#miniModel").textContent = h.active_model;

    const pending = h.counts.pending_approvals || 0;
    $("#pendingCount").textContent = String(pending);
    $("#pendingBadgeBtn").classList.toggle("hidden", pending === 0);
  } catch (err) {
    $("#engineStatusText").textContent = "Backend Disconnected";
  }
}

async function loadProjectFilterOptions() {
  state.projects = await api("/api/projects");
  const select = $("#globalProjectFilter");
  const current = select.value;
  select.innerHTML = `<option value="">All Projects</option>` + state.projects
    .map((p) => `<option value="${p.id}">${escapeHtml(p.name)}</option>`)
    .join("");
  if (current) select.value = current;
}

async function loadConversations() {
  const convs = await api("/api/conversations");
  const list = $("#conversationList");
  list.innerHTML = convs.map((c) => `
    <button class="conv-item ${c.id === state.activeConversationId ? "active" : ""}" data-id="${c.id}">
      ${escapeHtml(c.title)}
    </button>
  `).join("") || `<div class="muted" style="font-size:12px;">No sessions yet.</div>`;

  list.querySelectorAll(".conv-item").forEach((btn) => {
    btn.addEventListener("click", () => openConversation(Number(btn.dataset.id)));
  });
}

async function openConversation(convId) {
  state.activeConversationId = convId;
  await loadConversations();
  const msgs = await api(`/api/conversations/${convId}/messages`);
  const container = $("#chatMessages");
  container.innerHTML = "";
  msgs.forEach((m) => appendMessageBubble(m.role, m.content, m.tool_calls || [], m.model_used));
  const lastAssistant = [...msgs].reverse().find((m) => m.role === "assistant");
  if (lastAssistant?.context_used) renderContextInspector(lastAssistant.context_used);
  switchView("chat");
}

function appendMessageBubble(role, content, toolEvents = [], modelUsed = "") {
  const container = $("#chatMessages");
  const welcome = container.querySelector(".welcome-card");
  if (welcome) welcome.remove();

  const div = document.createElement("div");
  div.className = `msg-bubble ${role === "user" ? "msg-user" : "msg-assistant"}`;
  div.innerHTML = `<div>${escapeHtml(content)}</div>`;

  if (role === "assistant" && (toolEvents.length || modelUsed)) {
    const meta = document.createElement("div");
    meta.className = "msg-meta";
    if (modelUsed) meta.innerHTML += `<span>Engine: <code>${escapeHtml(modelUsed)}</code></span>`;
    toolEvents.forEach((ev) => {
      meta.innerHTML += `<span class="tool-pill">${escapeHtml(ev.tool_name)}${ev.requires_approval ? " (pending)" : ""}</span>`;
    });
    div.appendChild(meta);
  }
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
}

function renderContextInspector(inspector) {
  const el = $("#contextInspectorBody");
  if (!inspector || Object.keys(inspector).length === 0) {
    el.innerHTML = `<span class="muted">No context snapshot recorded.</span>`;
    return;
  }
  const mems = (inspector.memories_injected || [])
    .map((m) => `<div class="stack-item"><strong>[${escapeHtml(m.kind)}]</strong> ${escapeHtml(m.content)}</div>`)
    .join("");
  el.innerHTML = `
    <div><strong>Project:</strong> ${escapeHtml(inspector.active_project || "All Projects")}</div>
    <div><strong>Open Tasks Injected:</strong> ${inspector.tasks_injected ?? 0}</div>
    ${inspector.ollama_error ? `<div class="muted" style="margin-top:6px;">Fallback reason: ${escapeHtml(inspector.ollama_error)}</div>` : ""}
    <div style="margin-top:8px;"><strong>Retrieved Memories:</strong></div>
    ${mems || `<div class="muted">None matched.</div>`}
  `;
}

async function loadApprovalsAndActivity() {
  const [approvals, activity] = await Promise.all([
    api("/api/approvals?status=pending"),
    api("/api/activity?limit=10"),
  ]);

  const appEl = $("#approvalsList");
  if (!approvals.length) {
    appEl.innerHTML = `<span class="muted">No pending actions.</span>`;
  } else {
    appEl.innerHTML = approvals.map((a) => `
      <div class="approval-card">
        <div><strong>${escapeHtml(a.tool_name)}</strong></div>
        <div class="muted">${escapeHtml(a.summary)}</div>
        <div class="approval-actions">
          <button class="btn-approve" data-act="approve" data-id="${a.id}">Approve</button>
          <button class="btn-reject" data-act="reject" data-id="${a.id}">Reject</button>
        </div>
      </div>
    `).join("");

    appEl.querySelectorAll("button[data-act]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const act = btn.dataset.act;
        const id = btn.dataset.id;
        await api(`/api/approvals/${id}/${act}`, { method: "POST", body: "{}" });
        toast(`Proposal #${id} ${act}d`);
        await Promise.all([loadApprovalsAndActivity(), refreshHealth(), loadProjectsAndTasks()]);
      });
    });
  }

  $("#activityFeed").innerHTML = activity.map((ev) => `
    <div class="activity-row">
      <div>${escapeHtml(ev.summary)}</div>
    </div>
  `).join("") || `<span class="muted">No activity yet.</span>`;
}

async function sendChatMessage(text) {
  const trimmed = text.trim();
  if (!trimmed) return;
  appendMessageBubble("user", trimmed);
  $("#chatInput").value = "";
  $("#sendChatBtn").disabled = true;
  try {
    const res = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        message: trimmed,
        conversation_id: state.activeConversationId,
        project_id: state.activeProjectId,
      }),
    });
    state.activeConversationId = res.conversation_id;
    appendMessageBubble("assistant", res.reply, res.tool_events || [], res.model_used);
    renderContextInspector(res.context_inspector);
    await Promise.all([loadConversations(), loadApprovalsAndActivity(), refreshHealth()]);
  } catch (err) {
    toast(err.message);
  } finally {
    $("#sendChatBtn").disabled = false;
  }
}

async function loadProjectsAndTasks() {
  await loadProjectFilterOptions();
  const params = new URLSearchParams();
  if (state.activeProjectId) params.set("project_id", String(state.activeProjectId));
  if (state.taskStatusFilter) params.set("status", state.taskStatusFilter);
  state.tasks = await api(`/api/tasks?${params.toString()}`);

  $("#projectsGrid").innerHTML = state.projects.map((p) => `
    <div class="project-card">
      <div class="project-top">
        <strong><span class="project-dot" style="background:${escapeHtml(p.color)}"></span>${escapeHtml(p.name)}</strong>
        <span class="badge prio-${escapeHtml(p.priority)}">${escapeHtml(p.priority)}</span>
      </div>
      <div class="muted">${escapeHtml(p.description || p.goals || "No description")}</div>
      <div class="progress-track"><div class="progress-fill" style="width:${p.progress_pct}%"></div></div>
      <div class="project-top" style="font-size:12px;">
        <span class="muted">${p.done_tasks}/${p.total_tasks} tasks (${p.progress_pct}%)</span>
        <div>
          ${p.repo_path ? `<button class="mini-btn" data-scan="${p.id}">Scan Repo</button>` : ""}
          <button class="mini-btn" data-focus="${p.id}">Focus</button>
        </div>
      </div>
    </div>
  `).join("");

  $$("#projectsGrid button[data-focus]").forEach((b) => {
    b.addEventListener("click", () => {
      state.activeProjectId = Number(b.dataset.focus);
      $("#globalProjectFilter").value = String(state.activeProjectId);
      loadProjectsAndTasks();
      toast("Project context updated");
    });
  });

  $$("#projectsGrid button[data-scan]").forEach((b) => {
    b.addEventListener("click", async () => {
      try {
        const res = await api(`/api/projects/${b.dataset.scan}/scan`, { method: "POST" });
        openModal(
          `Workspace Scan: ${res.project}`,
          `<div class="muted" style="margin-bottom:8px;">Root: <code>${escapeHtml(res.root)}</code></div>
           <strong>Files (${res.files.length}):</strong>
           <pre class="mono" style="max-height:150px;overflow:auto;">${escapeHtml(res.files.join("\n"))}</pre>
           <strong>TODOs (${res.todos.length}):</strong>
           <pre class="mono" style="max-height:120px;overflow:auto;">${escapeHtml(res.todos.join("\n") || "None found")}</pre>`
        );
      } catch (err) {
        toast(err.message);
      }
    });
  });

  $("#tasksList").innerHTML = state.tasks.map((t) => `
    <div class="task-row ${t.status === "done" ? "done" : ""}">
      <div class="task-left">
        <input type="checkbox" ${t.status === "done" ? "checked" : ""} data-toggle="${t.id}" />
        <div>
          <div class="task-title"><strong>#${t.id}</strong> ${escapeHtml(t.title)}</div>
          <div class="muted" style="font-size:12px;">
            ${escapeHtml(t.project_name || "Personal")} · ${t.estimated_mins}m ${t.due_at ? `· Due ${escapeHtml(t.due_at)}` : ""}
          </div>
        </div>
      </div>
      <div style="display:flex;align-items:center;gap:8px;">
        <span class="badge prio-${escapeHtml(t.priority)}">${escapeHtml(t.priority)}</span>
        <span class="badge">${escapeHtml(t.status)}</span>
        <button class="mini-btn" data-del-task="${t.id}">✕</button>
      </div>
    </div>
  `).join("") || `<div class="muted">No tasks match this filter.</div>`;

  $$("#tasksList input[data-toggle]").forEach((cb) => {
    cb.addEventListener("change", async () => {
      const nextStatus = cb.checked ? "done" : "todo";
      await api(`/api/tasks/${cb.dataset.toggle}`, {
        method: "PATCH",
        body: JSON.stringify({ status: nextStatus }),
      });
      loadProjectsAndTasks();
      refreshHealth();
    });
  });

  $$("#tasksList button[data-del-task]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api(`/api/tasks/${btn.dataset.delTask}`, { method: "DELETE" });
      toast("Task deleted");
      loadProjectsAndTasks();
      refreshHealth();
    });
  });
}

async function loadMemories(query = "") {
  const params = new URLSearchParams();
  if (state.activeProjectId) params.set("project_id", String(state.activeProjectId));
  if (query) params.set("q", query);
  const endpoint = query ? `/api/memories/search?${params}` : `/api/memories?${params}`;
  const items = await api(endpoint);

  $("#memoriesList").innerHTML = items.map((m) => `
    <div class="memory-card">
      <div>
        <div>
          <span class="badge">${escapeHtml(m.kind)}</span>
          ${m.project_name ? `<span class="badge">${escapeHtml(m.project_name)}</span>` : ""}
          ${m.score !== undefined ? `<span class="muted mono">score ${m.score}</span>` : ""}
        </div>
        <div style="margin-top:6px;">${escapeHtml(m.content)}</div>
      </div>
      <button class="mini-btn" data-del-mem="${m.id}">✕</button>
    </div>
  `).join("") || `<div class="muted">Memory Vault is empty.</div>`;

  $$("#memoriesList button[data-del-mem]").forEach((b) => {
    b.addEventListener("click", async () => {
      await api(`/api/memories/${b.dataset.delMem}`, { method: "DELETE" });
      loadMemories(query);
      refreshHealth();
    });
  });
}

async function loadBriefing() {
  const b = await api("/api/briefing");
  $("#briefingHeadline").textContent = b.headline;
  const s = b.stats;
  $("#briefingStats").innerHTML = [
    ["Open Tasks", s.open_tasks],
    ["Overdue", s.overdue_tasks],
    ["Due Today", s.due_today],
    ["Done Today", s.completed_today],
    ["Active Projects", s.active_projects],
  ].map(([label, val]) => `
    <div class="kpi-card">
      <div class="kpi-value">${val}</div>
      <div class="kpi-label">${label}</div>
    </div>
  `).join("");

  $("#briefingTopFocus").innerHTML = b.top_focus.map((t) => `
    <div class="stack-item">
      <strong>#${t.id} ${escapeHtml(t.title)}</strong>
      <div class="muted" style="font-size:12px;">${escapeHtml(t.project_name)} · ${escapeHtml(t.priority)} · ${t.estimated_mins}m</div>
    </div>
  `).join("") || `<div class="muted">No open tasks!</div>`;

  $("#briefingOverdue").innerHTML = b.overdue.map((t) => `
    <div class="stack-item">
      <strong>#${t.id} ${escapeHtml(t.title)}</strong>
      <div class="muted" style="font-size:12px;">Due ${escapeHtml(t.due_at || "")}</div>
    </div>
  `).join("") || `<div class="muted">Nothing overdue.</div>`;

  $("#habitsList").innerHTML = b.habits.map((h) => `
    <div class="stack-item" style="display:flex;justify-content:space-between;align-items:center;">
      <div>
        <strong>${escapeHtml(h.name)}</strong>
        <div class="muted" style="font-size:12px;">Streak: ${h.streak} days</div>
      </div>
      <button class="${h.checked_today ? "mini-btn" : "btn-primary"}" data-habit="${h.id}">
        ${h.checked_today ? "Checked ✓" : "Check In"}
      </button>
    </div>
  `).join("");

  $$("#habitsList button[data-habit]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await api(`/api/habits/${btn.dataset.habit}/checkin`, { method: "POST" });
      loadBriefing();
    });
  });
}

async function loadSettings() {
  const data = await api("/api/settings");
  const s = data.settings;
  $("#settingOllamaUrl").value = s.ollama_base_url || "http://localhost:11434";
  $("#settingOllamaModel").value = s.ollama_model || "qwen2.5:7b";
  $("#settingEmbedModel").value = s.ollama_embed_model || "nomic-embed-text";
  $("#settingPersona").value = s.persona_prompt || "";

  $("#recommendedModelsList").innerHTML = data.recommended_models.map((m) => `
    <div class="stack-item" style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
      <div>
        <strong class="mono">${escapeHtml(m.name)}</strong> <span class="muted">(${escapeHtml(m.size)})</span>
        <div class="muted" style="font-size:12px;">${escapeHtml(m.note)}</div>
      </div>
      <button class="mini-btn" data-use-model="${escapeHtml(m.name)}">Select</button>
    </div>
  `).join("");

  $$("#recommendedModelsList button[data-use-model]").forEach((b) => {
    b.addEventListener("click", () => {
      $("#settingOllamaModel").value = b.dataset.useModel;
    });
  });

  const installed = data.ollama?.models || [];
  $("#installedModelsList").innerHTML = data.ollama?.connected
    ? (installed.map((m) => `<div class="stack-item mono">${escapeHtml(m.name)} (${m.size_gb} GB)</div>`).join("") || "Ollama is running, no models pulled yet.")
    : `Ollama not reachable at ${escapeHtml(data.ollama?.base_url || "")}.`;
}

function openModal(title, bodyHtml) {
  $("#modalTitle").textContent = title;
  $("#modalBody").innerHTML = bodyHtml;
  $("#modalOverlay").classList.remove("hidden");
}

function closeModal() {
  $("#modalOverlay").classList.add("hidden");
}

function setupModals() {
  $("#closeModalBtn").addEventListener("click", closeModal);
  $("#modalOverlay").addEventListener("click", (e) => {
    if (e.target === $("#modalOverlay")) closeModal();
  });

  $("#openNewProjectBtn").addEventListener("click", () => {
    openModal("Create Project", `
      <form id="newProjectForm" class="form-stack">
        <label><span>Name</span><input name="name" type="text" required /></label>
        <label><span>Description</span><input name="description" type="text" /></label>
        <label><span>Priority</span>
          <select name="priority" class="input-select">
            <option value="medium">Medium</option>
            <option value="high">High</option>
            <option value="urgent">Urgent</option>
            <option value="low">Low</option>
          </select>
        </label>
        <label><span>Local Repo Path (optional)</span><input name="repo_path" type="text" placeholder="C:\\path\\to\\project" /></label>
        <label><span>Goals</span><input name="goals" type="text" /></label>
        <button type="submit" class="btn-primary">Create Project</button>
      </form>
    `);
    $("#newProjectForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      await api("/api/projects", {
        method: "POST",
        body: JSON.stringify(Object.fromEntries(fd.entries())),
      });
      closeModal();
      toast("Project created");
      loadProjectsAndTasks();
      refreshHealth();
    });
  });

  $("#openNewTaskBtn").addEventListener("click", () => {
    const projectOpts = `<option value="">Personal / No Project</option>` + state.projects
      .map((p) => `<option value="${p.id}" ${p.id === state.activeProjectId ? "selected" : ""}>${escapeHtml(p.name)}</option>`)
      .join("");
    openModal("Create Task", `
      <form id="newTaskForm" class="form-stack">
        <label><span>Title</span><input name="title" type="text" required /></label>
        <label><span>Project</span><select name="project_id" class="input-select">${projectOpts}</select></label>
        <label><span>Priority</span>
          <select name="priority" class="input-select">
            <option value="medium">Medium</option>
            <option value="high">High</option>
            <option value="urgent">Urgent</option>
            <option value="low">Low</option>
          </select>
        </label>
        <label><span>Due Date (optional)</span><input name="due_at" type="date" /></label>
        <label><span>Estimated Minutes</span><input name="estimated_mins" type="number" value="30" min="5" /></label>
        <button type="submit" class="btn-primary">Create Task</button>
      </form>
    `);
    $("#newTaskForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const body = Object.fromEntries(fd.entries());
      body.project_id = body.project_id ? Number(body.project_id) : null;
      body.due_at = body.due_at || null;
      body.estimated_mins = Number(body.estimated_mins || 30);
      await api("/api/tasks", { method: "POST", body: JSON.stringify(body) });
      closeModal();
      toast("Task created");
      loadProjectsAndTasks();
      refreshHealth();
    });
  });
}

function bindEvents() {
  $$(".nav-btn").forEach((btn) => btn.addEventListener("click", () => switchView(btn.dataset.view)));

  $("#globalProjectFilter").addEventListener("change", (e) => {
    state.activeProjectId = e.target.value ? Number(e.target.value) : null;
    if (state.activeView === "projects") loadProjectsAndTasks();
    if (state.activeView === "memory") loadMemories($("#memorySearchInput").value);
  });

  $("#newChatBtn").addEventListener("click", () => {
    state.activeConversationId = null;
    $("#chatMessages").innerHTML = `
      <div class="welcome-card">
        <h2>New J.A.R.V.I.S. Session</h2>
        <p>Ready for your next project objective or daily task command.</p>
      </div>`;
    loadConversations();
    switchView("chat");
  });

  $("#chatForm").addEventListener("submit", (e) => {
    e.preventDefault();
    sendChatMessage($("#chatInput").value);
  });

  $("#chatInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendChatMessage($("#chatInput").value);
    }
  });

  $$(".chip-btn").forEach((chip) => {
    chip.addEventListener("click", () => sendChatMessage(chip.dataset.prompt));
  });

  $("#brainDumpForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = $("#brainDumpInput").value.trim();
    if (!text) return;
    const res = await api("/api/brain-dump", {
      method: "POST",
      body: JSON.stringify({ text, project_id: state.activeProjectId }),
    });
    $("#brainDumpInput").value = "";
    toast(`Captured ${res.tasks_created.length} task(s) & ${res.memories_created.length} memory(s)`);
    await Promise.all([refreshHealth(), loadApprovalsAndActivity()]);
    if (state.activeView === "projects") loadProjectsAndTasks();
    if (state.activeView === "memory") loadMemories();
  });

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      $("#brainDumpInput").focus();
    }
  });

  $("#pendingBadgeBtn").addEventListener("click", () => switchView("chat"));

  $$("#taskStatusFilters .pill-filter").forEach((pill) => {
    pill.addEventListener("click", () => {
      $$("#taskStatusFilters .pill-filter").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      state.taskStatusFilter = pill.dataset.status;
      loadProjectsAndTasks();
    });
  });

  $("#memorySearchForm").addEventListener("submit", (e) => {
    e.preventDefault();
    loadMemories($("#memorySearchInput").value.trim());
  });
  $("#memoryResetBtn").addEventListener("click", () => {
    $("#memorySearchInput").value = "";
    loadMemories("");
  });
  $("#memoryCreateForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    await api("/api/memories", {
      method: "POST",
      body: JSON.stringify({
        kind: $("#memoryKindSelect").value,
        content: $("#memoryContentInput").value.trim(),
        project_id: state.activeProjectId,
      }),
    });
    $("#memoryContentInput").value = "";
    toast("Memory saved");
    loadMemories();
    refreshHealth();
  });

  $("#refreshBriefingBtn").addEventListener("click", loadBriefing);
  $("#habitCreateForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = $("#habitNameInput").value.trim();
    if (!name) return;
    try {
      await api("/api/habits", { method: "POST", body: JSON.stringify({ name }) });
      $("#habitNameInput").value = "";
      loadBriefing();
    } catch (err) {
      toast(err.message);
    }
  });

  $("#settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await api("/api/settings", {
      method: "POST",
      body: JSON.stringify({
        ollama_base_url: $("#settingOllamaUrl").value.trim(),
        ollama_model: $("#settingOllamaModel").value.trim(),
        ollama_embed_model: $("#settingEmbedModel").value.trim(),
        persona_prompt: $("#settingPersona").value.trim(),
      }),
    });
    toast("Settings saved");
    refreshHealth();
    $("#ollamaDiagResult").textContent = res.ollama.connected
      ? `Connected to Ollama (${res.ollama.models.length} models detected).`
      : "Settings saved. Ollama currently unreachable (Fallback Mode active).";
  });

  $("#testOllamaBtn").addEventListener("click", async () => {
    const data = await api("/api/settings");
    $("#ollamaDiagResult").textContent = data.ollama.connected
      ? `Connected to Ollama at ${data.ollama.base_url} (${data.ollama.models.length} models).`
      : `Not connected: ${data.ollama.error || "Check if 'ollama serve' is running."}`;
  });
}

async function init() {
  bindEvents();
  setupModals();
  await Promise.all([
    refreshHealth(),
    loadProjectFilterOptions(),
    loadConversations(),
    loadApprovalsAndActivity(),
  ]);
  setInterval(refreshHealth, 15000);
}

init();
