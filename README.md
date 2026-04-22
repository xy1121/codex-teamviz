# Codex TeamViz

Codex TeamViz is an installable Codex plugin that adds two product behaviors to Codex CLI:

1. Claude-style dynamic `team mode` for complex tasks
2. a localhost dashboard that visualizes the team as a workgroup chat

The plugin is intentionally narrow. It does not try to be a full planning framework or a generic orchestration platform. Its job is to:

1. decide whether the user is only setting up TeamViz or has given a concrete task
2. synthesize the smallest useful team for that task
3. mirror the team into a visible chat-style dashboard with task lanes, handoffs, review, and validation

## Core Capabilities

- dynamic roster synthesis inspired by CC-team
- control-plane lead role instead of flat multi-agent chaos
- separation of creation, review, and validation
- room reuse across multiple tasks
- role parking instead of wiping the whole room between tasks
- localhost dashboard that shows named teammates, direct messages, task lanes, and status flow

## Repository Layout

```text
teamviz/
├── .codex-plugin/
│   └── plugin.json             Plugin manifest
├── assets/
│   ├── teamviz-icon.svg        Composer icon
│   └── teamviz-logo.svg        Plugin logo
├── scripts/
│   ├── install_teamviz.py      Installer for another Codex home
│   ├── package_teamviz.py      Release zip packager
│   ├── teamviz_client.py       Local helper client
│   └── teamviz_server.py       MCP server + localhost dashboard
├── skills/
│   └── codex-teamviz/
│       └── SKILL.md            Team-mode behavior and decision rules
├── web/
│   ├── app.js                  Dashboard client logic
│   ├── index.html              Dashboard shell
│   └── styles.css              Dashboard styling
├── .gitignore
├── .mcp.json                   Plugin-local MCP wiring
├── LICENSE
└── README.md
```

## How It Works

### Setup-only flow

If the user only says things like:

- "enable TeamViz"
- "start team mode"
- "open the dashboard"
- "get ready for my next task"

then TeamViz prepares a room and returns the dashboard URL, but does not create a team yet.

### Concrete-task flow

If the user gives an actual task target such as:

- bugfix
- feature
- redesign
- review target
- docs deliverable
- migration
- architecture analysis

then TeamViz:

1. prepares or reuses the room
2. classifies the task shape
3. bootstraps the smallest useful team
4. creates workstreams
5. mirrors work as a room chat

### Follow-up tasks in the same room

When a new task arrives:

- compatible roles are reused
- new roles are added only if needed
- old roles are parked instead of deleted

This keeps room continuity while still letting the roster adapt to the current task.

## Included MCP Tools

- `teamviz_prepare_room`
- `teamviz_plan_team`
- `teamviz_bootstrap_team`
- `teamviz_start_session`
- `teamviz_register_agent`
- `teamviz_emit_event`
- `teamviz_update_task`
- `teamviz_get_dashboard_url`
- `teamviz_get_state`

## Installation

### Recommended install

Install from the plugin source root:

```powershell
cd <plugin-source-root>
python .\scripts\install_teamviz.py
```

By default the installer will:

- copy the plugin into `%USERPROFILE%\.codex\plugins\teamviz`
- copy the `codex-teamviz` skill into `%USERPROFILE%\.codex\skills\codex-teamviz`
- remove the legacy `teamviz-observer` skill if present
- ensure `%USERPROFILE%\.codex\config.toml` has an MCP entry for `teamviz`
- pin the exact Python runtime that performed the install, which is important on Windows

### Verify install

Open a new terminal and run:

```powershell
codex mcp list
codex --version
```

If this is a new machine, sign in to Codex CLI first:

```powershell
codex
```

## Manual Configuration

If you do not want to run the installer, you can add the MCP server manually to `%USERPROFILE%\.codex\config.toml`.

Example:

```toml
[mcp_servers.teamviz]
command = "D:/py/python.exe"
args = [ "C:/Users/your-user/.codex/plugins/teamviz/scripts/teamviz_server.py" ]
```

Then copy:

- the plugin directory into `%USERPROFILE%\.codex\plugins\teamviz`
- the skill directory into `%USERPROFILE%\.codex\skills\codex-teamviz`

## Running the Product

In your project:

```powershell
cd <your-project>
codex
```

Recommended first prompt:

```text
Use the codex-teamviz skill. Enable TeamViz for this workspace and show me the dashboard URL. Do not create a team yet.
```

Then give a real task:

```text
Use the codex-teamviz skill. Reuse the current TeamViz session. Bootstrap the right team for this concrete task and show me the TeamViz dashboard URL.
```

## Manual Test Prompts

### Docs task

```text
Use the codex-teamviz skill. Start team mode for writing migration docs for this plugin. Choose the team dynamically, keep review separate from drafting, and show the TeamViz dashboard URL.
```

Expected shape:

- `lead`
- `researcher`
- `doc-writer`
- `reviewer`

### Frontend task

```text
Use the codex-teamviz skill. Start team mode for redesigning the dashboard into a real workgroup chat. Keep review and validation separate, and show the TeamViz dashboard URL.
```

Expected shape:

- `lead`
- `researcher`
- `frontend-dev`
- `reviewer`
- `validator`

### Focused bugfix

```text
Use the codex-teamviz skill. Start team mode for a focused Windows runtime sync bugfix. Keep the team minimal, keep review if risk justifies it, and show the TeamViz dashboard URL.
```

Expected shape:

- `lead`
- `implementer-bugfix`
- `reviewer`

## Local Dashboard

You can run the dashboard without Codex for local inspection:

```powershell
cd <plugin-root>
python .\scripts\teamviz_server.py --http-only
```

Default URL:

- `http://127.0.0.1:4317`

Do not hardcode the port in user-facing logic. TeamViz should always return the exact active localhost URL.

## Packaging a Release

Create a clean distributable zip:

```powershell
cd <plugin-root>
python .\scripts\package_teamviz.py
```

This creates:

- `dist/codex-teamviz-v<version>.zip`

The release package excludes runtime-only files such as:

- `__pycache__`
- `.git`
- `dist`
- runtime logs and state artifacts

## Runtime Data

Runtime state is not stored in the source repository. By default it lives under:

- `%USERPROFILE%\.codex\teamviz\data\state.json`
- `%USERPROFILE%\.codex\teamviz\data\events.jsonl`
- `%USERPROFILE%\.codex\teamviz\data\mcp-debug.log`

These files are disposable runtime artifacts.

## Publishing Notes

This repository is intended to be publishable as a standalone GitHub repository for other developers to test locally.

Recommended release flow:

1. package with `python .\scripts\package_teamviz.py`
2. push the repository
3. attach the generated zip to a GitHub release if desired

## License

MIT
