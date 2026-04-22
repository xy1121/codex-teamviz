# Codex TeamViz

中文说明在前，English version follows below.

Codex TeamViz 是一个可安装的 Codex 插件，为 Codex CLI 增加两种核心能力：

1. 面向复杂任务的动态 `team mode`
2. 一个将团队协作可视化为“工作群聊天”的 localhost 面板

它不是一个通用的项目管理框架，也不是一个泛化的多智能体平台。这个插件只专注做好三件事：

1. 判断当前请求是“仅启动 TeamViz”还是“已经给出具体任务”
2. 基于任务类型生成最小且合适的团队
3. 将团队行为映射到一个可观察的群聊式仪表板中

## 中文

### 核心能力

- 参考 CC-team 核心逻辑的动态组队
- `lead` 作为控制平面，而不是简单分发器
- 明确区分创建、review、validation
- 同一个房间内支持多任务切换
- 新任务到来时复用可用角色、停放无关角色
- 通过 localhost 页面展示具名成员、任务 lane、交接、review 和 validation

### 仓库结构

```text
teamviz/
├── .codex-plugin/
│   └── plugin.json             插件清单
├── assets/
│   ├── teamviz-icon.svg        插件图标
│   └── teamviz-logo.svg        插件 Logo
├── scripts/
│   ├── install_teamviz.py      安装脚本
│   ├── package_teamviz.py      打包发布 zip
│   ├── teamviz_client.py       本地辅助客户端
│   └── teamviz_server.py       MCP 服务 + 本地仪表板
├── skills/
│   └── codex-teamviz/
│       └── SKILL.md            Team 模式行为规则
├── web/
│   ├── app.js                  仪表板前端逻辑
│   ├── index.html              仪表板页面
│   └── styles.css              仪表板样式
├── .gitignore
├── .mcp.json                   插件内 MCP 配置
├── LICENSE
└── README.md
```

### 工作方式

#### 1. 仅启动模式

如果用户只是在说：

- 启用 TeamViz
- 启动 team mode
- 打开 dashboard
- 先准备好，等我下一个任务

那么 TeamViz 会：

1. 创建或复用 room
2. 返回 dashboard URL
3. 不创建 team

#### 2. 具体任务模式

如果用户已经给出具体任务，例如：

- bugfix
- feature
- redesign
- review 目标
- 文档交付
- migration
- 架构分析

那么 TeamViz 会：

1. 创建或复用 room
2. 分类任务类型
3. 生成最小且合适的 team
4. 创建 workstreams
5. 以“工作群聊天”的方式展示团队行为

#### 3. 同房间多任务切换

当同一个 room 收到新任务时：

- 继续需要的角色会复用
- 新任务需要的新角色会补充
- 当前任务不需要的角色会被 parked，而不是删除

这样既保留上下文连续性，也能让 roster 随任务变化。

### MCP 工具

- `teamviz_prepare_room`
- `teamviz_plan_team`
- `teamviz_bootstrap_team`
- `teamviz_start_session`
- `teamviz_register_agent`
- `teamviz_emit_event`
- `teamviz_update_task`
- `teamviz_get_dashboard_url`
- `teamviz_get_state`

### 安装方法

推荐在插件源码根目录执行：

```powershell
cd <plugin-source-root>
python .\scripts\install_teamviz.py
```

安装脚本默认会：

- 将插件复制到 `%USERPROFILE%\.codex\plugins\teamviz`
- 将 skill 复制到 `%USERPROFILE%\.codex\skills\codex-teamviz`
- 删除旧的 `teamviz-observer` skill
- 自动写入 `%USERPROFILE%\.codex\config.toml` 中的 `teamviz` MCP 配置
- 在 Windows 上锁定安装时所使用的 Python 解释器路径，避免运行时漂移

### 安装后验证

打开一个新终端：

```powershell
codex mcp list
codex --version
```

如果是新机器，先登录 Codex CLI：

```powershell
codex
```

### 手动配置

如果你不想跑安装脚本，也可以手动配置 `%USERPROFILE%\.codex\config.toml`：

```toml
[mcp_servers.teamviz]
command = "D:/py/python.exe"
args = [ "C:/Users/your-user/.codex/plugins/teamviz/scripts/teamviz_server.py" ]
```

然后手动复制：

- 插件目录到 `%USERPROFILE%\.codex\plugins\teamviz`
- skill 目录到 `%USERPROFILE%\.codex\skills\codex-teamviz`

### 在 Codex CLI 中使用

进入你的项目目录：

```powershell
cd <your-project>
codex
```

建议第一句先这样说：

```text
Use the codex-teamviz skill. Enable TeamViz for this workspace and show me the dashboard URL. Do not create a team yet.
```

然后再给具体任务：

```text
Use the codex-teamviz skill. Reuse the current TeamViz session. Bootstrap the right team for this concrete task and show me the TeamViz dashboard URL.
```

### 测试提示词

#### 文档任务

```text
Use the codex-teamviz skill. Start team mode for writing migration docs for this plugin. Choose the team dynamically, keep review separate from drafting, and show me the TeamViz dashboard URL.
```

预期 team：

- `lead`
- `researcher`
- `doc-writer`
- `reviewer`

#### 前端任务

```text
Use the codex-teamviz skill. Start team mode for redesigning the dashboard into a real workgroup chat. Keep review and validation separate, and show the TeamViz dashboard URL.
```

预期 team：

- `lead`
- `researcher`
- `frontend-dev`
- `reviewer`
- `validator`

#### 聚焦 bugfix

```text
Use the codex-teamviz skill. Start team mode for a focused Windows runtime sync bugfix. Keep the team minimal, keep review if risk justifies it, and show the TeamViz dashboard URL.
```

预期 team：

- `lead`
- `implementer-bugfix`
- `reviewer`

### 本地面板

你也可以不通过 Codex，直接启动本地服务查看面板：

```powershell
cd <plugin-root>
python .\scripts\teamviz_server.py --http-only
```

默认地址：

- `http://127.0.0.1:4317`

但用户侧逻辑不要写死端口，应该始终读取 TeamViz 当前实际返回的 URL。

### 打包发布

生成干净的发布 zip：

```powershell
cd <plugin-root>
python .\scripts\package_teamviz.py
```

会输出：

- `dist/codex-teamviz-v<version>.zip`

打包时会排除：

- `__pycache__`
- `.git`
- `dist`
- 运行时日志和状态文件

### 运行时数据

运行时数据默认位于：

- `%USERPROFILE%\.codex\teamviz\data\state.json`
- `%USERPROFILE%\.codex\teamviz\data\events.jsonl`
- `%USERPROFILE%\.codex\teamviz\data\mcp-debug.log`

这些都是运行时产物，不属于源码仓库。

### 发布建议

推荐发布流程：

1. 运行 `python .\scripts\package_teamviz.py`
2. 推送仓库
3. 如有需要，将 zip 上传到 GitHub Release

### License

MIT

---

## English

### Core Capabilities

- dynamic team synthesis inspired by CC-team
- a `lead` role that acts as the control plane instead of a flat dispatcher
- explicit separation between creation, review, and validation
- room reuse across multiple tasks
- role parking instead of deleting unused members between tasks
- a localhost dashboard that shows named teammates, task lanes, handoffs, review, and validation

### Repository Layout

```text
teamviz/
├── .codex-plugin/
│   └── plugin.json             Plugin manifest
├── assets/
│   ├── teamviz-icon.svg        Plugin icon
│   └── teamviz-logo.svg        Plugin logo
├── scripts/
│   ├── install_teamviz.py      Installer
│   ├── package_teamviz.py      Release zip packager
│   ├── teamviz_client.py       Local helper client
│   └── teamviz_server.py       MCP server + localhost dashboard
├── skills/
│   └── codex-teamviz/
│       └── SKILL.md            Team-mode behavior rules
├── web/
│   ├── app.js                  Dashboard client logic
│   ├── index.html              Dashboard shell
│   └── styles.css              Dashboard styling
├── .gitignore
├── .mcp.json                   Plugin-local MCP wiring
├── LICENSE
└── README.md
```

### How It Works

#### 1. Setup-only mode

If the user is only saying things like:

- enable TeamViz
- start team mode
- open the dashboard
- get ready for my next task

then TeamViz will:

1. create or reuse a room
2. return the dashboard URL
3. not create a team yet

#### 2. Concrete-task mode

If the user has already provided a real task such as:

- a bugfix
- a feature
- a redesign
- a review target
- a docs deliverable
- a migration
- an architecture analysis

then TeamViz will:

1. create or reuse a room
2. classify the task shape
3. synthesize the smallest useful team
4. create workstreams
5. mirror the team as a workgroup-style chat

#### 3. Multi-task room reuse

When a new task arrives in the same room:

- compatible roles are reused
- missing roles are added
- no-longer-needed roles are parked instead of deleted

This preserves room continuity while still adapting the roster to the current task.

### MCP Tools

- `teamviz_prepare_room`
- `teamviz_plan_team`
- `teamviz_bootstrap_team`
- `teamviz_start_session`
- `teamviz_register_agent`
- `teamviz_emit_event`
- `teamviz_update_task`
- `teamviz_get_dashboard_url`
- `teamviz_get_state`

### Installation

From the plugin source root:

```powershell
cd <plugin-source-root>
python .\scripts\install_teamviz.py
```

By default the installer will:

- copy the plugin into `%USERPROFILE%\.codex\plugins\teamviz`
- copy the skill into `%USERPROFILE%\.codex\skills\codex-teamviz`
- remove the legacy `teamviz-observer` skill
- ensure `%USERPROFILE%\.codex\config.toml` contains the `teamviz` MCP entry
- pin the exact Python runtime used at install time, which is important on Windows

### Verify the Install

Open a new terminal:

```powershell
codex mcp list
codex --version
```

If this is a new machine, sign in to Codex CLI first:

```powershell
codex
```

### Manual Configuration

If you do not want to use the installer, you can add the MCP server manually to `%USERPROFILE%\.codex\config.toml`:

```toml
[mcp_servers.teamviz]
command = "D:/py/python.exe"
args = [ "C:/Users/your-user/.codex/plugins/teamviz/scripts/teamviz_server.py" ]
```

Then copy:

- the plugin directory into `%USERPROFILE%\.codex\plugins\teamviz`
- the skill directory into `%USERPROFILE%\.codex\skills\codex-teamviz`

### Running in Codex CLI

Enter your project directory:

```powershell
cd <your-project>
codex
```

Recommended first prompt:

```text
Use the codex-teamviz skill. Enable TeamViz for this workspace and show me the dashboard URL. Do not create a team yet.
```

Then provide a real task:

```text
Use the codex-teamviz skill. Reuse the current TeamViz session. Bootstrap the right team for this concrete task and show me the TeamViz dashboard URL.
```

### Test Prompts

#### Docs task

```text
Use the codex-teamviz skill. Start team mode for writing migration docs for this plugin. Choose the team dynamically, keep review separate from drafting, and show me the TeamViz dashboard URL.
```

Expected team:

- `lead`
- `researcher`
- `doc-writer`
- `reviewer`

#### Frontend task

```text
Use the codex-teamviz skill. Start team mode for redesigning the dashboard into a real workgroup chat. Keep review and validation separate, and show the TeamViz dashboard URL.
```

Expected team:

- `lead`
- `researcher`
- `frontend-dev`
- `reviewer`
- `validator`

#### Focused bugfix

```text
Use the codex-teamviz skill. Start team mode for a focused Windows runtime sync bugfix. Keep the team minimal, keep review if risk justifies it, and show the TeamViz dashboard URL.
```

Expected team:

- `lead`
- `implementer-bugfix`
- `reviewer`

### Local Dashboard

You can also run the dashboard without Codex:

```powershell
cd <plugin-root>
python .\scripts\teamviz_server.py --http-only
```

Default URL:

- `http://127.0.0.1:4317`

Do not hardcode the port in user-facing flows. Always use the exact URL returned by TeamViz.

### Packaging a Release

Create a clean distributable zip:

```powershell
cd <plugin-root>
python .\scripts\package_teamviz.py
```

This produces:

- `dist/codex-teamviz-v<version>.zip`

The packager excludes:

- `__pycache__`
- `.git`
- `dist`
- runtime logs and state artifacts

### Runtime Data

Runtime data normally lives under:

- `%USERPROFILE%\.codex\teamviz\data\state.json`
- `%USERPROFILE%\.codex\teamviz\data\events.jsonl`
- `%USERPROFILE%\.codex\teamviz\data\mcp-debug.log`

These are disposable runtime artifacts and should not be committed.

### Publishing Flow

Recommended release flow:

1. run `python .\scripts\package_teamviz.py`
2. push the repository
3. optionally upload the zip to a GitHub Release

### License

MIT
