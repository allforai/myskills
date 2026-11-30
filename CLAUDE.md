# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository Purpose

This is **myskills** — a Claude Code / Codex plugin collection covering the full pipeline from product design → development forge → QA validation → architecture governance, with Pi adapters for `meta-skill`, `cross-exam`, and `keep-code-simple`. It is a **plugin development repository**, not a product codebase. The plugins are applied to external user projects.

## Directory Structure

```
myskills/
├── claude/                   # Claude Code platform
│   ├── meta-skill/           # Unified meta-skill (replaces 6 static plugins)
│   │   ├── .claude-plugin/   # Plugin + marketplace manifests
│   │   ├── skills/           # bootstrap/SKILL.md (project analysis + generation)
│   │   └── knowledge/        # Capability templates, orchestrator, protocols
│   ├── superstorm/
│   ├── grillstorm/
│   └── jev/                  # Jev (TypeSafe decision model via OpenRouter): model routing, batch classify, code scan
│
├── codex/                    # Codex platform (fully native)
│   ├── meta-skill/           # AGENTS.md + SKILL.md adapter
│   ├── superstorm-skill/
│   ├── grillstorm/
│   └── cross-exam-skill/
│
├── pi/
│   ├── meta-skill/           # Pi adapter: /skill:bootstrap → generated /skill:run
│   └── cross-exam/           # Pi package: /skill:cross-exam + keep-code-simple (not product-review)
│
├── shared/                   # Platform-agnostic assets
│   └── scripts/
│       ├── product-design/   # Python data transform scripts
│       └── code-replicate/   # Python reverse-engineering scripts
│
├── CLAUDE.md                 # This file
└── MIGRATION.md              # Migration guide from old structure
```

## Four-Layer Architecture

```
All capabilities are now unified under **meta-skill** — a single plugin that generates
project-specific node-specs and orchestrator configs via `/bootstrap`, then executes them via `/run`.

The four original layers (product-design, dev-forge, demo-forge, code-tuner) plus
code-replicate and ui-forge are preserved as capability templates in
`claude/meta-skill/knowledge/capabilities/`.
```

## Claude Meta-Skill Structure

```
claude/meta-skill/
├── .claude-plugin/
│   ├── plugin.json          # Plugin manifest
│   └── marketplace.json     # Marketplace listing
├── skills/
│   └── bootstrap/SKILL.md   # Project analysis + node-spec generation
├── hooks/
│   ├── hooks.json           # PreToolUse Skill gate registration
│   └── user-only-skills.sh  # Refuses model-side calls to /bootstrap and /setup
├── knowledge/
│   ├── capabilities/        # Capability templates (discovery, translate, tune, etc.)
│   ├── orchestrator-template.md  # Template for generating run.md
│   ├── diagnosis.md         # Full-chain diagnosis protocol
│   ├── learning-protocol.md # Cross-session learning
│   ├── feedback-protocol.md # Anonymous feedback submission
│   └── safety.md            # Default safety configuration
└── commands/
    └── bootstrap.md         # /bootstrap slash command
```

User workflow: `/bootstrap` analyzes the target project → generates `.allforai/bootstrap/` (workflow.json + node-specs) → `/run <goal>` executes the generated workflow.

On a product route that ships a user interface, `/bootstrap` does more before it plans: it writes `experience_priority` into the profile, proposes 2–3 experience directions (体验方向) with one recommended and records the one the user selects — or, only when the user explicitly delegates the choice, the one it picks on their behalf — then plans experience-design nodes and a two-stage experience quality gate (体验质量门: design and runtime) that blocks the run from finishing. `/run` asks nothing (ADR-0018): it records the Run Policy defaults when nobody chose, a node that meets a user-visible rule the frozen intent does not settle builds with its recommended option and records it in `.allforai/bootstrap/run-decisions/<node_id>.json`, and completion lists every decision made for the user — delegated directions, choices the run took, defaulted Run Policy. The next interactive `/bootstrap` asks those choices so the user can confirm or overturn them. On any product route that plans a `product-verify` node, `/bootstrap` also plans a use-case node beside the implementation nodes (`knowledge/capabilities/use-case.md`): it writes the acceptance cases — interface cases included — from the design while the code is being written, and every `product-verify` node waits for it.

Upgrade impact: a product-route project bootstrapped before this has no `experience_priority`, so its first `/run` after the upgrade stops with `missing_experience_priority` — rerun the interactive `/bootstrap` to fill it in. `local-change` routes and legacy profiles without `task_route` are unaffected. A project whose `.allforai/bootstrap/` still holds only the retired `state-machine.json` (no `workflow.json`) now fails validation with `retired_bootstrap_format` instead of passing silently — rerun `/bootstrap`. A product-route project bootstrapped before ADR-0011 has a `decision-coverage.json` without provenance (or none) and fails with `decision_coverage_unproven` / `missing_decision_coverage` — rerun A0 (concept pass + per-node decision rehearsal) from interactive `/bootstrap`; a new product draft must now declare `dimensions` and `stateful` (empty lists allowed). A concept bootstrapped before this has no `roles[].surface`; product-analysis and experience-map treat that as an upstream defect rather than giving every role a screen (game and from-code runs have no concept and are not affected) — rerun the concept phase (or add `surface` to each role in `product-concept.json` and regenerate `concept-baseline.json`). A `use-case-tree.json` written before the use-case gate has no `cases[].id` / `screen_refs`; a product-verify node bootstrapped after it refuses that tree as an upstream defect — rerun product-analysis. Node-specs bootstrapped earlier do not run the gate until `/bootstrap` is rerun. A product-route workflow that plans a `product-verify` node but no producer of `use-case-tree.json` (or one that waits for implementation, or a `product-verify` node that does not wait for it) now fails validation with `missing_use_case_node` / `use_case_node_after_implementation` / `verify_not_blocked_by_use_cases` / `use_cases_not_blocked_by_experience_design` — rerun `/bootstrap`. A node-spec that declares `parallel_write_scopes` must either anchor `defensive-patterns.md#pattern-k` (unhit defense deferral) and `#pattern-l` (reuse before build) — when it writes program code — or state that it writes no program code (documents, records, assets); one bootstrapped before this has neither and fails validation with `missing_simplicity_anchor` — rerun `/bootstrap` (game 2D production specs are regenerated by `expand_game_2d_production.py`). Since ADR-0021 every node declares a `model_tier` (`strong`, `standard`, `light`) and `.allforai/bootstrap/model-tiers.json` holds a `profile` the user picks (three digits, the model level for light, standard and strong work: `123`, `223`, `222`, `333`; the first `/run` recommends one and asks once) and, per host, the three levels' models, which each run chooses without asking (edit the file to change either, delete a value to be asked or have it chosen again); judges always run on `strong`. A project bootstrapped before ADR-0021 declares no tiers, so every node runs on `strong` and keeps its copied run engine until `/bootstrap` is rerun. A project bootstrapped before ADR-0018 keeps its generated run entry (and, on Codex, its copied `flow.py`): it still asks the Run Policy questions on Codex/Pi and still ends `needs_product_decision` when a node parks a product decision — rerun `/bootstrap` to get the unattended rule. A project bootstrapped before ADR-0019 keeps its copied scripts (and, on Codex, `flow.py`): a file a repair node rewrote is still reported as an external change at the next start, and on Codex a clean exit with artifacts left by an earlier attempt still completes a node whose worker reported failure — rerun `/bootstrap`. A project bootstrapped before 0.37.0 keeps its copied run engine and scripts together, so on Claude and Pi its transitions are still written by the model rather than by `record_transition.py`, and its readiness report has no `action` per blocker — rerun `/bootstrap` to get both. A project bootstrapped before 0.38.0 keeps its copied run engine and scripts: on Claude a repair that stales completed nodes is still charged as undelivered and the stale nodes rerun only at the next start, a repair node behind never-run QA nodes of its loop still ends `exhausted_repair_loop`, and a node whose latest attempt failed can still be held by `stale_evidence` after its upstream is reset — rerun `/bootstrap`. From the release that adds `runtime_install.py` (ADR-0022) a plugin update no longer needs a re-plan by default: `/setup refresh` (Codex: `setup refresh`; Pi: `/skill:setup refresh`) replaces the copied scripts, protocols, run engine and run entry, and refuses with `needs_bootstrap` when the release changed the plan contract or its validators reject the existing plan. A project bootstrapped earlier has no `runtime-install.json`: on Claude a new session says so; on Codex and Pi nothing does until it is refreshed once. On Claude and Pi it can be refreshed if it was bootstrapped at 0.37.0 or later; on Codex, if it has the repair ledger helper (`repair_authorization.py`).

## Shared Data Contract: `.allforai/`

All plugins read/write to a project-local `.allforai/` directory. This is the inter-plugin data bus. **product-design must run first**; downstream plugins depend on its output.

```
.allforai/
├── discovery/               # source-summary.json, file-catalog.json, infrastructure-profile.json, reuse-assessment.json
├── product-concept/         # product-concept.json, concept-baseline.json, decision-journal.json
├── product-map/             # role-profiles, task-inventory, task-index, business-flows, constraints
├── experience-map/          # journey-emotion-map, experience-map, interaction-gate
├── use-case/                # use-case-tree (JSON, machine), use-case-report (Markdown, human)
├── feature-gap/             # gap-tasks.json, gap-report.md
├── tech-spec/               # api-spec.json, db-schema.md, protocol-spec.md (from design-to-spec)
├── infra-design/            # infra-design.json, infra-design.md
├── security-design/         # security-design.json, security-design.md
├── data-architecture/       # data-architecture.json, data-architecture.md
├── design-audit/            # audit-report (JSON + Markdown)
├── ui-design/               # ui-design-spec.md, tokens.json, interaction-spec.md, preview/*.html
├── game-design/             # system-spec.json, config-schema.json, protocol-spec.md (game-specific generate-artifacts outputs)
├── generate-artifacts/      # cli/pipeline/service/sdk archetype artifacts (command-tree, dag-spec, etc.)
├── demo-forge/              # demo-plan.json, forge-data.json, verify-report.json (demo + integration testing)
├── product-verify/          # static-report, dynamic-report, verify-report, use-case-report.html, ui-helper-profile.json, evidence-entries/<node>.json + evidence/
├── spec-compliance/         # spec-compliance-report.json
├── pipeline-closure/        # pipeline-closure-report.json
├── security-verify/         # security-verify-report.json
├── quality-checks/          # deadhunt-report.json, fieldcheck-report.json (from quality-checks capability)
├── deadhunt/                # validation-profile, static-analysis/, tests/, fix-tasks
├── code-tuner/              # tuner-profile, phase1-4 JSONs, tuner-report, tuner-tasks
├── concept-acceptance/      # acceptance-report.json
├── runtime-smoke/           # smoke-report.json, evidence-entries/<node>.json + evidence/
├── visual-verify/           # visual-verify-report.json, surface-inventory.json, case-matrix.json, visual-baseline.json,
                             # screenshot-manifest.json, visual-review-*.json, evidence-entries/<node>.json + evidence/
├── test-verify/             # test-verify-report.json, evidence-entries/<node>.json + evidence/
├── translate/               # translation-manifest.json
├── launch-prep/             # competitive-research, compliance-checklist, launch-checklist
└── bootstrap/               # workflow.json, bootstrap-profile.json, plan-confirmation.json,
                             # plan-confirmation-journal.json, repair-authorizations.json, run-policy.json, model-tiers.json, runtime-install.json, run-decisions/<node>.json, flow-writes.json, routed-defects.json,
                             # safety-quarantine.json, node-specs/, scripts/, learned/
```

**Output contract**: JSON files are machine-readable (complete fields, for AI agents and automation); Markdown `*-report.md` files are human-readable summaries. Never duplicate JSON content in Markdown. Runtime verify gates (product-verify, runtime-smoke-verify, test-verify, visual-verify) keep their report names and also write `evidence-entries/<node>.json` in cross-exam's ledger-entry shape (ADR-0008), validated by the shared evidence engine. product-verify walks every acceptance case in `use-case/use-case-tree.json` under its id and renders `use-case-report.html` — each case beside the frames (and recording) of its walk — with `check_use_case_evidence.py`, which refuses an unwalked case. visual-verify captures across the device axis of `shared/visual-acceptance`, mirrored into `claude/meta-skill/scripts/visual` beside the engine mirror (#61).

## Installing Plugins

Follow each harness's own install surface. Do not use repo `install.sh` scripts.

**Claude Code** — each plugin dir is a marketplace; register then install:

```text
claude plugin marketplace add /path/to/myskills/claude/meta-skill
claude plugin install meta-skill@meta-skill

claude plugin marketplace add /path/to/myskills/claude/superstorm
claude plugin install superstorm@superstorm
```

Optional: `claude/grillstorm` → `grillstorm@grillstorm`. Restart `claude` after install.
Optional: `claude/jev` → `jev@jev` (needs `OPENROUTER_API_KEY`). `/jev on|off|status` toggles per-project model routing (off by default; Jev judges each typed prompt and, when it is easy, suggests delegating it to a cheaper-model subagent; status shows suggested vs delegated and tokens per model); `classify` and `code-scan` are model-invoked skills. Config and state live in `${XDG_CONFIG_HOME:-~/.config}/jev/`; outbound data must be listed in `allow.json` there.
Grillstorm requires official Matt Pocock skills (`grilling`, `to-spec`, `to-tickets`, `tdd`, `code-review`, …). If they are missing, it asks once and can install them via `scripts/install_official_skills.py`. It never calls official `implement`.

**Codex** — discover `SKILL.md` folders from `$CODEX_HOME/skills` (default `~/.codex/skills`):

```text
~/.codex/skills/meta-skill   →  myskills/codex/meta-skill
~/.codex/skills/superstorm    →  myskills/codex/superstorm-skill
~/.codex/skills/cross-exam   →  myskills/codex/cross-exam-skill
~/.codex/skills/grillstorm   →  myskills/codex/grillstorm
```

Do not install retired Codex layer packs (`product-design`, `dev-forge`, `demo-forge`, `code-tuner`, `code-replicate`, `ui-forge`). Those jobs go through `codex/meta-skill`.

**Pi** — install local packages, then restart/reload Pi. Do not copy `claude/meta-skill` into Pi skill discovery; nested capability `SKILL.md` files would register as independent skills.

```text
pi install git:github.com/allforai/myskills
```

Source checkout subpackages also work: `pi install /path/to/myskills/pi/meta-skill` and `pi install /path/to/myskills/pi/cross-exam`.

meta-skill: `/skill:bootstrap [path]`, then `/skill:run [goal]` in the target project. Optional `/skill:setup`, `/skill:journal`, `/skill:journal-merge`. cross-exam: `/skill:cross-exam [target]` — independent fresh-context probers required; refuse rather than self-audit. keep-code-simple: `/skill:keep-code-simple [scope]`. Superstorm, grillstorm, and product-review are not ported. Optional, already-installed `pi-subagents` enables concurrent work; a bare Pi may run meta-skill/keep-code-simple serially with disclosure, but cannot run cross-exam. Do not install extensions automatically.

`keep-code-simple` is also bundled in Claude's superstorm plugin and in the Codex cross-exam folder (nested `keep-code-simple/SKILL.md`). Keep its shared protocol authoritative at `shared/keep-code-simple/protocol.md`; after edits run `python3 shared/keep-code-simple/sync.py`, then `--check`. Committed mirrors make installed packages self-contained.

## External Services

No plugin ships an MCP server (ADR-0020). Cross-model validation (XV) hands a summary to another platform's agent CLI installed on the machine (`codex`, `grok`, `claude`), switches model where the host can (Pi), or falls back to a fresh-context sub-agent recorded as the same model. Web research uses each host's own search. Images come from Codex, video from the Grok CLI (`claude/meta-skill/skills/game-art/30-generate/image-generation-contract/SKILL.md`).

Two optional API keys remain; `/setup` also checks the agent CLIs (Codex for images, Grok for video, which needs `grok login` on a plan that includes video):

| Service | Env Variable | Used By | Purpose |
|---------|-------------|---------|---------|
| OpenRouter | `OPENROUTER_API_KEY` | meta-skill script XV, jev | Script-channel cross-model checks; Jev decisions |
| Google AI | `GOOGLE_API_KEY` | game-audio | Lyria music generation |

All services are optional — plugins work without them, skipping enhanced features.

## Prebuilt Python Scripts

Scripts in `shared/scripts/` are platform-agnostic data transform tools:

- `shared/scripts/product-design/` — product-map generation, experience-map, design-audit, etc.
- `shared/scripts/code-replicate/` — reverse-engineering discovery, merge, validation

Claude plugins also keep a copy in their own `scripts/` directory (since `${CLAUDE_PLUGIN_ROOT}` resolves to the plugin cache, not the repo source).

## Tests

`.githooks/pre-commit` runs the fast guards on every commit (seconds). `shared/suites/run_suites.sh` runs every suite in the repo from `shared/suites/suites.txt` (~9 minutes, most of it `claude/meta-skill/tests/unit`); run it by hand before a release or after a `claude/meta-skill` change. There is no CI and none is to be added — a guard that must run automatically goes in the hook. A new test directory must be added to `shared/suites/suites.txt`; `shared/suites/test_suite_coverage.py` fails until it is (ADR-0010: a check nothing invokes does not exist). Adding a new repo contract script (`check_*.py` / `smoke_*.py` under `shared/scripts/orchestrator/`) must invoke it from the hook or reference it from a test; `shared/suites/test_suite_coverage.py` fails until one of those is true. The run engine's `node:test` suite (`claude/meta-skill/knowledge/run-engine/tests/`) is run by the hook when `node` is installed; without `node` the hook prints that it was not run. A rule stated in several files (the three run templates, the `user_steps` rule) is registered in `shared/seam-contracts/clauses.json`: the authority marks it with `clause-begin:<id>` / `clause-end:<id>`, every copy carries a `clause:<id>@<hash>` stamp, and the hook fails until each copy is reread and restamped after the rule changes (`check_clauses.py --hashes` prints the current stamps). Every bash block in a run template is marked `snippet:` (executed by `test_template_snippets.py`) or `illustrative:` with a reason.

A release whose upgrade note says a project must rerun `/bootstrap` for the new engine or scripts to work with its existing plan or state (a changed record format, script argument or required field) increments `PLAN_CONTRACT` in `claude/meta-skill/scripts/orchestrator/runtime_install.py` in the same commit; a release that only fixes behaviour does not. That number is what lets `/setup refresh` deliver the fix without re-planning (ADR-0022). A file `/run` executes from the project goes in that script's manifest, which is the only copy list.

## Skill Development Conventions

- **Skill files** live at `skills/<name>/SKILL.md` and use YAML frontmatter with `name:` and `description:` fields. The description is the trigger text that determines when Claude invokes the skill. A flat `skills/<name>.md` still works as a user-typed `/name` but never enters the model's skill list, so do not use that layout.
- **Command files** (`commands/*.md`) define slash commands. They support YAML frontmatter for arguments and can include `AskUserQuestion` patterns for interactive flows.
- **`${CLAUDE_PLUGIN_ROOT}`** is the runtime variable resolving to the plugin's root directory. Use it in Claude skill files to reference sibling files.
- Skills reference sub-documents with `> 详见 ${CLAUDE_PLUGIN_ROOT}/docs/xxx.md` — these are loaded on demand, not eagerly.

## Platform-Specific Notes

| Aspect | Claude Code | Codex | Pi |
|--------|------------|-------|----|
| Entry point | SKILL.md (plugin auto-load) | AGENTS.md | `/skill:name` |
| Interaction | AskUserQuestion (structured) | Assume + declare | Plain-text questions |
| Tools | `${CLAUDE_PLUGIN_ROOT}` paths | Relative paths | Package-relative + canonical Claude tree |
| Second model for XV | Another agent CLI (`codex`, `grok`), else sub-agent | Another agent CLI (`claude`, `grok`), else sub-agent | Switch model, else another CLI |

## Recommended Workflow (for users of the plugins)

```
/bootstrap                # Analyze the target project and generate the workflow
    ↓
/run <goal>               # Execute generated nodes (Codex: .codex/commands/run.md; Pi: /skill:run)

/setup refresh            # After a plugin update: new scripts and run engine, same plan (Pi: /skill:setup refresh)
```

Product, implementation, demo, verify, and tune jobs are meta-skill capabilities, not standalone slash commands.

### Which entry for which situation

Every entry below is user-invoked only. Do **not** set `disable-model-invocation` on them: that drops the entry from the model's skill list entirely, and the user wants them listed. Claude plugins ship `hooks/user-only-skills.sh`, a `PreToolUse` gate on the Skill tool that refuses model-side calls to these names; a user-typed `/name` is expanded by the CLI and never reaches the hook. Codex/Pi entries express this boundary in their skill instructions, not a Claude hook. Never start one yourself; if it fits, tell the user the command exists.

| Situation | Entry | Why this one |
|---|---|---|
| A project that must go from product design through implementation to verification (product concept, experience map, art, game design, verify nodes) | `/bootstrap` → `/run` (Pi: `/skill:bootstrap` → `/skill:run`) | The only pipeline with the product-design capabilities and the `.allforai/` data bus; the run itself carries the experience quality gate (体验质量门), and `/product-review` trusts the `docs/experience-review/` record it leaves instead of re-judging it |
| One large engineering goal to finish autonomously, decisions front-loaded, no product-design phase | `/superstorm` | superpowers brainstorming/plans as the design front end; artifacts under `docs/superpowers/` |
| Same goal shape, but design must follow Matt Pocock's official skills (grilling → to-spec → to-tickets → tdd → code-review) | `/grillstorm` | Official skills own design; Grillstorm owns routing, DAG, worktree execution, resume, handoff; artifacts under `docs/grillstorm/` |
| A finished delivery that may be fake-complete; independent evidence wanted | `/cross-exam` (Pi: `/skill:cross-exam`) | Fresh-context probers gather evidence, deterministic report, records only, refuses to run unattended; user-declared journeys walked end-to-end and judged against an oracle |
| A finished product; is it useful and sellable for the jobs the user names | `/product-review` | Product-thinking critique, competitor comparison, advice only; same package as cross-exam, different protocol |
| Code should be simpler while preserving business capabilities | `/keep-code-simple` (Codex: `$keep-code-simple`; Pi: `/skill:keep-code-simple`) | Independent advisory review; investigate first, batch human choices last; never changes source or executes the target project |

`/superstorm` and `/grillstorm` share the execution shape (front-loaded decisions, DAG, concurrent worktrees, supervision, resume); they differ only in the design front end. `/cross-exam` then `/product-review` is the natural order after any of the three: first "is it done", then "is it good".

## Agent skills

### Issue tracker

Issues live in GitHub Issues for `allforai/myskills` via `gh`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default roles: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: root `CONTEXT.md` and `docs/adr/`. See `docs/agents/domain.md`.
