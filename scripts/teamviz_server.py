#!/usr/bin/env python3
"""Minimal stdio MCP server plus localhost dashboard for team visualization."""

from __future__ import annotations

import json
import os
import argparse
import queue
import socket
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from copy import deepcopy
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


PLUGIN_ROOT = Path(__file__).resolve().parent.parent
WEB_ROOT = PLUGIN_ROOT / "web"
CODEX_HOME = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()
TEAMVIZ_HOME = Path(os.environ.get("TEAMVIZ_HOME", CODEX_HOME / "teamviz")).expanduser()
DATA_ROOT = TEAMVIZ_HOME / "data"
STATE_FILE = DATA_ROOT / "state.json"
EVENTS_FILE = DATA_ROOT / "events.jsonl"
DEBUG_LOG_FILE = DATA_ROOT / "mcp-debug.log"
ACTIVE_FILE = TEAMVIZ_HOME / "active-dashboard.json"
DEFAULT_PORT = int(os.environ.get("TEAMVIZ_PORT", "4317"))
PROTOCOL_VERSION = "2024-11-05"
TRANSPORT_MODE = "content-length"
MAX_RECENT_EVENTS = int(os.environ.get("TEAMVIZ_MAX_EVENTS", "200"))
SERVER_VERSION = "0.2.0"

ROLE_LIBRARY: dict[str, dict[str, str]] = {
    "lead": {
        "agent_type": "default",
        "responsibility": "control plane, user alignment, task sequencing",
        "display_name": "Iris Lead",
        "accent": "#60a5fa",
    },
    "researcher": {
        "agent_type": "explorer/default",
        "responsibility": "discovery, architecture, docs, technical comparisons",
        "display_name": "Kian Research",
        "accent": "#34d399",
    },
    "backend-dev": {
        "agent_type": "worker",
        "responsibility": "backend implementation",
        "display_name": "Nia Backend",
        "accent": "#f59e0b",
    },
    "frontend-dev": {
        "agent_type": "worker",
        "responsibility": "frontend implementation",
        "display_name": "Mira Frontend",
        "accent": "#a78bfa",
    },
    "reviewer": {
        "agent_type": "default",
        "responsibility": "risk review, correctness review, regression review",
        "display_name": "Omar Review",
        "accent": "#f472b6",
    },
    "validator": {
        "agent_type": "default",
        "responsibility": "tests and runtime verification",
        "display_name": "Vera Validate",
        "accent": "#fb7185",
    },
    "e2e-tester": {
        "agent_type": "default",
        "responsibility": "browser flows and end-to-end verification",
        "display_name": "Evan E2E",
        "accent": "#22c55e",
    },
    "doc-writer": {
        "agent_type": "default",
        "responsibility": "documentation and structured writeups",
        "display_name": "Dara Docs",
        "accent": "#38bdf8",
    },
    "custodian": {
        "agent_type": "default",
        "responsibility": "workflow hygiene, compliance, repeatable checks",
        "display_name": "Cora Custodian",
        "accent": "#f97316",
    },
    "implementer-bugfix": {
        "agent_type": "worker",
        "responsibility": "targeted bug fix implementation",
        "display_name": "Riley Fix",
        "accent": "#facc15",
    },
    "implementer-refactor": {
        "agent_type": "worker",
        "responsibility": "safe refactor and cleanup",
        "display_name": "Remy Refactor",
        "accent": "#c084fc",
    },
    "implementer-ops": {
        "agent_type": "worker",
        "responsibility": "ops and automation implementation",
        "display_name": "Opal Ops",
        "accent": "#2dd4bf",
    },
}

TASK_PROFILES: dict[str, dict[str, Any]] = {
    "analysis": {
        "roles": ["lead", "researcher", "reviewer"],
        "reason": "Analysis work benefits from discovery plus a second-pass critique, but does not need implementers.",
    },
    "research": {
        "roles": ["lead", "researcher", "reviewer"],
        "reason": "Research work is primarily discovery with review pressure-testing.",
    },
    "backend": {
        "roles": ["lead", "researcher", "backend-dev", "reviewer", "validator"],
        "reason": "Backend-heavy delivery needs discovery, implementation, review, and runtime verification.",
    },
    "frontend": {
        "roles": ["lead", "researcher", "frontend-dev", "reviewer", "validator"],
        "reason": "Frontend-heavy delivery needs discovery, implementation, review, and runtime verification.",
    },
    "fullstack": {
        "roles": ["lead", "researcher", "backend-dev", "frontend-dev", "reviewer", "validator"],
        "reason": "Fullstack work benefits from explicit ownership splits across backend and frontend plus review and validation.",
    },
    "bugfix": {
        "roles": ["lead", "implementer-bugfix", "reviewer"],
        "reason": "Bug fixes usually need one focused implementer and a reviewer, not a full team.",
    },
    "e2e": {
        "roles": ["lead", "researcher", "e2e-tester", "reviewer"],
        "reason": "E2E-heavy work is driven by behavior validation rather than broad implementation.",
    },
    "docs": {
        "roles": ["lead", "researcher", "doc-writer", "reviewer"],
        "reason": "Documentation work benefits from discovery, a dedicated writer, and review.",
    },
    "ops": {
        "roles": ["lead", "researcher", "implementer-ops", "reviewer", "validator"],
        "reason": "Ops work still benefits from discovery, implementation, review, and verification.",
    },
    "refactor": {
        "roles": ["lead", "researcher", "implementer-refactor", "reviewer", "validator"],
        "reason": "Refactors need analysis, safe implementation, review, and regression validation.",
    },
}

PHASE_PROFILES: dict[str, list[str]] = {
    "analysis": ["orientation", "analysis", "review", "closeout"],
    "research": ["orientation", "research", "review", "closeout"],
    "backend": ["orientation", "research", "implementation", "review", "validation", "closeout"],
    "frontend": ["orientation", "research", "implementation", "review", "validation", "closeout"],
    "fullstack": ["orientation", "research", "implementation", "review", "validation", "closeout"],
    "bugfix": ["orientation", "implementation", "review", "validation", "closeout"],
    "e2e": ["orientation", "research", "validation", "review", "closeout"],
    "docs": ["orientation", "research", "drafting", "review", "closeout"],
    "ops": ["orientation", "research", "implementation", "review", "validation", "closeout"],
    "refactor": ["orientation", "research", "implementation", "review", "validation", "closeout"],
}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat()


def ensure_data_root() -> None:
    DATA_ROOT.mkdir(parents=True, exist_ok=True)


def write_active_runtime(server_url: str) -> None:
    ensure_data_root()
    ACTIVE_FILE.write_text(
        json.dumps(
            {
                "server_url": server_url,
                "plugin_root": str(PLUGIN_ROOT),
                "data_root": str(DATA_ROOT),
                "pid": os.getpid(),
                "updated_at": now_iso(),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def debug_log(message: str) -> None:
    ensure_data_root()
    try:
        with DEBUG_LOG_FILE.open("a", encoding="utf-8") as handle:
            handle.write(f"{now_iso()} {message}\n")
    except PermissionError:
        pass


def slugify_role(role: str) -> str:
    return role.strip().lower().replace(" ", "-").replace("_", "-")


def classify_task_from_summary(task_summary: str) -> str:
    summary = (task_summary or "").lower()
    if any(word in summary for word in ["docs", "documentation", "readme", "migration guide", "spec"]):
        return "docs"
    if any(word in summary for word in ["e2e", "playwright", "browser", "qa", "test flow", "ui test"]):
        return "e2e"
    if any(word in summary for word in ["bug", "fix", "regression", "hotfix", "broken"]):
        return "bugfix"
    if any(word in summary for word in ["refactor", "cleanup", "restructure"]):
        return "refactor"
    if any(word in summary for word in ["ops", "deploy", "infra", "pipeline", "ci", "automation"]):
        return "ops"
    if any(word in summary for word in ["frontend", "ui", "ux", "component", "layout", "css"]):
        return "frontend"
    if any(word in summary for word in ["backend", "api", "service", "database", "endpoint", "server"]):
        return "backend"
    if any(word in summary for word in ["research", "analyze", "analysis", "compare", "investigate", "evaluate"]):
        return "research"
    return "fullstack"


def classify_task(task_summary: str, task_type: str | None = None) -> str:
    inferred = classify_task_from_summary(task_summary)
    if task_type:
        normalized = slugify_role(task_type)
        if normalized in TASK_PROFILES:
            if normalized in {"analysis", "research"} and inferred not in {"analysis", "research"}:
                return inferred
            return normalized
    return inferred


def split_role_instance(role: str) -> tuple[str, str]:
    normalized = slugify_role(role)
    for base_role in sorted(ROLE_LIBRARY.keys(), key=len, reverse=True):
        if normalized == base_role:
            return base_role, ""
        if normalized.startswith(base_role + "-"):
            return base_role, normalized[len(base_role) + 1 :]
    return normalized, ""


def humanize_instance_suffix(suffix: str) -> str:
    if not suffix:
        return ""
    return suffix.replace("-", " ").title()


def estimate_task_size(task_summary: str, task_type: str) -> str:
    summary = (task_summary or "").lower()
    score = 0
    if task_type in {"backend", "frontend", "fullstack", "ops", "refactor"}:
        score += 2
    if task_type in {"docs", "research", "analysis"}:
        score += 1
    if len(summary.split()) >= 20:
        score += 1
    if any(word in summary for word in ["large", "complex", "multiple", "multi", "parallel", "cross-team", "migration", "redesign", "platform", "system", "workflow", "end-to-end"]):
        score += 2
    if any(word in summary for word in ["small", "tiny", "minor", "quick", "simple", "rename", "typo", "copy tweak"]):
        score -= 2
    if any(word in summary for word in ["urgent", "hotfix", "single issue", "one bug"]):
        score -= 1
    if score >= 4:
        return "large"
    if score >= 2:
        return "medium"
    return "small"


def should_parallelize_research(task_summary: str, task_type: str, task_size: str) -> bool:
    summary = (task_summary or "").lower()
    if task_size == "large":
        return True
    return any(
        word in summary
        for word in [
            "compare",
            "alternatives",
            "audit",
            "many files",
            "many modules",
            "independent directions",
            "multiple directions",
            "tradeoffs",
        ]
    ) or task_type in {"research", "analysis"} and "parallel" in summary


def should_parallelize_build(task_summary: str, task_type: str, task_size: str) -> bool:
    summary = (task_summary or "").lower()
    if task_size == "large":
        return True
    return any(
        word in summary
        for word in [
            "multiple modules",
            "multiple endpoints",
            "independent slices",
            "parallel",
            "multi-module",
            "two flows",
            "several pages",
            "several services",
        ]
    ) and task_type in {"backend", "frontend", "fullstack", "ops", "refactor", "bugfix"}


def choose_roles_for_task(task_summary: str, task_type: str, task_size: str) -> tuple[list[str], str]:
    summary = (task_summary or "").lower()
    profile = TASK_PROFILES[task_type]
    roles = profile["roles"][:]
    reason = profile["reason"]

    if task_type in {"analysis", "research"} and should_parallelize_research(task_summary, task_type, task_size):
        roles = ["lead", "researcher-1", "researcher-2", "reviewer"]
        reason = "Large or multi-direction analysis should split researchers in parallel, then synthesize through review."
    elif task_type == "docs":
        roles = ["lead", "researcher", "doc-writer", "reviewer"]
        if should_parallelize_research(task_summary, task_type, task_size):
            roles = ["lead", "researcher-1", "researcher-2", "doc-writer", "reviewer"]
            reason = "Documentation work can parallelize discovery by volume or direction before drafting converges."
    elif task_type == "backend":
        roles = ["lead", "researcher", "backend-dev", "reviewer", "validator"]
        if should_parallelize_build(task_summary, task_type, task_size):
            roles = ["lead", "researcher", "backend-dev-1", "backend-dev-2", "reviewer", "validator"]
            reason = "Backend work can split across independent slices while keeping a separate reviewer and validator."
    elif task_type == "frontend":
        roles = ["lead", "researcher", "frontend-dev", "reviewer", "validator"]
        if should_parallelize_build(task_summary, task_type, task_size):
            roles = ["lead", "researcher", "frontend-dev-1", "frontend-dev-2", "reviewer", "validator"]
            reason = "Frontend work can split across independent UI slices while keeping review and validation separate."
    elif task_type == "fullstack":
        roles = ["lead", "researcher", "backend-dev", "frontend-dev", "reviewer", "validator"]
        if should_parallelize_research(task_summary, task_type, task_size):
            roles = ["lead", "researcher-1", "researcher-2", "backend-dev", "frontend-dev", "reviewer", "validator"]
            reason = "Large fullstack work should parallelize independent research, then execute backend and frontend lanes concurrently."
    elif task_type == "bugfix":
        if task_size == "small" and any(word in summary for word in ["minor", "tiny", "quick", "single issue"]):
            roles = ["lead", "implementer-bugfix"]
            reason = "Small bugfixes do not need a full review train unless risk is elevated."
        else:
            roles = ["lead", "implementer-bugfix", "reviewer"]
        if should_parallelize_build(task_summary, task_type, task_size):
            roles = ["lead", "researcher", "implementer-bugfix-1", "implementer-bugfix-2", "reviewer", "validator"]
            reason = "Cross-cutting regressions benefit from one discovery lane, parallel fix lanes, then review and validation."
    elif task_type == "ops":
        roles = ["lead", "researcher", "implementer-ops", "reviewer", "validator"]
        if should_parallelize_build(task_summary, task_type, task_size):
            roles = ["lead", "researcher", "implementer-ops-1", "implementer-ops-2", "reviewer", "validator"]
            reason = "Operational work can parallelize across independent automation or pipeline slices."
    elif task_type == "refactor":
        roles = ["lead", "researcher", "implementer-refactor", "reviewer", "validator"]
        if should_parallelize_build(task_summary, task_type, task_size):
            roles = ["lead", "researcher", "implementer-refactor-1", "implementer-refactor-2", "reviewer", "validator"]
            reason = "Large refactors should split into independent slices while preserving separate review and validation."

    return roles, reason


def first_role(roles: list[str], prefix: str) -> str | None:
    for role in roles:
        if slugify_role(role) == prefix or slugify_role(role).startswith(prefix + "-"):
            return slugify_role(role)
    return None


def all_roles(roles: list[str], prefix: str) -> list[str]:
    return [slugify_role(role) for role in roles if slugify_role(role) == prefix or slugify_role(role).startswith(prefix + "-")]


def first_matching_role(roles: list[str], prefixes: list[str]) -> str | None:
    for prefix in prefixes:
        match = first_role(roles, prefix)
        if match:
            return match
    return None


def normalize_requested_role(role: str, task_type: str) -> str:
    normalized = slugify_role(role)
    alias_map = {
        "research": "researcher",
        "qa": "validator",
        "tester": "validator",
        "writer": "doc-writer",
        "designer": "frontend-dev",
        "frontend-designer": "frontend-dev",
        "ui-designer": "frontend-dev",
        "ux-designer": "frontend-dev",
        "product-designer": "frontend-dev",
        "architect": "researcher",
    }
    if normalized in alias_map:
        normalized = alias_map[normalized]
    if normalized in {"implementer", "builder", "developer"}:
        task_defaults = {
            "bugfix": "implementer-bugfix",
            "refactor": "implementer-refactor",
            "ops": "implementer-ops",
            "backend": "backend-dev",
            "frontend": "frontend-dev",
            "fullstack": "backend-dev",
            "docs": "doc-writer",
        }
        normalized = task_defaults.get(task_type, "implementer-bugfix")
    return normalized


def normalize_requested_roles(roles: list[str], task_type: str) -> list[str]:
    normalized_roles: list[str] = []
    for role in roles:
        candidate = normalize_requested_role(role, task_type)
        if candidate not in normalized_roles:
            normalized_roles.append(candidate)
    return normalized_roles


def build_workstreams(task_summary: str, task_type: str, task_size: str, roles: list[str]) -> list[dict[str, Any]]:
    streams: list[dict[str, Any]] = []
    normalized_roles = [slugify_role(role) for role in roles]
    researcher_roles = all_roles(normalized_roles, "researcher")
    backend_roles = all_roles(normalized_roles, "backend-dev")
    frontend_roles = all_roles(normalized_roles, "frontend-dev")
    bugfix_roles = all_roles(normalized_roles, "implementer-bugfix")
    ops_roles = all_roles(normalized_roles, "implementer-ops")
    refactor_roles = all_roles(normalized_roles, "implementer-refactor")
    doc_roles = all_roles(normalized_roles, "doc-writer")
    reviewer_role = first_role(normalized_roles, "reviewer")
    validator_role = first_role(normalized_roles, "validator") or first_role(normalized_roles, "e2e-tester")

    if researcher_roles:
        if len(researcher_roles) == 1:
            streams.append(
                {
                    "id": f"{task_type}-research",
                    "title": "Research / Orientation",
                    "owner_role": researcher_roles[0],
                    "summary": f"Map the task surface and produce findings for: {task_summary}",
                    "initial_status": "doing",
                    "parallel_group": "research",
                    "depends_on": [],
                }
            )
        else:
            for index, owner_role in enumerate(researcher_roles, start=1):
                streams.append(
                    {
                        "id": f"{task_type}-research-{index}",
                        "title": f"Research Lane {index}",
                        "owner_role": owner_role,
                        "summary": f"Research an independent direction or volume slice for: {task_summary}",
                        "initial_status": "doing",
                        "parallel_group": "research",
                        "depends_on": [],
                    }
                )

    if task_type == "docs":
        draft_depends = [stream["id"] for stream in streams if stream["parallel_group"] == "research"]
        for index, owner_role in enumerate(doc_roles or [], start=1):
            streams.append(
                {
                    "id": f"docs-draft-{index}",
                    "title": f"Draft Lane {index}",
                    "owner_role": owner_role,
                    "summary": "Draft the user-facing document based on aligned findings.",
                    "initial_status": "todo" if draft_depends else "doing",
                    "parallel_group": "draft",
                    "depends_on": draft_depends,
                }
            )
    if task_type in {"backend", "fullstack"}:
        build_depends = [stream["id"] for stream in streams if stream["parallel_group"] == "research"]
        for index, owner_role in enumerate(backend_roles or [], start=1):
            streams.append(
                {
                    "id": f"backend-slice-{index}",
                    "title": f"Backend Slice {index}",
                    "owner_role": owner_role,
                    "summary": "Implement an independent backend slice with tests and migration-safe behavior.",
                    "initial_status": "todo" if build_depends else "doing",
                    "parallel_group": "build",
                    "depends_on": build_depends,
                }
            )
    if task_type in {"frontend", "fullstack"}:
        build_depends = [stream["id"] for stream in streams if stream["parallel_group"] == "research"]
        for index, owner_role in enumerate(frontend_roles or [], start=1):
            streams.append(
                {
                    "id": f"frontend-slice-{index}",
                    "title": f"Frontend Slice {index}",
                    "owner_role": owner_role,
                    "summary": "Implement an independent frontend slice with visual and state integrity.",
                    "initial_status": "todo" if build_depends else "doing",
                    "parallel_group": "build",
                    "depends_on": build_depends,
                }
            )
    if task_type == "bugfix":
        build_depends = [stream["id"] for stream in streams if stream["parallel_group"] == "research"]
        for index, owner_role in enumerate(bugfix_roles or [], start=1):
            streams.append(
                {
                    "id": f"bugfix-lane-{index}",
                    "title": f"Bugfix Lane {index}",
                    "owner_role": owner_role,
                    "summary": "Fix a scoped regression slice and capture proof of the fix.",
                    "initial_status": "todo" if build_depends else "doing",
                    "parallel_group": "build",
                    "depends_on": build_depends,
                }
            )
    if task_type == "ops":
        build_depends = [stream["id"] for stream in streams if stream["parallel_group"] == "research"]
        for index, owner_role in enumerate(ops_roles or [], start=1):
            streams.append(
                {
                    "id": f"ops-lane-{index}",
                    "title": f"Ops Lane {index}",
                    "owner_role": owner_role,
                    "summary": "Implement an automation or infra slice that can proceed independently.",
                    "initial_status": "todo" if build_depends else "doing",
                    "parallel_group": "build",
                    "depends_on": build_depends,
                }
            )
    if task_type == "refactor":
        build_depends = [stream["id"] for stream in streams if stream["parallel_group"] == "research"]
        for index, owner_role in enumerate(refactor_roles or [], start=1):
            streams.append(
                {
                    "id": f"refactor-lane-{index}",
                    "title": f"Refactor Lane {index}",
                    "owner_role": owner_role,
                    "summary": "Refactor an independent slice while preserving behavior and testability.",
                    "initial_status": "todo" if build_depends else "doing",
                    "parallel_group": "build",
                    "depends_on": build_depends,
                }
            )
    if reviewer_role:
        review_depends = [stream["id"] for stream in streams if stream["parallel_group"] in {"build", "draft", "research"}]
        streams.append(
            {
                "id": f"{task_type}-review",
                "title": "Review",
                "owner_role": reviewer_role,
                "summary": "Review the completed work against risk, correctness, and project-specific quality dimensions.",
                "initial_status": "todo",
                "parallel_group": "review",
                "depends_on": review_depends,
            }
        )
    if validator_role:
        validate_depends = [stream["id"] for stream in streams if stream["parallel_group"] in {"build", "review", "draft"}]
        streams.append(
            {
                "id": f"{task_type}-validation",
                "title": "Validation",
                "owner_role": validator_role,
                "summary": "Validate runtime behavior, tests, or browser flows before closeout.",
                "initial_status": "todo",
                "parallel_group": "validation",
                "depends_on": validate_depends,
            }
        )
    return streams


def role_profile(role: str) -> dict[str, str]:
    normalized = slugify_role(role)
    base_role, suffix = split_role_instance(normalized)
    base = ROLE_LIBRARY.get(base_role, {})
    display_name = base.get("display_name") or base_role.replace("-", " ").title()
    if suffix:
        display_name = f"{display_name} {humanize_instance_suffix(suffix)}"
    agent_id = normalized
    return {
        "role": normalized,
        "agent_id": agent_id,
        "display_name": display_name,
        "agent_type": base.get("agent_type", "default"),
        "responsibility": base.get("responsibility", "custom responsibility"),
        "accent": base.get("accent", "#94a3b8"),
        "status": "active",
    }


def bootstrap_chat_script(plan: dict[str, Any], primary_task_id: str) -> list[dict[str, Any]]:
    """Seed the room with short, workgroup-like coordination messages."""
    roles = [agent["role"] for agent in plan["agents"]]
    reviewer_role = first_matching_role(roles, ["reviewer"])
    validator_role = first_matching_role(roles, ["validator", "e2e-tester"])
    script: list[dict[str, Any]] = []

    workstreams_by_group: dict[str, list[dict[str, Any]]] = {}
    for workstream in plan["workstreams"]:
        workstreams_by_group.setdefault(workstream["parallel_group"], []).append(workstream)

    for streams in workstreams_by_group.values():
        if len(streams) < 2:
            continue
        ordered_streams = sorted(streams, key=lambda item: item["id"])
        for current, nxt in zip(ordered_streams, ordered_streams[1:]):
            script.append(
                {
                    "event_type": "peer_message",
                    "source": current["owner_role"],
                    "target": nxt["owner_role"],
                    "task_id": current["id"],
                    "text": f"I am covering {current['title'].lower()}. Sync here before we converge on review.",
                    "metadata": {
                        "parallel_group": current["parallel_group"],
                        "depends_on": current["depends_on"],
                    },
                }
            )

    for workstream in plan["workstreams"]:
        owner_role = workstream["owner_role"]
        if owner_role in {reviewer_role, validator_role, "lead"}:
            continue
        target_role = reviewer_role or validator_role
        if not target_role:
            continue
        script.append(
            {
                "event_type": "peer_message",
                "source": owner_role,
                "target": target_role,
                "task_id": workstream["id"],
                "text": f"I picked up {workstream['title']}. I will hand this over with evidence once the lane is ready.",
                "metadata": {
                    "parallel_group": workstream["parallel_group"],
                    "depends_on": workstream["depends_on"],
                },
            }
        )

    if reviewer_role and validator_role:
        script.append(
            {
                "event_type": "peer_message",
                "source": reviewer_role,
                "target": validator_role,
                "task_id": primary_task_id,
                "text": "Hold the validation lane until review clears the build lanes. I will hand off once findings are resolved.",
                "metadata": {
                    "phase": "review_to_validation",
                },
            }
        )

    return script


def operating_protocol(task_type: str, agents: list[dict[str, str]]) -> dict[str, Any]:
    roles = [agent["role"] for agent in agents]
    implementer_roles = [role for role in roles if role.startswith("backend") or role.startswith("frontend") or role.startswith("implementer") or role == "doc-writer"]
    reviewer_roles = [role for role in roles if role == "reviewer"]
    validator_roles = [role for role in roles if role in {"validator", "e2e-tester"}]
    return {
        "control_plane": {
            "lead_role": "lead",
            "rule": "The main conversation is the control plane. Lead owns scope, sequencing, and phase transitions.",
        },
        "dispatch_packet": [
            "scope",
            "inputs_and_dependencies",
            "acceptance_criteria",
            "expected_evidence",
        ],
        "phase_order": PHASE_PROFILES.get(task_type, PHASE_PROFILES["fullstack"]),
        "review_policy": {
            "separate_creation_and_review": bool(implementer_roles and reviewer_roles),
            "separate_validation": bool(validator_roles),
            "rule": "Creation, review, and validation should stay separate when the roster supports it.",
        },
        "peer_handoff_rule": "Specialists can hand work directly to reviewer or validator when the dependency is clear; lead remains the phase control plane.",
        "visibility_rule": "Every meaningful subagent action should be mirrored into TeamViz under that agent's own name, not collapsed into lead-only updates.",
        "parallelism_rule": "Researchers may split by volume or independent direction. Builders should split only across independent slices, never across blocking chains.",
        "escalation_rule": "After 3 failed attempts, repeated blockers, or an irreversible decision, escalate back to lead.",
        "slicing_rule": "Prefer vertical slices and independent parallel workstreams. Do not split sequential dependencies across agents.",
    }


def synthesize_team(
    task_summary: str,
    task_type: str | None = None,
    include_custodian: bool = False,
    roles: list[str] | None = None,
) -> dict[str, Any]:
    effective_type = classify_task(task_summary, task_type)
    task_size = estimate_task_size(task_summary, effective_type)
    if roles:
        ordered_roles = normalize_requested_roles([role for role in roles if role.strip()], effective_type)
        if "lead" not in ordered_roles:
            ordered_roles = ["lead", *ordered_roles]
        reason = "Used explicit role list supplied by the caller and normalized it to task-specific TeamViz roles."
    else:
        ordered_roles, reason = choose_roles_for_task(task_summary, effective_type, task_size)
    if include_custodian and "custodian" not in ordered_roles:
        ordered_roles.append("custodian")
        reason = f"{reason} Added custodian because the task was marked long-running or compliance-heavy."
    agents = [role_profile(role) for role in ordered_roles]
    workstreams = build_workstreams(task_summary, effective_type, task_size, ordered_roles)
    return {
        "task_type": effective_type,
        "task_size": task_size,
        "reason": reason,
        "agents": agents,
        "workstreams": workstreams,
        "operating_protocol": operating_protocol(effective_type, agents),
    }


@dataclass
class TeamVizStore:
    lock: threading.RLock = field(default_factory=threading.RLock)
    sessions: dict[str, dict[str, Any]] = field(default_factory=dict)
    active_session_id: str | None = None
    server_url: str | None = None
    subscribers: list[queue.Queue[str]] = field(default_factory=list)
    state_mtime: float | None = None
    events_mtime: float | None = None

    def __post_init__(self) -> None:
        ensure_data_root()
        self._load()

    def _load(self) -> None:
        self._load_state()
        self._load_events()

    def _empty_session(self, session_id: str) -> dict[str, Any]:
        return {
            "session_id": session_id,
            "title": session_id,
            "project_dir": None,
            "started_at": now_iso(),
            "room_state": "standby",
            "workspace_note": None,
            "task_type": None,
            "task_size": None,
            "roster_reason": None,
            "operating_protocol": None,
            "workstreams": [],
            "agents": {},
            "tasks": {},
            "event_count": 0,
            "last_event_at": None,
            "events": [],
        }

    def _normalize_session(self, session_id: str, raw: dict[str, Any]) -> dict[str, Any]:
        legacy_events = raw.get("events") or []
        last_event_at = raw.get("last_event_at")
        if not last_event_at and legacy_events:
            last_event_at = legacy_events[-1].get("timestamp")
        return {
            "session_id": raw.get("session_id", session_id),
            "title": raw.get("title") or session_id,
            "project_dir": raw.get("project_dir"),
            "started_at": raw.get("started_at") or now_iso(),
            "room_state": raw.get("room_state") or "standby",
            "workspace_note": raw.get("workspace_note"),
            "task_type": raw.get("task_type"),
            "task_size": raw.get("task_size"),
            "roster_reason": raw.get("roster_reason"),
            "operating_protocol": deepcopy(raw.get("operating_protocol")),
            "workstreams": deepcopy(raw.get("workstreams") or []),
            "agents": deepcopy(raw.get("agents") or {}),
            "tasks": deepcopy(raw.get("tasks") or {}),
            "event_count": raw.get("event_count", len(legacy_events)),
            "last_event_at": last_event_at,
            "events": deepcopy(legacy_events[-MAX_RECENT_EVENTS:]),
        }

    def _load_state(self) -> None:
        if not STATE_FILE.exists():
            return
        try:
            payload = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return
        self.sessions = {
            session_id: self._normalize_session(session_id, session)
            for session_id, session in (payload.get("sessions") or {}).items()
        }
        self.active_session_id = payload.get("active_session_id")
        self.server_url = payload.get("server_url")
        self.state_mtime = STATE_FILE.stat().st_mtime

    def _load_events(self) -> None:
        for session in self.sessions.values():
            session["events"] = []
        if not EVENTS_FILE.exists():
            self.events_mtime = None
            return
        try:
            lines = EVENTS_FILE.read_text(encoding="utf-8").splitlines()
        except OSError:
            return
        for line in lines:
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            session_id = entry.get("session_id")
            if not session_id:
                continue
            session = self.sessions.setdefault(session_id, self._empty_session(session_id))
            event = {
                "id": entry.get("id"),
                "timestamp": entry.get("timestamp"),
                "type": entry.get("type"),
                "source": entry.get("source"),
                "target": entry.get("target"),
                "task_id": entry.get("task_id"),
                "text": entry.get("text", ""),
                "metadata": entry.get("metadata") or {},
            }
            session["events"].append(event)
            if len(session["events"]) > MAX_RECENT_EVENTS:
                session["events"] = session["events"][-MAX_RECENT_EVENTS:]
            session["event_count"] = max(session.get("event_count", 0), int(entry.get("id") or 0))
            session["last_event_at"] = entry.get("timestamp") or session.get("last_event_at")
        self.events_mtime = EVENTS_FILE.stat().st_mtime

    def _refresh_from_disk_if_needed(self) -> None:
        state_mtime = STATE_FILE.stat().st_mtime if STATE_FILE.exists() else None
        events_mtime = EVENTS_FILE.stat().st_mtime if EVENTS_FILE.exists() else None
        state_reloaded = False
        if state_mtime != self.state_mtime:
            self._load_state()
            state_reloaded = True
        if state_reloaded or events_mtime != self.events_mtime:
            self._load_events()

    def _persistable_snapshot(self) -> dict[str, Any]:
        sessions: dict[str, dict[str, Any]] = {}
        for session_id, session in self.sessions.items():
            sessions[session_id] = {
                "session_id": session["session_id"],
                "title": session.get("title"),
                "project_dir": session.get("project_dir"),
                "started_at": session.get("started_at"),
                "room_state": session.get("room_state") or "standby",
                "workspace_note": session.get("workspace_note"),
                "task_type": session.get("task_type"),
                "task_size": session.get("task_size"),
                "roster_reason": session.get("roster_reason"),
                "operating_protocol": deepcopy(session.get("operating_protocol")),
                "workstreams": deepcopy(session.get("workstreams") or []),
                "agents": deepcopy(session.get("agents") or {}),
                "tasks": deepcopy(session.get("tasks") or {}),
                "event_count": session.get("event_count", len(session.get("events") or [])),
                "last_event_at": session.get("last_event_at"),
            }
        return {
            "server_url": self.server_url,
            "active_session_id": self.active_session_id,
            "sessions": sessions,
        }

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            self._refresh_from_disk_if_needed()
            return {
                "server_url": self.server_url,
                "active_session_id": self.active_session_id,
                "sessions": deepcopy(self.sessions),
            }

    def save(self) -> None:
        payload = self._persistable_snapshot()
        STATE_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        self.state_mtime = STATE_FILE.stat().st_mtime

    def broadcast(self) -> None:
        payload = json.dumps({"snapshot": self.snapshot()})
        stale: list[queue.Queue[str]] = []
        for sub in self.subscribers:
            try:
                sub.put_nowait(payload)
            except Exception:
                stale.append(sub)
        for sub in stale:
            if sub in self.subscribers:
                self.subscribers.remove(sub)

    def set_server_url(self, server_url: str) -> None:
        with self.lock:
            self.server_url = server_url
            self.save()

    def start_session(self, session_id: str, title: str, project_dir: str | None) -> dict[str, Any]:
        with self.lock:
            session = self.sessions.get(session_id)
            if not session:
                session = self._empty_session(session_id)
                session["title"] = title or session_id
                session["project_dir"] = project_dir
                self.sessions[session_id] = session
            else:
                if title:
                    session["title"] = title
                if project_dir:
                    session["project_dir"] = project_dir
            self.active_session_id = session_id
            self.save()
            self.broadcast()
            return session

    def set_room_state(
        self,
        session_id: str,
        room_state: str,
        workspace_note: str | None = None,
    ) -> dict[str, Any]:
        with self.lock:
            session = self._require_session(session_id)
            session["room_state"] = room_state
            if workspace_note is not None:
                session["workspace_note"] = workspace_note
            self.save()
            self.broadcast()
            return deepcopy(session)

    def set_session_protocol(
        self,
        session_id: str,
        task_type: str,
        task_size: str,
        roster_reason: str,
        protocol: dict[str, Any],
        workstreams: list[dict[str, Any]],
    ) -> dict[str, Any]:
        with self.lock:
            session = self._require_session(session_id)
            session["room_state"] = "active"
            session["task_type"] = task_type
            session["task_size"] = task_size
            session["roster_reason"] = roster_reason
            session["operating_protocol"] = deepcopy(protocol)
            session["workstreams"] = deepcopy(workstreams)
            self.save()
            self.broadcast()
            return deepcopy(session)

    def register_agent(self, session_id: str, agent_id: str, role: str | None, status: str | None) -> dict[str, Any]:
        with self.lock:
            session = self._require_session(session_id)
            session["agents"][agent_id] = {
                "agent_id": agent_id,
                "display_name": agent_id,
                "role": role,
                "status": status or "idle",
                "updated_at": now_iso(),
            }
            self.save()
            self.broadcast()
            return session["agents"][agent_id]

    def upsert_agent(
        self,
        session_id: str,
        agent_id: str,
        role: str | None,
        status: str | None,
        display_name: str | None,
        accent: str | None,
    ) -> dict[str, Any]:
        with self.lock:
            session = self._require_session(session_id)
            current = session["agents"].get(agent_id, {"agent_id": agent_id})
            session["agents"][agent_id] = {
                "agent_id": agent_id,
                "display_name": display_name or current.get("display_name") or agent_id,
                "role": role or current.get("role"),
                "status": status or current.get("status") or "idle",
                "accent": accent or current.get("accent"),
                "updated_at": now_iso(),
            }
            self.save()
            self.broadcast()
            return session["agents"][agent_id]

    def sync_team_roster(self, session_id: str, planned_agents: list[dict[str, str]]) -> dict[str, list[dict[str, Any]]]:
        with self.lock:
            session = self._require_session(session_id)
            desired_ids = {agent["agent_id"] for agent in planned_agents}
            added: list[dict[str, Any]] = []
            reused: list[dict[str, Any]] = []
            parked: list[dict[str, Any]] = []

            for agent in planned_agents:
                agent_id = agent["agent_id"]
                current = session["agents"].get(agent_id)
                next_agent = {
                    "agent_id": agent_id,
                    "display_name": (current or {}).get("display_name") or agent["display_name"],
                    "role": agent["role"],
                    "status": "active",
                    "accent": (current or {}).get("accent") or agent["accent"],
                    "updated_at": now_iso(),
                }
                session["agents"][agent_id] = next_agent
                if current:
                    reused.append(deepcopy(next_agent))
                else:
                    added.append(deepcopy(next_agent))

            for agent_id, current in list(session["agents"].items()):
                if agent_id in desired_ids:
                    continue
                current["status"] = "parked"
                current["updated_at"] = now_iso()
                parked.append(deepcopy(current))

            self.save()
            self.broadcast()
            return {
                "added": added,
                "reused": reused,
                "parked": parked,
                "active": [deepcopy(session["agents"][agent["agent_id"]]) for agent in planned_agents],
            }

    def update_task(self, session_id: str, task_id: str, status: str, owner: str | None, summary: str | None) -> dict[str, Any]:
        with self.lock:
            session = self._require_session(session_id)
            session["tasks"][task_id] = {
                "task_id": task_id,
                "status": status,
                "owner": owner,
                "summary": summary,
                "updated_at": now_iso(),
            }
            self.save()
            self.broadcast()
            return session["tasks"][task_id]

    def emit_event(
        self,
        session_id: str,
        event_type: str,
        source: str | None,
        target: str | None,
        task_id: str | None,
        text: str | None,
        metadata: dict[str, Any] | None,
    ) -> dict[str, Any]:
        with self.lock:
            session = self._require_session(session_id)
            event = {
                "id": session.get("event_count", len(session["events"])) + 1,
                "timestamp": now_iso(),
                "type": event_type,
                "source": source,
                "target": target,
                "task_id": task_id,
                "text": text or "",
                "metadata": metadata or {},
            }
            session["events"].append(event)
            if len(session["events"]) > MAX_RECENT_EVENTS:
                session["events"] = session["events"][-MAX_RECENT_EVENTS:]
            session["event_count"] = event["id"]
            session["last_event_at"] = event["timestamp"]
            with EVENTS_FILE.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({"session_id": session_id, **event}) + "\n")
            self.events_mtime = EVENTS_FILE.stat().st_mtime
            self.save()
            self.broadcast()
            return event

    def _require_session(self, session_id: str) -> dict[str, Any]:
        session = self.sessions.get(session_id)
        if not session:
            raise KeyError(f"Unknown session_id: {session_id}")
        return session


STORE = TeamVizStore()


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "TeamViz/0.1"

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write("[teamviz:web] " + format % args + "\n")

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._serve_file(WEB_ROOT / "index.html", "text/html; charset=utf-8")
            return
        if parsed.path == "/app.js":
            self._serve_file(WEB_ROOT / "app.js", "application/javascript; charset=utf-8")
            return
        if parsed.path == "/styles.css":
            self._serve_file(WEB_ROOT / "styles.css", "text/css; charset=utf-8")
            return
        if parsed.path == "/api/state":
            body = json.dumps(STORE.snapshot()).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/api/events":
            self._serve_sse()
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def _serve_file(self, path: Path, content_type: str) -> None:
        if not path.exists():
            self.send_error(HTTPStatus.NOT_FOUND, "Missing asset")
            return
        body = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_sse(self) -> None:
        sub: queue.Queue[str] = queue.Queue()
        STORE.subscribers.append(sub)
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        try:
            self.wfile.write(f"data: {json.dumps({'snapshot': STORE.snapshot()})}\n\n".encode("utf-8"))
            self.wfile.flush()
            while True:
                try:
                    payload = sub.get(timeout=5)
                except queue.Empty:
                    payload = json.dumps({"snapshot": STORE.snapshot()})
                self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            if sub in STORE.subscribers:
                STORE.subscribers.remove(sub)


def choose_port(start_port: int) -> int:
    for port in range(start_port, start_port + 25):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("No free TeamViz port found in range")


def start_dashboard() -> tuple[ThreadingHTTPServer, str]:
    port = choose_port(DEFAULT_PORT)
    server = ThreadingHTTPServer(("127.0.0.1", port), DashboardHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    STORE.set_server_url(url)
    write_active_runtime(url)
    sys.stderr.write(f"[teamviz] dashboard listening on {url}\n")
    return server, url


TOOLS = [
    {
        "name": "teamviz_prepare_room",
        "description": "Prepare or resume a standby TeamViz room for a workspace without creating a team yet.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "title": {"type": "string"},
                "project_dir": {"type": "string"},
                "workspace_note": {"type": "string"}
            },
            "required": ["session_id"]
        },
    },
    {
        "name": "teamviz_plan_team",
        "description": "Analyze a task summary and return a dynamic Codex team roster for team mode.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task_summary": {"type": "string"},
                "task_type": {"type": "string"},
                "include_custodian": {"type": "boolean"},
                "roles": {
                    "type": "array",
                    "items": {"type": "string"}
                }
            },
            "required": ["task_summary"]
        },
    },
    {
        "name": "teamviz_bootstrap_team",
        "description": "Create or update a TeamViz task room, synthesize a task-specific roster, reuse compatible agents, park obsolete ones, and create the tracked task.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "title": {"type": "string"},
                "project_dir": {"type": "string"},
                "task_summary": {"type": "string"},
                "task_type": {"type": "string"},
                "task_id": {"type": "string"},
                "include_custodian": {"type": "boolean"},
                "roles": {
                    "type": "array",
                    "items": {"type": "string"}
                }
            },
            "required": ["session_id", "task_summary"]
        },
    },
    {
        "name": "teamviz_start_session",
        "description": "Create or resume a TeamViz session and return the dashboard URL.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "title": {"type": "string"},
                "project_dir": {"type": "string"}
            },
            "required": ["session_id"]
        },
    },
    {
        "name": "teamviz_register_agent",
        "description": "Register an agent or role in a TeamViz session.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "agent_id": {"type": "string"},
                "display_name": {"type": "string"},
                "role": {"type": "string"},
                "status": {"type": "string"},
                "accent": {"type": "string"}
            },
            "required": ["session_id", "agent_id"]
        },
    },
    {
        "name": "teamviz_emit_event",
        "description": "Emit a structured collaboration event into the TeamViz timeline.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "event_type": {"type": "string"},
                "source": {"type": "string"},
                "target": {"type": "string"},
                "task_id": {"type": "string"},
                "text": {"type": "string"},
                "metadata": {"type": "object"}
            },
            "required": ["session_id", "event_type"]
        },
    },
    {
        "name": "teamviz_update_task",
        "description": "Create or update a tracked task in the TeamViz task board.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "task_id": {"type": "string"},
                "status": {"type": "string"},
                "owner": {"type": "string"},
                "summary": {"type": "string"}
            },
            "required": ["session_id", "task_id", "status"]
        },
    },
    {
        "name": "teamviz_get_dashboard_url",
        "description": "Return the current TeamViz localhost dashboard URL.",
        "inputSchema": {
            "type": "object",
            "properties": {}
        },
    },
    {
        "name": "teamviz_get_state",
        "description": "Return the current TeamViz state snapshot.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"}
            }
        },
    },
]


def tool_result(payload: Any) -> dict[str, Any]:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    return {
        "content": [
            {
                "type": "text",
                "text": text,
            }
        ],
        "structuredContent": payload,
    }


def handle_tool_call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    debug_log(f"tool_call name={name} args={json.dumps(arguments, ensure_ascii=False)}")
    if name == "teamviz_prepare_room":
        session = STORE.start_session(
            session_id=arguments["session_id"],
            title=arguments.get("title") or arguments["session_id"],
            project_dir=arguments.get("project_dir"),
        )
        note = arguments.get("workspace_note") or "Workspace prepared. Waiting for a concrete task before creating a team."
        session = STORE.set_room_state(
            session_id=session["session_id"],
            room_state="standby",
            workspace_note=note,
        )
        event = STORE.emit_event(
            session["session_id"],
            "room_prepared",
            "lead",
            None,
            None,
            note,
            {"room_state": "standby"},
        )
        snapshot = STORE.snapshot()["sessions"][session["session_id"]]
        return tool_result(
            {
                "session": snapshot,
                "event": event,
                "dashboard_url": STORE.server_url,
                "next_step": "When the user gives a concrete task, call teamviz_plan_team or teamviz_bootstrap_team.",
            }
        )
    if name == "teamviz_plan_team":
        plan = synthesize_team(
            task_summary=arguments["task_summary"],
            task_type=arguments.get("task_type"),
            include_custodian=bool(arguments.get("include_custodian")),
            roles=arguments.get("roles"),
        )
        return tool_result(plan)
    if name == "teamviz_bootstrap_team":
        plan = synthesize_team(
            task_summary=arguments["task_summary"],
            task_type=arguments.get("task_type"),
            include_custodian=bool(arguments.get("include_custodian")),
            roles=arguments.get("roles"),
        )
        session = STORE.start_session(
            session_id=arguments["session_id"],
            title=arguments.get("title") or arguments["session_id"],
            project_dir=arguments.get("project_dir"),
        )
        session = STORE.set_session_protocol(
            session_id=session["session_id"],
            task_type=plan["task_type"],
            task_size=plan["task_size"],
            roster_reason=plan["reason"],
            protocol=plan["operating_protocol"],
            workstreams=plan["workstreams"],
        )
        kickoff = STORE.emit_event(
            session["session_id"],
            "session_started",
            "team-lead",
            None,
            None,
            f"Session '{session['title']}' started",
            {"task_type": plan["task_type"]},
        )
        roster_delta = STORE.sync_team_roster(session["session_id"], plan["agents"])
        for agent in roster_delta["added"]:
            STORE.emit_event(
                session["session_id"],
                "agent_registered",
                agent["agent_id"],
                None,
                None,
                f"Registered agent '{agent['display_name']}'",
                {"role": agent["role"], "accent": agent["accent"]},
            )
        lead_agent = next((agent for agent in roster_delta["active"] if agent["role"] == "lead"), roster_delta["active"][0])
        reused_names = [agent["display_name"] for agent in roster_delta["reused"]]
        added_names = [agent["display_name"] for agent in roster_delta["added"]]
        parked_names = [agent["display_name"] for agent in roster_delta["parked"]]
        if reused_names or added_names or parked_names:
            summary_parts: list[str] = []
            if reused_names:
                summary_parts.append("reused " + ", ".join(reused_names))
            if added_names:
                summary_parts.append("added " + ", ".join(added_names))
            if parked_names:
                summary_parts.append("parked " + ", ".join(parked_names))
            STORE.emit_event(
                session["session_id"],
                "roster_updated",
                lead_agent["agent_id"],
                None,
                None,
                "Roster updated for the new task: " + "; ".join(summary_parts) + ".",
                {
                    "reused": reused_names,
                    "added": added_names,
                    "parked": parked_names,
                },
            )
        task_id = arguments.get("task_id") or f"{plan['task_type']}-primary"
        task = STORE.update_task(
            session_id=session["session_id"],
            task_id=task_id,
            status="doing",
            owner=lead_agent["agent_id"],
            summary=arguments["task_summary"],
        )
        for workstream in plan["workstreams"]:
            lane_task = STORE.update_task(
                session_id=session["session_id"],
                task_id=workstream["id"],
                status=workstream["initial_status"],
                owner=workstream["owner_role"],
                summary=workstream["summary"],
            )
            STORE.emit_event(
                session["session_id"],
                "task_assigned",
                lead_agent["agent_id"],
                workstream["owner_role"],
                lane_task["task_id"],
                f"Assigned {workstream['title']} to {workstream['owner_role']}.",
                {
                    "parallel_group": workstream["parallel_group"],
                    "depends_on": workstream["depends_on"],
                },
            )
            if workstream["initial_status"] == "doing":
                STORE.emit_event(
                    session["session_id"],
                    "status_update",
                    workstream["owner_role"],
                    None,
                    lane_task["task_id"],
                    f"Picked up {workstream['title']} and started work in this lane.",
                    {
                        "parallel_group": workstream["parallel_group"],
                        "depends_on": workstream["depends_on"],
                    },
                )
            else:
                STORE.emit_event(
                    session["session_id"],
                    "status_update",
                    workstream["owner_role"],
                    None,
                    lane_task["task_id"],
                    f"Lane is queued for dependencies before active work starts.",
                    {
                        "parallel_group": workstream["parallel_group"],
                        "depends_on": workstream["depends_on"],
                    },
                )
        for event in bootstrap_chat_script(plan, task_id):
            STORE.emit_event(
                session["session_id"],
                event["event_type"],
                event["source"],
                event.get("target"),
                event.get("task_id"),
                event["text"],
                event.get("metadata"),
            )
        STORE.emit_event(
            session["session_id"],
            "status_update",
            lead_agent["agent_id"],
            None,
            task_id,
            f"Dynamic team ready for a {plan['task_type']} task with {len(plan['agents'])} members across {len(plan['workstreams'])} workstreams.",
            {"reason": plan["reason"], "task_size": plan["task_size"]},
        )
        STORE.emit_event(
            session["session_id"],
            "status_update",
            lead_agent["agent_id"],
            None,
            task_id,
            "Lead control plane is active. Parallel lanes are allowed only where workstreams are independent, and every subagent action should surface in TeamViz under that agent's own name.",
            {
                "phase_order": plan["operating_protocol"]["phase_order"],
                "dispatch_packet": plan["operating_protocol"]["dispatch_packet"],
                "parallelism_rule": plan["operating_protocol"]["parallelism_rule"],
            },
        )
        snapshot = STORE.snapshot()["sessions"][session["session_id"]]
        return tool_result(
            {
                "session": snapshot,
                "kickoff": kickoff,
                "task": task,
                "team_plan": plan,
                "roster_delta": roster_delta,
                "dashboard_url": STORE.server_url,
            }
        )
    if name == "teamviz_start_session":
        session = STORE.start_session(
            session_id=arguments["session_id"],
            title=arguments.get("title") or arguments["session_id"],
            project_dir=arguments.get("project_dir"),
        )
        event = STORE.emit_event(session["session_id"], "session_started", "team-lead", None, None, f"Session '{session['title']}' started", {})
        return tool_result({"session": session, "event": event, "dashboard_url": STORE.server_url})
    if name == "teamviz_register_agent":
        agent = STORE.upsert_agent(
            session_id=arguments["session_id"],
            agent_id=arguments["agent_id"],
            display_name=arguments.get("display_name"),
            role=arguments.get("role"),
            status=arguments.get("status"),
            accent=arguments.get("accent"),
        )
        event = STORE.emit_event(
            arguments["session_id"],
            "agent_registered",
            arguments["agent_id"],
            None,
            None,
            f"Registered agent '{agent.get('display_name') or arguments['agent_id']}'",
            {"role": arguments.get("role"), "accent": arguments.get("accent")},
        )
        return tool_result({"agent": agent, "event": event, "dashboard_url": STORE.server_url})
    if name == "teamviz_emit_event":
        event = STORE.emit_event(
            session_id=arguments["session_id"],
            event_type=arguments["event_type"],
            source=arguments.get("source"),
            target=arguments.get("target"),
            task_id=arguments.get("task_id"),
            text=arguments.get("text"),
            metadata=arguments.get("metadata"),
        )
        return tool_result({"event": event, "dashboard_url": STORE.server_url})
    if name == "teamviz_update_task":
        task = STORE.update_task(
            session_id=arguments["session_id"],
            task_id=arguments["task_id"],
            status=arguments["status"],
            owner=arguments.get("owner"),
            summary=arguments.get("summary"),
        )
        return tool_result({"task": task, "dashboard_url": STORE.server_url})
    if name == "teamviz_get_dashboard_url":
        return tool_result({"dashboard_url": STORE.server_url})
    if name == "teamviz_get_state":
        snapshot = STORE.snapshot()
        session_id = arguments.get("session_id")
        if session_id:
            snapshot["sessions"] = {session_id: snapshot["sessions"].get(session_id)} if session_id in snapshot["sessions"] else {}
        return tool_result(snapshot)
    return {
        "isError": True,
        "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
    }


def read_message() -> dict[str, Any] | None:
    global TRANSPORT_MODE
    headers: dict[str, str] = {}
    first_line: bytes | None = None
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return None
        stripped = line.strip()
        if not stripped:
            if first_line is None:
                continue
            break
        if first_line is None:
            first_line = line
            if stripped.startswith(b"{"):
                TRANSPORT_MODE = "ndjson"
                message = json.loads(stripped.decode("utf-8"))
                debug_log(f"request method={message.get('method')} id={message.get('id')} framing=ndjson")
                return message
        if b":" not in line:
            TRANSPORT_MODE = "ndjson"
            message = json.loads(stripped.decode("utf-8"))
            debug_log(f"request method={message.get('method')} id={message.get('id')} framing=ndjson-fallback")
            return message
        key, value = line.decode("utf-8").split(":", 1)
        headers[key.strip().lower()] = value.strip()
    length = int(headers.get("content-length", "0"))
    if length <= 0:
        return None
    body = sys.stdin.buffer.read(length)
    message = json.loads(body)
    debug_log(f"request method={message.get('method')} id={message.get('id')} framing=content-length")
    return message


def write_message(message: dict[str, Any]) -> None:
    debug_log(f"response id={message.get('id')} keys={','.join(sorted(message.keys()))} framing={TRANSPORT_MODE}")
    body = json.dumps(message, ensure_ascii=False).encode("utf-8")
    if TRANSPORT_MODE == "ndjson":
        sys.stdout.buffer.write(body + b"\n")
    else:
        sys.stdout.buffer.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii"))
        sys.stdout.buffer.write(body)
    sys.stdout.buffer.flush()


def handle_request(message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    msg_id = message.get("id")

    if method == "notifications/initialized":
        return None
    if method == "initialize":
        client_protocol = message.get("params", {}).get("protocolVersion") or PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": client_protocol,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "teamviz", "version": SERVER_VERSION},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = message.get("params", {})
        result = handle_tool_call(params.get("name", ""), params.get("arguments", {}) or {})
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-only", action="store_true")
    args = parser.parse_args()

    dashboard, url = start_dashboard()
    debug_log(f"startup dashboard={url}")
    sys.stderr.write(f"[teamviz] MCP server ready, dashboard {url}\n")
    try:
        if args.http_only:
            while True:
                time.sleep(3600)
        while True:
            message = read_message()
            if message is None:
                break
            response = handle_request(message)
            if response is not None:
                write_message(response)
    finally:
        dashboard.shutdown()
        dashboard.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
