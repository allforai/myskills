---
name: setup
description: >
  Detect and configure optional external capabilities for the Pi meta-skill adapter
  (agent CLIs, API keys, browser automation). User-invoked only via /skill:setup
  or /skill:meta-skill setup; never invoke it yourself.
---

# Setup — Pi External Capability Management

用户显式调用 `/skill:setup [check|reset|update|impact|refresh]` 才运行。相对路径从本 skill 目录解析；包根目录是上两级。

## Modes

- 无参数: 完整检测与补救引导
- `check`: 只报告状态
- `reset`: 清除假定，从头评估
- `update`: 刷新安装说明
- `impact [from_ref]`: 分析 meta-skill 变更，建议当前项目哪些节点应重跑
- `refresh`: 把当前项目里复制的 helper、协议和运行入口换成已安装包的版本，不重新规划

## Capability Model

所有外部能力都可选。缺了就降级，不要把 setup 当成 bootstrap 失败。

### MCP-backed tools

| Capability | Pi check | Purpose |
|------------|----------|---------|
| browser automation | 当前会话是否已有 Playwright/浏览器工具 | UI verification |

### Agent CLI

交叉验证不需要专门的服务：Pi 直接换一个模型跑，或交给本机装着的另一家 agent CLI；都没有就用新上下文的子代理。

| Capability | Pi check | Purpose |
|------------|----------|---------|
| 生图 | `command -v codex` | 唯一图片生成源（`codex exec`），见 game-art `image-generation-contract` |
| 生视频 | `command -v grok` + `grok --no-auto-update models` 显示已登录 | 唯一视频生成源；需订阅含视频且未被零数据保留关闭 |

### API-key-backed services

| Capability | Env var |
|------------|---------|
| OpenRouter | `OPENROUTER_API_KEY` |
| Google AI（Lyria 配乐生成） | `GOOGLE_API_KEY` |

### Built-in fallback

| Capability | Fallback |
|------------|----------|
| search | 当前 Pi 已加载的 web search 工具；没有就跳过增强搜索 |
| question flow | 纯文本提问 |

不要自动安装扩展、MCP 服务器或另一套 harness。

## Step 1: Status Dashboard

至少报告：浏览器自动化、Codex 与 Grok CLI、两个 API key。
附降级说明：无浏览器则跳过动态 UI 验证；无 Codex 则生图请求阻塞（`blocked_by_missing_image_cli`），无 Grok 则生视频请求阻塞（`blocked_by_missing_video_cli`），二者都没有替代源。

`check` 模式在仪表板后停止。

## Step 2: Remediation

- 缺 env：请用户提供，不要编造 key
- 缺浏览器：说明前提和降级路径，不要代装

## Step 3: Impact Analysis

`impact` 模式不配置外部服务。从当前项目根运行：

```bash
python3 ../../scripts/orchestrator/analyze_skill_update_impact.py \
  --repo-root <myskills_repo> \
  --project-root . \
  --from-ref <from_ref> \
  --output-root .allforai/setup
```

源码安装时 `<myskills_repo>` 是包根的上两级。没有 `<from_ref>` 时仍运行分析器（可省略该旗标）。不是 git 仓库则改传 `--changed-file`。
产物：`.allforai/setup/skill-update-impact.json` 与 `.md`。
用报告决定是否重跑 `/skill:bootstrap`、某个节点或 QA；setup 本身不自动重跑。

## Step 4: Refresh Runtime Copies

`refresh` 模式不检测也不配置外部服务。它只把当前项目 `.allforai/bootstrap/` 里复制的 helper、协议和
`.pi/skills/run/SKILL.md` 换成已安装包的版本，并更新安装记录 `.allforai/bootstrap/runtime-install.json`。
计划（`workflow.json`、node-specs）、运行记录和状态文件都不动。

从当前项目根运行。`<package-root>` 是本 skill 目录上两级；`<canonical-root>` 的解析顺序同
`skills/bootstrap/SKILL.md`：

```bash
python3 <package-root>/scripts/orchestrator/runtime_install.py refresh --host pi \
  --host-root <package-root> --canonical-root <canonical-root> .
```

它打印一个 JSON。按 `status` 如实告诉用户，不要自己补做它拒绝做的事：

- `refreshed`：说明从哪个版本到哪个版本（`from_version` 为空表示项目原来没有安装记录）、换了哪些文件
  （`changed`）、覆盖了哪些用户手改过的副本（`overwritten_local_edits`）。
- `current`：项目副本已经是这个版本。
- `needs_bootstrap`：这个版本改了规划规则，现有计划不能直接配新脚本。说明 `reason`，逐条列出
  `errors` 或 `new_blockers`（连同各自的 `action`），告诉用户需要运行交互式 `/skill:bootstrap`。不要替用户启动它。
- `refused`：说明 `reason` 和 `detail`（没有 bootstrap 过；有运行正在进行或被中断；新版检查脚本没给出结论）。

命令拒绝时一个文件都不能换；不手工复制或编辑项目里的任何副本。刷新不更新 node-spec 和能力知识，
那部分用 `impact` 模式看哪些节点要重跑。
