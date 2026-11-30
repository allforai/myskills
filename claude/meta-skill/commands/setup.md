---
description: "检测和配置外部能力（Playwright、Codex 生图与 Grok 生视频 CLI、OpenRouter、Google AI），状态仪表板加引导配置加一键更新。仅由用户 /setup 显式调用，模型不得自行调用。"
argument-hint: "[check|reset|update|impact|refresh]"
allowed-tools: ["Read", "Write", "Grep", "Bash", "AskUserQuestion"]
---

# Setup — 外部能力管理

用户请求: $ARGUMENTS

## 插件根目录

所有文档路径基于插件安装目录: `${CLAUDE_PLUGIN_ROOT}`

## 模式路由

- **无参数** → 完整引导：检测 → 获取 Key → 验证 → 持久化
- **`check`** → 仅检测当前状态（全部外部能力的可用性仪表板）
- **`reset`** → 清除已有配置，重新引导
- **`update`** → 更新所有已安装的插件和技能（见 Step 5）
- **`impact [from_ref]`** → 根据 meta-skill 更新内容，分析当前项目哪些节点/环节需要重跑（见 Step 6）
- **`refresh`** → 把当前项目里复制的脚本、协议、运行引擎和运行入口换成已安装插件的版本，不重新规划（见 Step 7）

## 外部能力总览

插件套件依赖以下外部能力，分为三类：

### MCP 工具（需安装插件）

| 能力 | 探测方式 | 用途 |
|------|---------|------|
| Playwright | `mcp__playwright__browser_navigate` 或 `mcp__plugin_playwright_playwright__browser_navigate` 可用性（任一可用即就绪） | UI 自动化：验证、E2E 测试、死链扫描 |

### Agent CLI（生成，以及换一个模型看）

| 能力 | 探测方式 | 用途 |
|------|---------|------|
| Codex CLI | `command -v codex` | 生图（文生图、按参考图编辑），见 game-art `image-generation-contract`；也可作交叉验证的第二平台 |
| Grok CLI | `command -v grok` + `grok --no-auto-update models` 显示已登录 | 生视频（`image_to_video` / `reference_to_video`）；需订阅含视频，账号零数据保留（ZDR）时视频不可用；也可作交叉验证的第二平台 |

交叉验证（XV）不需要专门的服务：把摘要交给本机装着的另一家 agent CLI，没有就用新上下文的子代理（见 `knowledge/cross-phase-protocols.md`）。

### API Key 服务（需配置密钥）

| 能力 | Key 格式 | 用途 | 备注 |
|------|---------|------|------|
| OpenRouter | `sk-or-...` | 脚本通道的交叉验证 | 脚本直接读环境变量 |
| Google AI | `AIza...` | 配乐生成（game-audio 的 Lyria） | 缺失时该节点返回 `blocked_by_missing_google_key` |

### 内置工具（始终可用）

| 能力 | 用途 |
|------|------|
| WebSearch | 搜索驱动设计、媒体搜索 |

**所有外部能力均为可选 — 未配置时技能正常运行，跳过对应增强功能或走降级链。**

## 执行流程

### Step 1: 检测当前状态

检测所有外部能力的就绪状态：

#### 工具可用性检测方法（重要）

Claude Code 使用**延迟加载（deferred tools）**机制：MCP 工具可能已注册但未激活到当前上下文。检测工具是否可用需要**同时检查两个来源**：

1. **当前激活工具列表** — 已加载到上下文中的工具，可直接调用
2. **`<available-deferred-tools>` 列表** — 会话开始时系统消息中列出的延迟加载工具名称

**判定规则：工具名出现在任一列表中即为「可用」。** 不要因为工具仅在 deferred 列表中就误报为「未安装」。

#### 1a. Playwright MCP

1. **检查 MCP 工具**：在激活工具列表和 `<available-deferred-tools>` 中查找 `mcp__playwright__browser_navigate` 或 `mcp__plugin_playwright_playwright__browser_navigate`（任一前缀、任一列表匹配即通过）
   - 可用 → **✅ 就绪**
   - 不可用 → **❌ 未安装**（提示安装 Playwright MCP，见 Step 1.5a）

#### 1b. OpenRouter

检查 `OPENROUTER_API_KEY` 环境变量：已设置 → 脚本 XV 就绪；未设置 → 未就绪。

#### 1d. Google AI

检查 `GOOGLE_API_KEY` 环境变量：已设置 → 就绪；未设置 → 未就绪。

#### 1e. 生成 CLI（Codex 生图 / Grok 生视频）

1. **Codex**：`command -v codex`
   - 找到 → **✅ 生图就绪**
   - 未找到 → **❌ 生图不可用**（生图请求会返回 `blocked_by_missing_image_cli`，没有替代生图源）

2. **Grok**：`command -v grok`，找到后运行 `grok --no-auto-update models`
   - 输出含已登录信息 → **✅ 已登录**（视频是否可用还取决于订阅与 `/privacy` 设置，首次生成时才能确认）
   - 显示 "You are not authenticated" → **⚠️ 未登录**
   - 未找到 → **❌ 生视频不可用**（返回 `blocked_by_missing_video_cli`）

#### 状态仪表板输出

展示所有外部能力的状态汇总：

```
## 外部能力状态

| 能力 | 类型 | 状态 | 用途 |
|------|------|------|------|
| Playwright | 用户级 MCP | {✅ 就绪 / ❌ 未安装} | UI 自动化 |
| Codex CLI | Agent CLI | {✅ 就绪 / ❌ 未安装} | 生图；交叉验证的第二平台 |
| Grok CLI | Agent CLI | {✅ 已登录 / ⚠️ 未登录 / ❌ 未安装} | 生视频；交叉验证的第二平台 |
| OpenRouter | Key | {就绪/未就绪} | 脚本通道的交叉验证 |
| Google AI | Key | {就绪/未就绪} | 配乐生成 |
| WebSearch | 内置 | 就绪 | 搜索 |

降级链:
  交叉验证: 另一家 agent CLI → OpenRouter 脚本 → 新上下文子代理（记为同模型）
  生图: 只用 Codex，缺失即阻塞（无降级）
  生视频: 只用 Grok CLI，缺失即阻塞（无降级）
  Playwright 不可用 → 无降级（提示安装）
```

**模式分支**：

- `check` 模式 → 输出状态仪表板后结束（附带未就绪项的安装/配置提示）
- `reset` 模式 → 继续 Step 1.5（全部 MCP）→ Step 2（全部 Key）
- 无参数模式：
  - 全部就绪 → 询问「所有外部服务已配置完毕，是否需要重新配置？」
  - 有未就绪项 → 继续 Step 1.5（仅未就绪的 MCP）→ Step 2（仅未就绪的 Key）

### Step 1.5: MCP 工具安装引导

对每个未就绪的 MCP 工具，按顺序引导安装。**已就绪的跳过。**

#### 1.5a. Playwright（若未就绪）

执行安装命令：

```bash
claude mcp add -s user playwright -- npx -y @playwright/mcp@latest
```

安装成功后提示：

```
Playwright MCP 已注册到用户级配置。需重启 Claude Code 后生效。
```

#### 1.5b. 生成 CLI（若未就绪）

只提示，不代装（安装会改用户的 shell 配置，登录需要浏览器）：

```
生图需要 Codex CLI：按 OpenAI 官方说明安装 codex 并登录。
生视频需要 Grok CLI：先阅读 https://x.ai/cli/install.sh，再运行
  curl -fsSL https://x.ai/cli/install.sh | bash
然后在终端运行 `grok login`。视频需要订阅含视频（如 SuperGrok）；
若报 "unavailable under zero data retention (ZDR)"，在 grok 里用 `/privacy` 关闭零数据保留，
或按 https://docs.x.ai/build/settings/zdr-video-storage 配置自有存储桶。
```

### Step 2: 引导获取 Key

按顺序引导每个未配置的服务。**已配置的服务跳过（除非 reset 模式）。**

#### 2a. OpenRouter

使用 AskUserQuestion 询问：

**「你是否已有 OpenRouter API Key？」**

选项：
- **已有 Key** — 我已经有 OpenRouter API Key，直接配置
- **需要注册** — 带我去获取一个
- **跳过** — 暂不配置 OpenRouter

##### 选择「需要注册」时：

展示注册步骤：

```
OpenRouter 注册步骤：

1. 访问 https://openrouter.ai
2. 点击右上角 Sign Up，使用 Google/GitHub 登录
3. 进入 https://openrouter.ai/keys 创建 API Key
4. 复制 Key（以 sk-or- 开头）

提示：
- OpenRouter 按用量计费，交叉验证每次调用成本约 $0.01-0.05
- 建议先充值 $5 试用，足够运行数十次完整产品设计流程
```

然后使用 AskUserQuestion 询问「请粘贴你的 OpenRouter API Key」（提供"其他"输入框让用户粘贴）。

##### 选择「已有 Key」时：

使用 AskUserQuestion 询问「请粘贴你的 OpenRouter API Key」。

##### 选择「跳过」时：

记录跳过，继续下一个服务。

#### 2c. Google AI

使用 AskUserQuestion 询问：

**「你是否已有 Google AI API Key？」**

选项：
- **已有 Key** — 我已经有 Google AI API Key，直接配置
- **需要注册** — 带我去获取一个
- **跳过** — 暂不配置 Google AI

##### 选择「需要注册」时：

展示注册步骤：

```
Google AI API Key 获取步骤：

1. 访问 https://console.cloud.google.com/
2. 创建或选择项目
3. 启用 Vertex AI API:
   在终端运行: gcloud services enable aiplatform.googleapis.com
   或在控制台搜索 "Vertex AI API" 并启用
4. 访问 https://console.cloud.google.com/apis/credentials
5. 点击 "Create Credentials" -> "API Key"
6. 复制 Key（以 AIza 开头）

提示：
- 需要 Google Cloud 账号（有免费额度）
- 用途: 配乐生成（game-audio 的 Lyria）；生图走 Codex，生视频走 Grok CLI，不用这个 Key
- 建议限制 Key 仅允许 Vertex AI API 调用
```

然后使用 AskUserQuestion 询问「请粘贴你的 Google AI API Key」（提供"其他"输入框让用户粘贴）。

##### 选择「已有 Key」时：

使用 AskUserQuestion 询问「请粘贴你的 Google AI API Key」。

##### 选择「跳过」时：

记录跳过，继续下一个服务。

### Step 3: 持久化 Key

对 Step 2 中获取到的每个 Key 执行持久化（跳过的服务不处理）。

**存储位置**：用户 shell 配置文件（`~/.zshrc` 或 `~/.bashrc`）的 export 语句。

**原理**：脚本和节点直接读环境变量，Key 不写入任何 JSON 文件，避免被插件更新/重装覆盖。

**操作流程**：

1. **检测 shell 类型**：
   ```bash
   echo $SHELL
   ```
   - `/bin/zsh` → 配置文件 `~/.zshrc`
   - `/bin/bash` → 配置文件 `~/.bashrc`

2. **生成 export 语句**：

   ```bash
   # myskills API Keys
   export OPENROUTER_API_KEY="sk-or-..."
   export GOOGLE_API_KEY="AIza..."
   ```

3. **使用 AskUserQuestion 确认**：展示将要追加的内容，请用户确认：

```
将追加以下 export 到 {~/.zshrc 或 ~/.bashrc}：

  export OPENROUTER_API_KEY="sk-or-...{后4位}"
  export GOOGLE_API_KEY="AIza...{后4位}"

确认写入？
```

4. **写入**：追加到 shell 配置文件（检查是否已有同名 export，有则替换而非重复追加）
5. **生效方式**：
   - 当前终端：运行 `source ~/.zshrc`（或 `~/.bashrc`）立即生效
   - 新终端：自动生效
   - 已打开的 Claude Code 会话：需**重启**才能读到新环境变量

### Step 4: 验证与报告

输出最终状态报告：

```
## 外部服务配置完成

| 服务 | Key | 存储位置 | 用途 |
|------|-----|---------|------|
| OpenRouter | sk-or-...{后4位} | shell 环境变量 | XV 交叉验证 |
| Google AI | AIza...{后4位} | shell 环境变量 | 配乐生成 |

下一步：运行 source ~/.zshrc 后重启 Claude Code，然后 /setup check 验证连接。
```

对于跳过的服务，状态列显示「已跳过（可选）」。
对于之前已配置的服务，状态列显示「已配置（未修改）」。

## 报告输出要求（强制执行）

### check 模式报告

```
## 外部能力状态

MCP 工具（用户级 claude mcp add -s user）:
  Playwright       {✅ 就绪 / ❌ 未安装}   UI 自动化

Agent CLI:
  Codex            {✅ 就绪 / ❌ 未安装}   生图；交叉验证的第二平台
  Grok             {✅ 已登录 / ⚠️ 未登录 / ❌ 未安装}   生视频；交叉验证的第二平台

API Key（环境变量）:
  OpenRouter Key   {就绪/未就绪}   脚本通道的交叉验证
  Google AI Key    {就绪/未就绪}   配乐生成

内置:
  WebSearch        就绪            搜索

{若有未就绪的 MCP 工具或 Key：运行 /setup 进行安装和配置}
{若 Playwright 已安装但工具不可用：需重启 Claude Code}
{注: 所有外部能力均为可选，未配置不影响核心功能}
```

### 完整配置报告

```
## 外部服务配置完成

| 服务 | Key | 状态 | 用途 |
|------|-----|------|------|
| OpenRouter | sk-or-...{后4位} | {已写入 shell / 已跳过 / 已配置} | XV 交叉验证 |
| Google AI | AIza...{后4位} | {已写入 shell / 已跳过 / 已配置} | 配乐生成 |

MCP 工具（Step 1.5 已引导安装）:
  Playwright     {已安装/已跳过/之前已就绪}  UI 自动化

下一步：重启 Claude Code 后运行 /setup check 验证连接。
```

### Step 5: 更新已安装的插件和服务（仅 `update` 模式）

`update` 模式跳过 Step 1-4，直接执行更新流程。

#### 5.0 先确认读的是当前安装的版本

这份说明来自会话启动时加载的插件目录（`${CLAUDE_PLUGIN_ROOT}`）。会话开着时插件被更新过，就会出现"读的是旧版说明、装的已是新版"：照旧说明执行会去恢复已删除的配置、检查已不存在的服务。

比较 `${CLAUDE_PLUGIN_ROOT}/.claude-plugin/plugin.json` 的 `version` 与 `~/.claude/plugins/installed_plugins.json` 里 `meta-skill@*` 的 `version`：

- 相同 → 继续 5a。
- 不同 → 不执行任何更新步骤，只报告两个版本号，并提示：「这个会话加载的是旧版 setup 说明。请退出当前会话并重新启动 Claude Code，再运行 `/meta-skill:setup update`。」

#### 5a. 更新 Claude Code 插件

1. **同步 marketplace git 缓存**（关键步骤）：

   ```bash
   for dir in ~/.claude/plugins/marketplaces/*/; do
     if [ -d "$dir/.git" ]; then
       echo "同步 marketplace 缓存: $(basename $dir)"
       git -C "$dir" pull origin main 2>/dev/null || git -C "$dir" pull 2>/dev/null || echo "$(basename $dir) 同步失败，跳过"
     fi
   done
   ```

2. **读取已安装插件列表**：
   ```bash
   cat ~/.claude/plugins/installed_plugins.json
   ```

3. **逐个更新**：
   ```bash
   claude plugin update <plugin-name>@<scope>
   ```

4. **汇总报告**：列出每个插件的更新前后版本

#### 更新报告

```
## 更新完成

Claude Code 插件:
  meta-skill    0.3.0 → 0.4.0  ✅
  ...

⚠️ 插件有更新时，必须重启 Claude Code 才能生效。
   请退出当前会话并重新启动 Claude Code。

下一步建议：重启后在项目目录运行 `/setup impact <更新前版本或 git ref>`，
生成需要重跑的节点建议。
```

**重启提示规则**：
- 任何插件版本发生变化 → 必须提示重启
- 所有插件均无更新 → 不提示重启
- 提示文案必须包含「请退出当前会话并重新启动 Claude Code」，不能只说"需要重启"

### Step 6: Skill 更新影响分析（仅 `impact` 模式）

`impact` 模式用于版本更新后判断当前项目哪些环节需要重跑。它不执行节点，只生成可审计建议。

#### 输入

支持：

```text
/setup impact
/setup impact <from_ref>
```

- `<from_ref>` 可为更新前的 git commit、tag、branch 或版本对应 ref。
- 如果没有 `<from_ref>`，仍然生成报告，但状态为 `needs_change_input`，要求补充变更来源。
- 当前项目必须优先读取 `.allforai/bootstrap/workflow.json` 和
  `.allforai/bootstrap/node-specs/`；不存在时只输出全局建议。

#### 执行

在当前项目根目录运行：

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/orchestrator/analyze_skill_update_impact.py \
  --repo-root ${CLAUDE_PLUGIN_ROOT} \
  --project-root . \
  --from-ref <from_ref> \
  --output-root .allforai/setup
```

如果 `${CLAUDE_PLUGIN_ROOT}` 不是 git checkout，或 `<from_ref>` 不可用，则允许改用显式变更文件：

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/orchestrator/analyze_skill_update_impact.py \
  --repo-root ${CLAUDE_PLUGIN_ROOT} \
  --project-root . \
  --changed-file claude/meta-skill/skills/game-art/30-generate/image-generation-contract/SKILL.md \
  --output-root .allforai/setup
```

#### 输出

必须写入：

```text
.allforai/setup/skill-update-impact.json
.allforai/setup/skill-update-impact.md
```

报告内容包括：
- 当前 meta-skill 版本；
- 变更来源；
- 变更文件；
- 受影响 skill；
- 全局建议；
- 匹配到的当前项目 node_id；
- 每个节点的重跑理由和推荐动作。

#### 判定原则

- 先按 node-spec 中显式引用的 skill 路径匹配。
- 再按领域保守匹配，例如：
  - `game-art` 改动 → art-generation / art-qa / visual acceptance 相关节点；
  - `visual-qa` 改动 → 截图验收、视觉验收、art-qa；
  - `game-frontend` 改动 → game frontend binding/smoke/runtime visual QA；
  - `game-design` 改动 → 游戏策划节点和下游 handoff/art-input；
  - `app-design` 改动 → app 策划节点和下游 UI/program handoff；
  - `bootstrap` 改动 → 建议重新 `/bootstrap`。
- 该命令只给出“重跑建议”，不自动执行 `/bootstrap` 或 `/run`。
- 如果建议不确定，宁可标为 `medium` 并说明原因，不要静默忽略。

### Step 7: 刷新项目里的运行时副本（仅 `refresh` 模式）

`refresh` 模式跳过 Step 1-6。它只做一件事：把当前项目 `.allforai/bootstrap/` 里复制的脚本、协议、运行引擎和 `.claude/commands/run.md` 换成已安装插件的版本，并更新安装记录 `.allforai/bootstrap/runtime-install.json`。计划（`workflow.json`、node-specs）、运行记录和各种状态文件都不动。

在当前项目根目录运行：

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/orchestrator/runtime_install.py refresh --host claude \
  --host-root ${CLAUDE_PLUGIN_ROOT} .
```

它打印一个 JSON。按 `status` 如实告诉用户，不要自己补做它拒绝做的事：

- `refreshed` → 说明从哪个版本到哪个版本（`from_version` 为空表示项目原来没有安装记录）、换了哪些文件（`changed`）、覆盖了哪些用户手改过的副本（`overwritten_local_edits`）。
- `current` → 项目副本已经是这个版本。
- `needs_bootstrap` → 这个版本改了规划规则，现有计划不能直接配新脚本。说明原因（`reason`），逐条列出 `errors` 或 `new_blockers`（连同各自的 `action`），告诉用户需要运行交互式 `/bootstrap`。不要替用户启动它。
- `stale_session` → 这个会话加载的是旧版插件（`loaded_version`），已安装的是 `installed_version`。提示：「请退出当前会话并重新启动 Claude Code，再运行 `/meta-skill:setup refresh`。」
- `refused` → 说明 `reason` 和 `detail`（没有 bootstrap 过；有运行正在进行或被中断；新版检查脚本没给出结论）。

铁律：命令拒绝时一个文件都不能换；不手工复制或编辑项目里的任何副本。刷新不更新 node-spec 和能力知识，那部分用 `impact` 模式看哪些节点要重跑。

## 铁律（强制执行）

1. **Key 不落项目目录** — API Key 不得写入 `.allforai/` 或任何用户项目目录下的文件
2. **Key 不写入 JSON** — API Key 不写入任何 JSON 配置文件，只放在 shell 环境变量里
3. **不自动写入** — 写入 shell 配置前必须展示内容并获得用户确认
4. **不阻塞主流程** — 本命令仅配置增强功能。未配置任何服务不影响技能的核心功能
