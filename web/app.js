const roomSummaryEl = document.getElementById("roomSummary");
const statusLineEl = document.getElementById("statusLine");
const serverUrlEl = document.getElementById("serverUrl");
const activeSessionEl = document.getElementById("activeSession");
const memberCountEl = document.getElementById("memberCount");
const chatTitleEl = document.getElementById("chatTitle");
const eventCountEl = document.getElementById("eventCount");
const membersEl = document.getElementById("members");
const chatFeedEl = document.getElementById("chatFeed");
const taskBoardEl = document.getElementById("taskBoard");
const protocolTaskTypeEl = document.getElementById("protocolTaskType");
const protocolLeadRuleEl = document.getElementById("protocolLeadRule");
const phaseRailEl = document.getElementById("phaseRail");
const dispatchPacketEl = document.getElementById("dispatchPacket");
const protocolEscalationEl = document.getElementById("protocolEscalation");
const protocolReasonEl = document.getElementById("protocolReason");

const memberTemplate = document.getElementById("memberTemplate");
const messageTemplate = document.getElementById("messageTemplate");
const systemTemplate = document.getElementById("systemTemplate");
const taskColumnTemplate = document.getElementById("taskColumnTemplate");
const taskTemplate = document.getElementById("taskTemplate");

const state = {
  serverUrl: "",
  activeSessionId: null,
  sessions: {}
};

const STATUS_COLUMNS = [
  { key: "todo", label: "Backlog" },
  { key: "doing", label: "In Flight" },
  { key: "review", label: "Review" },
  { key: "blocked", label: "Blocked" },
  { key: "done", label: "Done" }
];

const AGENT_FALLBACK_COLORS = [
  "#7dd3fc",
  "#2dd4bf",
  "#fda4af",
  "#fbbf24",
  "#c4b5fd",
  "#fb7185",
  "#93c5fd",
  "#86efac"
];

function fmtTime(iso) {
  try {
    return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  } catch {
    return iso || "-";
  }
}

function fmtDateTime(iso) {
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso || "-";
  }
}

function initials(name) {
  const clean = (name || "?").trim();
  if (!clean) {
    return "?";
  }
  const parts = clean.split(/\s+/).slice(0, 2);
  return parts.map((part) => part[0].toUpperCase()).join("");
}

function hashColor(value) {
  let hash = 0;
  for (const char of value || "") {
    hash = (hash << 5) - hash + char.charCodeAt(0);
    hash |= 0;
  }
  return AGENT_FALLBACK_COLORS[Math.abs(hash) % AGENT_FALLBACK_COLORS.length];
}

function agentProfile(session, agentId) {
  const agent = session?.agents?.[agentId];
  return {
    agent_id: agentId || "system",
    display_name: agent?.display_name || agentId || "System",
    role: agent?.role || (agentId ? "participant" : "system"),
    status: agent?.status || "system",
    accent: agent?.accent || hashColor(agentId || "system"),
    updated_at: agent?.updated_at || null
  };
}

function normalizeStatus(status) {
  const value = (status || "").toLowerCase();
  if (["todo", "backlog", "pending"].includes(value)) return "todo";
  if (["doing", "in_progress", "in-progress", "active"].includes(value)) return "doing";
  if (["review", "qa"].includes(value)) return "review";
  if (["blocked", "waiting"].includes(value)) return "blocked";
  if (["done", "completed", "closed"].includes(value)) return "done";
  if (["idle", "inactive", "parked"].includes(value)) return "idle";
  return "todo";
}

function eventSummary(event, session) {
  const source = agentProfile(session, event.source);
  const target = event.target ? agentProfile(session, event.target) : null;
  const taskRef = event.task_id ? `Task ${event.task_id}` : null;
  switch (event.type) {
    case "room_prepared":
      return {
        mode: "system",
        text: event.text || "Workspace prepared. Waiting for a concrete task before team synthesis.",
        tags: [event.type]
      };
    case "session_started":
      return {
        mode: "system",
        text: event.text || `${source.display_name} opened the room.`,
        tags: [event.type]
      };
    case "agent_registered":
      return {
        mode: "system",
        text: event.text || `${source.display_name} joined the room.`,
        tags: [event.type, source.role]
      };
    case "roster_updated":
      return {
        mode: "system",
        text: event.text || "The working roster changed for the next task.",
        tags: [event.type]
      };
    case "peer_message":
      return {
        mode: "chat",
        text: event.text || `${source.display_name} sent a direct teammate message.`,
        tags: [event.type, taskRef].filter(Boolean)
      };
    case "handoff":
    case "task_assigned":
      return {
        mode: "chat",
        text: event.text || `${source.display_name} handed work to ${target?.display_name || "another teammate"}.`,
        tags: [event.type, taskRef].filter(Boolean)
      };
    case "review":
    case "review_comment":
    case "review_requested":
      return {
        mode: "chat",
        text: event.text || `${source.display_name} posted a review update.`,
        tags: [event.type, taskRef].filter(Boolean)
      };
    case "finding":
    case "blocked":
      return {
        mode: "chat",
        text: event.text || `${source.display_name} raised an issue.`,
        tags: [event.type, taskRef].filter(Boolean)
      };
    case "implementation":
    case "status_update":
      return {
        mode: "chat",
        text: event.text || `${source.display_name} posted a status update.`,
        tags: [event.type, taskRef].filter(Boolean)
      };
    case "task_completed":
      return {
        mode: "chat",
        text: event.text || `${source.display_name} marked work complete.`,
        tags: [event.type, taskRef].filter(Boolean)
      };
    case "kickoff":
      return {
        mode: "system",
        text: event.text || "The room started coordinating work.",
        tags: [event.type]
      };
    default:
      return {
        mode: "chat",
        text: event.text || `${source.display_name} posted an update.`,
        tags: [event.type, taskRef].filter(Boolean)
      };
  }
}

function renderMembers(session) {
  const agents = Object.values(session?.agents || {});
  const activeAgents = agents.filter((agent) => normalizeStatus(agent.status) !== "idle");
  memberCountEl.textContent = String(activeAgents.length);
  membersEl.innerHTML = agents.length ? "" : '<div class="emptyState">No agents registered yet.</div>';

  agents
    .sort((a, b) => {
      const aIdle = normalizeStatus(a.status) === "idle" ? 1 : 0;
      const bIdle = normalizeStatus(b.status) === "idle" ? 1 : 0;
      if (aIdle !== bIdle) {
        return aIdle - bIdle;
      }
      return (a.display_name || a.agent_id).localeCompare(b.display_name || b.agent_id);
    })
    .forEach((agent) => {
      const node = memberTemplate.content.firstElementChild.cloneNode(true);
      node.style.setProperty("--agent-accent", agent.accent || hashColor(agent.agent_id));
      node.querySelector(".avatar").textContent = initials(agent.display_name || agent.agent_id);
      node.querySelector(".memberName").textContent = agent.display_name || agent.agent_id;
      node.querySelector(".memberRole").textContent = agent.role || "participant";
      node.querySelector(".presence").textContent = agent.status || "idle";
      node.querySelector(".presence").dataset.status = normalizeStatus(agent.status);
      node.querySelector(".memberMeta").textContent = `updated ${fmtDateTime(agent.updated_at)}`;
      membersEl.appendChild(node);
    });
}

function renderChat(session) {
  const events = [...(session?.events || [])].sort((a, b) => (a.id || 0) - (b.id || 0));
  eventCountEl.textContent = String(session?.event_count || events.length);
  chatFeedEl.innerHTML = events.length ? "" : '<div class="emptyState">No room messages yet.</div>';

  events.forEach((event) => {
    const source = agentProfile(session, event.source);
    const summary = eventSummary(event, session);
    if (summary.mode === "system") {
      const line = systemTemplate.content.firstElementChild.cloneNode(true);
      line.querySelector(".systemLabel").textContent = `${fmtTime(event.timestamp)} · ${summary.text}`;
      chatFeedEl.appendChild(line);
      return;
    }

    const node = messageTemplate.content.firstElementChild.cloneNode(true);
    node.style.setProperty("--agent-accent", source.accent);
    node.querySelector(".avatar").textContent = initials(source.display_name);
    node.querySelector(".messageName").textContent = source.display_name;
    node.querySelector(".messageRole").textContent = source.role || "participant";
    node.querySelector(".timestamp").textContent = fmtTime(event.timestamp);
    node.querySelector(".messageText").textContent = summary.text;

    const tagsEl = node.querySelector(".messageTags");
    summary.tags.filter(Boolean).forEach((tag) => {
      const chip = document.createElement("span");
      chip.className = "tag";
      chip.textContent = String(tag).replace(/_/g, " ");
      tagsEl.appendChild(chip);
    });

    if (event.metadata && Object.keys(event.metadata).length) {
      const metaChip = document.createElement("span");
      metaChip.className = "tag subtleTag";
      metaChip.textContent = Object.entries(event.metadata)
        .slice(0, 2)
        .map(([key, value]) => `${key}:${Array.isArray(value) ? value.join(",") : value}`)
        .join(" · ");
      tagsEl.appendChild(metaChip);
    }

    chatFeedEl.appendChild(node);
  });

  chatFeedEl.scrollTop = chatFeedEl.scrollHeight;
}

function renderTaskBoard(session) {
  const tasks = Object.values(session?.tasks || {});
  const grouped = Object.fromEntries(STATUS_COLUMNS.map((column) => [column.key, []]));
  tasks.forEach((task) => {
    grouped[normalizeStatus(task.status)].push(task);
  });

  taskBoardEl.innerHTML = "";
  STATUS_COLUMNS.forEach((column) => {
    const node = taskColumnTemplate.content.firstElementChild.cloneNode(true);
    node.dataset.column = column.key;
    node.querySelector(".taskColumnTitle").textContent = column.label;
    node.querySelector(".taskColumnCount").textContent = String(grouped[column.key].length);

    const body = node.querySelector(".taskColumnBody");
    if (!grouped[column.key].length) {
      body.innerHTML = '<div class="emptyState compact">No tasks</div>';
    } else {
      grouped[column.key]
        .sort((a, b) => (a.updated_at || "").localeCompare(b.updated_at || ""))
        .reverse()
        .forEach((task) => {
          const card = taskTemplate.content.firstElementChild.cloneNode(true);
          card.querySelector(".taskName").textContent = task.task_id;
          card.querySelector(".taskStatus").textContent = task.status || "unknown";
          card.querySelector(".taskSummary").textContent = task.summary || "No summary yet.";
          card.querySelector(".taskOwner").textContent = `Owner: ${task.owner || "-"}`;
          card.querySelector(".taskUpdated").textContent = `Updated ${fmtDateTime(task.updated_at)}`;
          body.appendChild(card);
        });
    }

    taskBoardEl.appendChild(node);
  });
}

function renderProtocol(session) {
  const protocol = session?.operating_protocol;
  const standby = session?.room_state === "standby";
  protocolTaskTypeEl.textContent = session?.task_type
    ? `${session.task_type}${session.task_size ? ` · ${session.task_size}` : ""}`
    : (standby ? "waiting for task" : "-");
  protocolLeadRuleEl.textContent = protocol?.control_plane?.rule || (standby ? "Lead stays idle until a concrete task arrives." : "-");
  protocolEscalationEl.textContent = protocol?.escalation_rule || (standby ? "No escalation path yet because no active task has started." : "-");
  const workstreamCount = (session?.workstreams || []).length;
  protocolReasonEl.textContent = session?.roster_reason
    ? `${session.roster_reason}${workstreamCount ? ` · ${workstreamCount} workstreams` : ""}`
    : (session?.workspace_note || "-");

  phaseRailEl.innerHTML = "";
  const phases = protocol?.phase_order || [];
  if (!phases.length) {
    phaseRailEl.innerHTML = '<div class="emptyState compact">No phase protocol</div>';
  } else {
    phases.forEach((phase) => {
      const node = document.createElement("span");
      node.className = "phaseStep";
      node.textContent = String(phase).replace(/_/g, " ");
      phaseRailEl.appendChild(node);
    });
  }

  dispatchPacketEl.innerHTML = "";
  const packet = protocol?.dispatch_packet || [];
  if (!packet.length) {
    dispatchPacketEl.innerHTML = '<div class="emptyState compact">No dispatch packet</div>';
  } else {
    packet.forEach((item) => {
      const node = document.createElement("span");
      node.className = "chip";
      node.textContent = String(item).replace(/_/g, " ");
      dispatchPacketEl.appendChild(node);
    });
  }
}

function render() {
  serverUrlEl.textContent = state.serverUrl || window.location.origin;
  activeSessionEl.textContent = state.activeSessionId || "none";
  const session = state.activeSessionId ? state.sessions[state.activeSessionId] : null;

  if (!session) {
    roomSummaryEl.textContent = "Waiting for a team session…";
    chatTitleEl.textContent = "No active session";
    statusLineEl.textContent = "No active team session yet. Use TeamViz tools to start one.";
    memberCountEl.textContent = "0";
    eventCountEl.textContent = "0";
    membersEl.innerHTML = '<div class="emptyState">No agents registered yet.</div>';
    chatFeedEl.innerHTML = '<div class="emptyState">No room messages yet.</div>';
    taskBoardEl.innerHTML = '<div class="emptyState">No tasks tracked.</div>';
    renderProtocol(null);
    return;
  }

  const agentCount = Object.keys(session.agents || {}).length;
  const activeAgentCount = Object.values(session.agents || {}).filter((agent) => normalizeStatus(agent.status) !== "idle").length;
  const standby = session.room_state === "standby";
  roomSummaryEl.textContent = standby
    ? `Workspace ready · ${session.project_dir || "no workspace path"}`
    : `${activeAgentCount} active · ${agentCount} known · ${session.project_dir || "no workspace path"}`;
  chatTitleEl.textContent = `${session.title || session.session_id}`;
  statusLineEl.textContent = standby
    ? (session.workspace_note || "Workspace prepared. Waiting for a concrete task before creating a team.")
    : `${session.event_count || (session.events || []).length} room messages · last update ${fmtDateTime(session.last_event_at)}`;

  renderMembers(session);
  renderChat(session);
  renderProtocol(session);
  renderTaskBoard(session);
}

function applySnapshot(snapshot) {
  state.serverUrl = snapshot.server_url || state.serverUrl;
  state.activeSessionId = snapshot.active_session_id || state.activeSessionId;
  state.sessions = snapshot.sessions || {};
  render();
}

async function loadSnapshot() {
  const response = await fetch("/api/state");
  const snapshot = await response.json();
  applySnapshot(snapshot);
}

function connectEvents() {
  const source = new EventSource("/api/events");
  source.onmessage = (event) => {
    const data = JSON.parse(event.data);
    applySnapshot(data.snapshot);
  };
  source.onerror = () => {
    source.close();
    setTimeout(connectEvents, 2000);
  };
}

loadSnapshot().then(() => {
  connectEvents();
  window.setInterval(() => {
    loadSnapshot().catch(() => {});
  }, 5000);
}).catch((error) => {
  statusLineEl.textContent = `Failed to load dashboard state: ${error}`;
});
