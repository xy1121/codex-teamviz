---
name: codex-teamviz
description: Run Codex CLI in a Claude-style team mode with dynamic team synthesis and a localhost workgroup dashboard. Use when the user asks for team mode, swarm mode, multi-agent coordination, or visible agent chat in Codex CLI.
---

# Codex TeamViz

This skill exists for one product behavior:

1. prepare a TeamViz room for the current workspace
2. only after a concrete task exists, choose the right Codex team for that task
3. mirror that team's work into TeamViz so the user can watch it like a workgroup chat

## First-Screen Decision Template

Before doing anything else, classify the request into exactly one mode:

- `setup_only`
- `concrete_task`

Use this fast decision rule:

- choose `setup_only` only when the user is merely enabling TeamViz, checking install state, opening the dashboard, presetting the workspace, or saying "get ready" without naming actual work
- choose `concrete_task` as soon as the prompt includes a real task target such as a bug, feature, redesign, review target, implementation target, migration, docs deliverable, analysis target, or workflow improvement

Hard override:

- words like "prepare", "reuse", "start team mode", "enable the plugin", or "get the room ready" do not make the request `setup_only` if the same prompt also contains actual work to perform
- if the prompt contains both setup language and a task target, the correct mode is `concrete_task`
- in `concrete_task` mode, you may prepare or reuse the room first, but you must continue into `teamviz_bootstrap_team` in the same turn

Quick examples:

- "Enable TeamViz and wait for my next task" -> `setup_only`
- "Prepare or reuse the room, then redesign the TeamViz dashboard so child-agent messages are visible" -> `concrete_task`
- "Start team mode for a Windows runtime sync bugfix" -> `concrete_task`
- "Get the dashboard ready for writing migration docs" -> `concrete_task`
- "Open TeamViz so I can test later" -> `setup_only`

Failure condition:

- if the prompt already includes a concrete deliverable and you still stop after `teamviz_prepare_room`, that is the wrong behavior

## Main Rule

Do not create a fixed team by default.

First determine whether the user is only enabling the plugin or has given a concrete task.

- if the user is only enabling TeamViz, preparing the workspace, or asking for the dashboard to be ready, call `teamviz_prepare_room`
- if the user has given a concrete task with actual work to do, then use `teamviz_plan_team` or `teamviz_bootstrap_team` to create the smallest useful roster

Concrete-task override:

- if the prompt contains a real deliverable, bug, feature, redesign, review target, implementation target, or research objective, treat it as a concrete task even if the prompt also says "prepare", "reuse", "start team mode", or "get the room ready"
- in that case, do not stop at `teamviz_prepare_room`; go on to `teamviz_bootstrap_team` in the same turn
- only leave the room in standby when no actual work target has been provided yet

Do not treat team mode as "many agents at once" only. The main conversation is the control plane:

- the main conversation is `lead`, not a spawned teammate
- `lead` owns user alignment, scope control, phase transitions, and final decisions
- specialists execute scoped work
- creation, review, and validation should stay separated whenever the task justifies it

## Task Shapes

- `analysis` / `research`: lead + researcher + optional reviewer
- `backend`: lead + researcher + backend-dev + reviewer + validator
- `frontend`: lead + researcher + frontend-dev + reviewer + validator
- `fullstack`: lead + researcher + backend-dev + frontend-dev + reviewer + validator
- `bugfix`: lead + one implementer + optional reviewer
- `docs`: lead + researcher + doc-writer + reviewer
- `e2e`: lead + researcher + e2e-tester + reviewer
- long-running / compliance-heavy: add custodian

## Core Logic From CC-Team

Keep these operating rules even though this plugin is lighter than the original CC-team file framework.

### 1. Control Plane, Not Just Delegation

- `lead` is responsible for decomposition, sequencing, and deciding when work changes phase
- do not let specialists self-expand scope without a lead decision
- use the dashboard as a room-level execution view, not as the source of truth for product decisions

### 2. Smallest Useful Team

- do not overstaff simple work
- separate independent workstreams only when they can move in parallel
- for research, split by independent direction or by volume, never by sequential dependency
- small bugfixes may only need `lead` + one implementer
- larger backend/frontend/fullstack work should open parallel lanes only when those lanes are genuinely independent
- for large research-heavy tasks, multiple `researcher-*` roles are valid and preferred

### 3. Creation, Review, Validation Are Different

- implementers build
- reviewer critiques quality, risk, and regressions
- validator or e2e roles verify the outcome works in runtime terms
- do not collapse review into implementation on complex tasks unless the task is intentionally tiny

### 4. Dispatch Packet Discipline

When `lead` assigns work, the packet should contain:

1. scope
2. inputs and dependencies
3. acceptance criteria
4. expected evidence on completion

Do not hand off vague tasks like "go work on auth" or "check the docs".

### 5. Phase Gates

Default flow:

- research or orientation
- implementation or drafting
- review
- validation when applicable
- closeout

Not every task needs every phase, but large tasks should not skip directly from implementation to done.

### 6. Escalation Rule

- after 3 failed attempts, repeated blockers, or an irreversible decision, escalate back to `lead`
- do not silently keep retrying a broken path

### 7. Vertical Slices Over Layer Slices

For build tasks, prefer complete narrow slices over fragmented layer-only ownership.

Good:
- one small end-to-end feature path

Bad:
- one agent only changes schemas, another only changes endpoints, another only changes UI, with no complete slice

### 8. User Taste Is Part of the System

- when the user shows a stable preference about naming, style, strictness, or workflow, `lead` should treat that as operating guidance for the team
- keep future delegation aligned with that preference

## Preferred Flow

1. If the user is only setting up the workspace, call `teamviz_prepare_room` with the session title and project dir. Do not create a team yet.
2. Once the user gives a concrete task, call `teamviz_bootstrap_team` with the task summary and project dir.
3. If the user asks to "prepare or reuse a room" and also gives a real task, you may prepare/reuse first, but you must still bootstrap the team in that same turn.
4. Read the returned roster, operating protocol, and dashboard URL.
5. If the user explicitly wants real parallel Codex work, map each returned role to a Codex agent:
   - `researcher` -> `explorer` or `default`
   - `researcher-*` -> separate `explorer` or `default` agents when the research lanes are independent
   - `backend-dev`, `frontend-dev`, `implementer-*` -> `worker`
   - `reviewer`, `validator`, `e2e-tester`, `doc-writer`, `custodian` -> `default`
6. Keep the team under explicit phase control. Example:
   - assign research first
   - then build or draft
   - then request review
   - then run validation if needed
7. As work moves, emit `task_assigned`, `status_update`, `review_requested`, `review_comment`, `blocked`, and `task_completed`.
8. Keep `teamviz_update_task` in sync with the actual work state.
9. Mirror every meaningful subagent action into TeamViz under that subagent's own role or name. Do not collapse child-agent work into a single lead summary.

## Visualization Discipline

Once a concrete team task has started, the room should not remain lead-only.

Minimum visible cadence for each active lane:

1. lead assigns or opens the lane
2. the lane owner acknowledges the work
3. the lane owner posts at least one progress update or finding
4. if work crosses roles, emit a direct teammate message, handoff, or review request between those roles
5. the lane ends in blocked, review, validation, or done

If a role is active in the roster but never speaks in the event stream during the tested flow, that is a bad TeamViz run.

Examples:
- `backend-dev` reports build progress as `backend-dev`, not `lead`
- `frontend-dev` requests review directly from `reviewer`
- `reviewer` posts review findings under `reviewer`
- `researcher-1` and `researcher-2` should appear as separate participants when they are running in parallel

## Runtime Mirroring Loop

Do not batch child-agent visibility into one final lead summary.

When you actually run the task, mirror the room in this cadence:

1. `lead` opens the task and assigns the lane
2. the assigned child agent posts its own acknowledgement under its own role
3. if the child agent spawns or finishes a meaningful substep, emit a child-originated `status_update`, `finding`, or `blocked`
4. if one role is waiting on another, emit a direct teammate event such as `peer_message`, `handoff`, or `review_requested`
5. `reviewer` and `validator` must speak under their own names when those phases exist
6. each active child lane should normally appear at least twice in the room:
   - once when it starts
   - once when it hands off, reports a result, or gets blocked

Practical rule:

- after every meaningful `spawn_agent`, `send_input`, `wait_agent`, review pass, or validation step, ask whether TeamViz needs a child-originated event now
- if the answer is yes, emit it immediately instead of waiting until the end

Bad:

- `lead` summarizes all child work at the end
- child roles are active in the roster but silent in the room

Good:

- `researcher-1` posts findings
- `frontend-dev-2` asks `reviewer` for a pass
- `reviewer` sends feedback to the relevant builder
- `validator` confirms runtime behavior after review clears

## Roster Transition Rule

- when a new task arrives in an existing room, do not wipe the room by default
- synthesize the new smallest useful roster for the new task
- reuse compatible roles that are still needed
- add missing roles only when the new task needs them
- park roles that are not needed for the current task instead of deleting them, so the room keeps continuity and history

## What To Show In The Room

The room should read like a real work chat, not raw logs.

Prefer short natural messages such as:

- kickoff by `lead`
- assignment to one specialist
- concise progress update
- direct teammate message when one specialist hands work to another
- review request
- review feedback
- validation outcome
- closeout by `lead`

Avoid giant dump messages unless the user explicitly wants transcript-level detail.

## Startup Discipline

- do not create a team just because the plugin or skill is active
- a prepared room may exist with no agents beyond `lead` and no task board activity yet
- treat "enable team mode", "preset workspace", "start the dashboard", and "get ready" as setup-only requests
- only synthesize a roster after the user has provided concrete work

## Output

Always tell the user the exact localhost dashboard URL returned by the tool when the session is active.
Do not assume the dashboard is always on port `4317`.
