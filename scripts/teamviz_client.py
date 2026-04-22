#!/usr/bin/env python3
"""Local helper for TeamViz state updates.

Useful as a fallback when MCP tool approval flow is unavailable.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import teamviz_server  # noqa: E402


def emit(payload: object) -> int:
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    start = sub.add_parser("start-session")
    start.add_argument("--session-id", required=True)
    start.add_argument("--title", required=True)
    start.add_argument("--project-dir")

    plan = sub.add_parser("plan-team")
    plan.add_argument("--task-summary", required=True)
    plan.add_argument("--task-type")
    plan.add_argument("--include-custodian", action="store_true")
    plan.add_argument("--roles")

    bootstrap = sub.add_parser("bootstrap-team")
    bootstrap.add_argument("--session-id", required=True)
    bootstrap.add_argument("--task-summary", required=True)
    bootstrap.add_argument("--title")
    bootstrap.add_argument("--project-dir")
    bootstrap.add_argument("--task-type")
    bootstrap.add_argument("--task-id")
    bootstrap.add_argument("--include-custodian", action="store_true")
    bootstrap.add_argument("--roles")

    reg = sub.add_parser("register-agent")
    reg.add_argument("--session-id", required=True)
    reg.add_argument("--agent-id", required=True)
    reg.add_argument("--display-name")
    reg.add_argument("--role")
    reg.add_argument("--status")
    reg.add_argument("--accent")

    task = sub.add_parser("update-task")
    task.add_argument("--session-id", required=True)
    task.add_argument("--task-id", required=True)
    task.add_argument("--status", required=True)
    task.add_argument("--owner")
    task.add_argument("--summary")

    evt = sub.add_parser("emit-event")
    evt.add_argument("--session-id", required=True)
    evt.add_argument("--event-type", required=True)
    evt.add_argument("--source")
    evt.add_argument("--target")
    evt.add_argument("--task-id")
    evt.add_argument("--text")
    evt.add_argument("--metadata-json")

    sub.add_parser("get-state")
    sub.add_parser("get-dashboard-url")

    args = parser.parse_args()

    if args.command == "start-session":
        session = teamviz_server.STORE.start_session(args.session_id, args.title, args.project_dir)
        return emit({"session": session, "dashboard_url": teamviz_server.STORE.server_url})
    if args.command == "plan-team":
        roles = [part.strip() for part in args.roles.split(",") if part.strip()] if args.roles else None
        return emit(
            teamviz_server.synthesize_team(
                task_summary=args.task_summary,
                task_type=args.task_type,
                include_custodian=args.include_custodian,
                roles=roles,
            )
        )
    if args.command == "bootstrap-team":
        roles = [part.strip() for part in args.roles.split(",") if part.strip()] if args.roles else None
        payload = teamviz_server.handle_tool_call(
            "teamviz_bootstrap_team",
            {
                "session_id": args.session_id,
                "title": args.title or args.session_id,
                "project_dir": args.project_dir,
                "task_summary": args.task_summary,
                "task_type": args.task_type,
                "task_id": args.task_id,
                "include_custodian": args.include_custodian,
                "roles": roles,
            },
        )
        return emit(payload.get("structuredContent") or payload)
    if args.command == "register-agent":
        agent = teamviz_server.STORE.upsert_agent(
            args.session_id,
            args.agent_id,
            args.role,
            args.status,
            args.display_name,
            args.accent,
        )
        return emit({"agent": agent, "dashboard_url": teamviz_server.STORE.server_url})
    if args.command == "update-task":
        current = teamviz_server.STORE.update_task(args.session_id, args.task_id, args.status, args.owner, args.summary)
        return emit({"task": current, "dashboard_url": teamviz_server.STORE.server_url})
    if args.command == "emit-event":
        metadata = json.loads(args.metadata_json) if args.metadata_json else None
        event = teamviz_server.STORE.emit_event(
            args.session_id,
            args.event_type,
            args.source,
            args.target,
            args.task_id,
            args.text,
            metadata,
        )
        return emit({"event": event, "dashboard_url": teamviz_server.STORE.server_url})
    if args.command == "get-state":
        return emit(teamviz_server.STORE.snapshot())
    if args.command == "get-dashboard-url":
        return emit({"dashboard_url": teamviz_server.STORE.server_url})

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
