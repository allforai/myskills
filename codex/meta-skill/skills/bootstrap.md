---
name: bootstrap
description: >
  Codex adapter for the canonical meta-skill bootstrap protocol. Use the shared
  bootstrap logic from the Claude meta-skill, but rewrite platform-specific paths
  and generated entrypoints for Codex.
---

# Bootstrap Protocol — Codex Adapter

## Canonical Source

Resolve the canonical meta-skill root in this order:

1. `../../claude/meta-skill/` from the Codex plugin root (source checkout)
2. `./canonical/` from the Codex plugin root (standalone installed snapshot)

Read `<canonical-root>/skills/bootstrap/SKILL.md` in full.

Use that protocol in full, but apply the Codex-specific substitutions below.

## Required Codex Substitutions

### 0. Task Capture Before Generation

Before generating any bootstrap artifacts, capture the user's concrete task goal for this run.

Rules:

- if the invoking message already contains a clear goal, treat that as the bootstrap task goal
- if the goal is missing or too vague, ask one concise plain-text question before generating artifacts
- do not let `flow.py` become the first place where the real task goal appears
- the captured task goal must shape workflow design, specialization detection, and node selection
- write the captured task goal into `.allforai/bootstrap/bootstrap-profile.json`
- use canonical `task_route` and `task_scope` semantics and the requirement contract
  in `<canonical-root>/knowledge/bootstrap-planning.md`; local missing documents
  never trigger full reconstruction, and code inference never confirms intent
- use real recorded user decisions for local requirements and keep unanswered
  choices pending; the Codex assume-and-declare convention cannot supply consent

For product reconstruction and new products, execute the canonical
`knowledge/product-intent-confirmation.md` interactive CLI protocol, including
resume, journal-backed decisions, scope freezing and plan projection. The native
Codex adapter uses the same copied `product_intent.py`; assume-and-declare never
approves intent.
The canonical Step 3.4 node-list confirmation is provisional on Codex too: any node-set
or `hard_blocked_by` change the later audits make is presented as a delta against the
confirmed list in Phase A before the three-lens gate. Assume-and-declare cannot approve
a plan the user never saw. Persist the presented graph and the user's answer in
`.allforai/bootstrap/plan-confirmation.json`, with its decision in the planning journal
`.allforai/bootstrap/plan-confirmation-journal.json` (schema, provenance and append-only
revision rules in the canonical `knowledge/bootstrap-audits.md` Phase A section). Never
write the product decision journal for a plan or run choice. The copied
`validate_bootstrap.py` and `validate_unattended_readiness.py` recompute the delta at
both boundaries, so an unconfirmed node set or dependency edge holds the nodes it
affects until the delta is presented and confirmed.

Canonical A0 (`knowledge/bootstrap-audits.md`) runs its concept pass and its per-node
decision rehearsal (user-visible rules, and the building blocks: engine, frameworks, data
stores, storage, UI style) each in a Codex sub-agent context independent of the planner, and
records them in `decision-coverage.json` provenance. When no sub-agent is available, run
the pass in this context, record `independent: false` with a `disclosure`, and say so to
the user; readiness reports it, never as independent. Assume-and-declare answers none of
the questions rehearsal finds: they go to Phase A like any other decision.

On re-entry, present only the CLI's pending topics, restoring its history,
reasons and explicit exclusions as context. For local requests with legacy
documents, use the canonical `admit` operation for relevant projections and
then local decide/freeze/plan; preserve the old concept and baseline files.
Unsupported legacy approval remains pending, without whole-product questions.
An existing hand-projected `local-requirements.json` without `intent_session_path`
is resumed with `resume`, not re-admitted; a goal-only journal batch (the shape
the `journal` command records) evidences the goal alone, so the CLI presents that
item pending with `legacy_reuse` and one `confirm` recovers the gates in place.

For replication and migration work, task capture must also classify fidelity intent before workflow generation.

Minimum classification fields to record in `.allforai/bootstrap/bootstrap-profile.json` when the project is a reproduction / port / migration:

- `source_platform`: `mobile | desktop | web | mixed | unknown`
- `ui_fidelity_mode`: `none | structural | visual | pixel_like`
- `interaction_fidelity`: `source_native | platform_adapted`
- `design_freedom`: `none | constrained | moderate`

Classification rules:

- if the user asks for `复刻`, `还原`, `faithful`, `像原版`, `高还原`, or similar, do not silently downgrade the request into generic feature parity
- if the source product is primarily mobile, default `source_platform = mobile` unless strong evidence contradicts it
- if the user wants a high-fidelity client rewrite and does not explicitly permit redesign, default:
  - `ui_fidelity_mode = visual`
  - `interaction_fidelity = source_native`
  - `design_freedom = none`
- when fidelity intent is still ambiguous, ask one concise follow-up before generation rather than letting downstream nodes guess
- if the user explicitly names source UI structure, interaction paths, visual hierarchy, or forbids browser-style redesign, preserve that wording in `task_goal` instead of narrowing it to only a playable slice

For high-fidelity replication, bootstrap must also record completion semantics in `.allforai/bootstrap/bootstrap-profile.json`:

- `completion_mode`: `slice_based | goal_based`
- `goal_acceptance_threshold`: `core_flow_only | major_surface_fidelity | full_requested_scope`

Default rules:

- if the user asks for faithful or high-fidelity reproduction, default `completion_mode = goal_based`
- if the user asks for faithful or high-fidelity reproduction, default `goal_acceptance_threshold = major_surface_fidelity`
- do not silently downgrade goal completion to "current slice accepted" unless the user explicitly asks to work slice-by-slice

### 0b. Experience Priority, Direction and Quality Gate

The canonical protocol owns this method in full. Codex differs only in where it reads the
knowledge from and in how it asks, so keep the anchors below when applying the substitutions.

Record `experience_priority` exactly as canonical Step 1.6 defines it:

- `.allforai/bootstrap/bootstrap-profile.json` carries
  `experience_priority` as `{"mode": "consumer | admin | mixed | none", "reason": "<one sentence>"}`
- bootstrap is the sole producer of that field on Codex too; downstream nodes read
  `experience_priority.mode` and never reclassify or rewrite it
- judge by who the product serves, never by the tech stack; `none` only when no end user ever sees
  an interface; `reason` is one sentence
- the `local-change` route may omit the whole field

On a product route (`task_route` is `new-product` or `product-reconstruction`) whose
`experience_priority.mode` is not `none`, always load these, whether or not a goal name matches them:

- `<canonical-root>/knowledge/capabilities/product-concept.md`
- `<canonical-root>/knowledge/consumer-maturity-patterns.md`
- `<canonical-root>/knowledge/journey-emotion-schema.md`
- `<canonical-root>/knowledge/capabilities/app-design.md` when `is_game_project = false`, or
  `<canonical-root>/knowledge/capabilities/game-design.md` when `is_game_project = true`

This loads method, not a fixed node list.

For the `experience-direction` topic, follow
`<canonical-root>/knowledge/product-intent-confirmation.md` through the same copied
`product_intent.py`:

- `propose` two or three written directions with exactly one recommended before the topic is
  discussed; the user chooses between written directions, never from an empty prompt
- present that round as plain text — list each direction and name the recommended one, then wait
  for the user's reply; Codex has no structured choice widget to fall back on
- record the user's own pick with `select`; record `delegate` only where the user said in that
  very turn to decide for them, with that real user turn as the batch `user_reference`
- without a current proposal round both are refused, and
  a round opened in that same turn is not yet a current round: `propose` and then `delegate` in
  one turn confirms a direction the user never saw, so a first round is presented as plain text
  and the turn ends with the topic pending — "decide it for me" said before any round exists is
  answered by opening one, not by closing it
- the Codex assume-and-declare convention cannot produce a `select` or a `delegate`. A
  recommendation, a displayed default and silence are not actions; an unanswered round stays a
  proposal and the topic stays pending
- a delegated direction is marked `auto_decided` and is disclosed back to the user at run
  completion through `product_intent.py . --delegations`

Plan the experience quality gate as canonical `<canonical-root>/knowledge/bootstrap-planning.md`
requires:

- on non-game product routes whose `experience_priority.mode` is `consumer` or `mixed`, plan two
  critique nodes — one at `stage: "design"` once the design specs are complete and before any UI
  implementation node, one at `stage: "runtime"` after the last UI/product-verify/visual QA
- closure and acceptance nodes are `hard_blocked_by` the runtime critique, and a non-empty
  must-fix list means that critique has not passed
- each critique node sits inside its own declared loop in
  `unattended-run-readiness-spec.json.required_repair_loops`; an exhausted attempt budget follows
  Run Policy and asks nothing during the run
- a repair node's write authority has two sources: while its loop is open it may change the exit
  artifacts and required documents of the nodes its QA node depends on (only files a QA finding
  requires changed, republishing each node it changed); a repair that must change project source
  also declares `parallel_write_scopes` over that source
- the three shared gates (bootstrap, decision inputs, unattended readiness) must pass before the
  generated workflow is presented as executable, and they refuse a workflow whose experience gate
  is missing or mis-wired
- where `experience_priority.mode` is `none` there is no gate to plan and no direction to confirm:
  the run excludes `gap-experience-direction` and states `not_applicable.experience`, both with the
  reason that nobody looks at this product, rather than leaving that gap question dangling; the
  `not_applicable` key is legal only at that mode

### 1. Plugin Root Resolution

Whenever the canonical protocol uses its Claude-specific plugin-root placeholder, resolve
semantic assets relative to `<canonical-root>`. Use Codex-local runtime assets where this
adapter explicitly substitutes them.

Examples:

- `<canonical-root>/knowledge/...` and `<canonical-root>/skills/...` for canonical text
- `./scripts/...` for Codex-local runtime helpers

### 2. Generated Run Entry

When the canonical protocol says:

- read the orchestrator template from `knowledge/orchestrator-template.md`
- write `.claude/commands/run.md`

For Codex, do this instead:

<!-- clause:run-entry-rendered@deabda51 -->
- read `../knowledge/orchestrator-template.md` as the Codex-native generation template
- write the generated run entry to `.codex/commands/run.md` in the target project by rendering
  it with this adapter's `scripts/orchestrator/render_run_entry.py <that template> .codex/commands/run.md`
  (run in the target project) — never re-type it: the entry is the template body byte for byte,
  whose snippets and shared rules are tested in myskills, and a hand-typed copy loses that

### 3. Canonical Bootstrap Graph

For Codex generation:

- write `.allforai/bootstrap/workflow.json`
- validate against `workflow.json`
- `state-machine.json` is a retired format; if a target project still has one and no `workflow.json`, regenerate — the validator refuses it (`retired_bootstrap_format`)

### 4. Project-Local Runtime Copies

The generated workflow must still copy project-local helper assets into the target project:

- `.allforai/bootstrap/scripts/*`
- `.allforai/bootstrap/protocols/*`

Those copied assets must reference only project-local paths at run time.
When product inference is emitted, include a project-local `check_product_summary.py` validator in `.allforai/bootstrap/scripts/`.

Install the project-local runtime — the orchestrator helpers, the protocols, `.allforai/codex/flow.py`
and the run entry — with the installer. It owns the list of files, so nothing is copied by hand:

```bash
python3 <codex-root>/scripts/orchestrator/runtime_install.py install --host codex \
  --host-root <codex-root> --canonical-root <canonical-root> .
```

`<codex-root>` is this adapter's root (the folder holding `AGENTS.md`, `scripts/` and `knowledge/`).
This command replaces canonical Step 6.2: never run the installer as the canonical text writes it,
with `--host claude`. That would put Claude's run entry and engine into a Codex project and record the
install as Claude's.
Its receipt must say `"status": "installed"`; on a refusal, stop and report the reason. It also
writes `.allforai/bootstrap/runtime-install.json` (the adapter version, the plan contract and a
hash per file), which is how the run and `setup refresh` later know what the project is running.

`check_product_summary.py` is not in the installer's list: copy it only when product inference is emitted.

Preserve existing `repair-authorizations.json` and `safety-quarantine.json`
during re-bootstrap. Regenerating a plan does not authorize clearing a safety
halt, resetting repair consumption, or replaying an uncertain dispatch.

The installer puts the canonical `knowledge/input-freshness.md` in
`.allforai/bootstrap/protocols/`. Follow it on every bootstrap/resume, including
unchanged product intent: declare each scoped node's `source_inputs` (project-relative
product source files, directories or globs the node reads to produce its own work, never the
source a node depending on it writes later; explicit `[]` only when no product source is
relevant), `parallel_write_scopes` on every node that writes product source,
plus consumed `input_dependencies` and `required_documents`, each mapped in
`document_verification` to a project-specific argv that executes the document's stated facts
against the current source (never existence or a status field), observe
before generating documents, publish verified contract observations, then consume
reconciliation and readiness. The shared gates refuse a scoped node that omits or
malforms these declarations (`missing_document_verification` for an unchecked document);
freshness is never opt-in, and evidence publication runs every document check so a code-only
acceptance cannot complete a delivery whose facts are outdated. A design, spec or concept node
that names the implementation tree it governs (`mobile/**`, `src/**`) inverts the graph — delivering
that implementation stales the frozen design it was built from and the delivery can never publish —
so `validate_bootstrap.py` reports `inverted_source_inputs` when a node's `source_inputs` intersect
the declared write scope of a node depending on it; an audit of pre-existing code belongs to the node
that performed it, pinned to what it read. The declared write scope is the only thing that exempts a
path from invalidating upstream planners; an undeclared one exempts nothing. Use the same evidence publication CLI after actual
verification; preserve journal authority and unrelated valid work. Invalidated items name a `diff` and
`repair_owner`: resolve `interactive-bootstrap` items here (answer the pending decision, or refreeze and
replan the recorded change) and leave node-owned items for the run to repair and republish.

At the same boundary, send `{"operation":"external-changes"}` to `evidence_freshness.py` before asking the user
anything: drift becomes a question only after its recorded acceptance has been re-run
(`knowledge/input-freshness.md` § Source changed outside the delivery
flow). A change that still passes is an implementation fact — resynchronize its documents
and republish. One that fails, or changed source no node declares, is a conflict the user
decides (`accept` / `reject` / `defer` through `product_intent.py`'s `external-change`
operation, with their words) — never a new requirement, never an interview wider than the
deliveries the change reaches.

The installer also puts `check_decision_inputs.py` in the same project-local scripts
directory. It imports the same scope owner there.
Run all three shared gates (bootstrap, decision inputs, unattended readiness)
against the generated project before presenting it as executable.

Codex-only runtime helpers must not be mixed into the shared bootstrap tree.

Write Codex-only execution helpers under:

- `.allforai/codex/*`

Example:

- `.allforai/codex/flow.py` for a Codex non-stop outer driver

Artifact placement rule:

- required node completion artifacts must live under `.allforai/bootstrap/`
- prefer `.allforai/bootstrap/records/` for node run records and `.allforai/bootstrap/artifacts/` for generated execution outputs
- `docs/bootstrap/` is a project documentation surface, not the canonical workflow completion surface
- generated workflows may update `docs/bootstrap/` as an optional mirror or long-lived project document, but `docs/bootstrap/*` must not be the only `exit_artifacts` used to decide node completion
- if a repository already contains `docs/bootstrap/*`, treat those files as evidence inputs unless the node also emits a fresh `.allforai/bootstrap/*` completion artifact for the current run

Goal-completion rule:

- for `completion_mode = goal_based`, bootstrap must generate workflow logic that distinguishes node completion from user-goal completion
- the workflow may mark a node or a slice complete while still requiring follow-on slices
- acceptance artifacts must explicitly say whether the overall user goal is done or whether another slice is required

Generation rule:

- `.allforai/codex/flow.py` is `../knowledge/flow-template.py`, installed byte for byte by `runtime_install.py` (above); never re-type or edit it
- the generated file must use the bounded execution policy in `../knowledge/flow-template.py`: nodes inherit the host session's permissions by default, configurable finite timeouts; see `../execution-playbook.md`
- it should work with zero arguments by default
- it may accept legacy positional arguments `<goal> <max_iterations>` for compatibility, but must not require them
- when no goal argument is provided, it should default to the captured bootstrap task goal from `.allforai/bootstrap/bootstrap-profile.json`
- it must treat `workflow.json` plus `transition_log` as the runtime source of truth
- after 3 consecutive failures on the same node, it must stop retries, run diagnosis, and record `diagnosis_history`
- after 5 consecutive transitions with no new artifacts, it must stop instead of looping forever

### 5. User Invocation Text

When the canonical protocol tells the user to run `/run [goal]`, adapt the instruction to:

- use the generated Codex run entry at `.codex/commands/run.md`
- invoke it through Codex's command mechanism in the target project
- prefer keeping the main task goal fixed at bootstrap time instead of introducing it only during run time

<!-- clause:user-steps-cross-exam-kept@918988ee -->
The canonical user steps after the pipeline (`knowledge/bootstrap-planning.md` §After the
pipeline, ADR-0008) apply unchanged: `workflow.json.user_steps` is
`["/cross-exam", "/product-review"]` on every workflow the suppress rules do not exempt
(CLI and library-sdk drop only `/product-review` — `["/cross-exam"]`, with the reason
in the summary; `/cross-exam` is never dropped). On Codex the user invokes
them as the `cross-exam` and `product-review` skills from `~/.codex/skills/cross-exam`;
print them under that name in the Step 3.4 and 6.4 summaries, in that order, and point at
CLAUDE.md's "Which entry for which situation" table for the reason. They are never nodes:
the copied `validate_unattended_readiness.py` refuses a node named after either
(`verdict_entry_planned_as_node`), and `flow.py` never dispatches them.

### 6. Research-First Specialization

Codex bootstrap should prefer:

1. research from the real project
2. LLM synthesis from evidence
3. hard minimum responsibility packs only for high-risk domains

Do not overfit bootstrap into a library of rigid templates.

When uncertainty can be reduced by reading the real codebase, upstream `.allforai/` artifacts,
or user-supplied references, prefer that over generic assumptions.

### 7. High-Risk Domain Specialization Hook

For domains where generic planning often misses hidden complexity:

- read `../knowledge/high-risk-specialization.md`
- detect whether any high-risk specialization applies
- if yes, inject the corresponding minimum responsibility floor

Rules:

- the floor defines responsibilities, not fixed node names
- research and LLM synthesis still determine the final workflow shape
- once a high-risk domain is confirmed, the required responsibilities may not be omitted

### 7b. Replication / Migration Specialization

For projects whose primary goal is to reproduce or port an existing system:

- read `../knowledge/replication-specialization.md`
- detect whether the project is actually a replication / migration workflow
- if yes, inject the replication responsibility floor during workflow planning

Important:

- do not let the workflow collapse into a long chain of planning-only nodes
- after the rewrite boundary is clear, prefer direct parity and implementation nodes
- if one runtime is explicitly stable, do not make rewriting it the center of the workflow
- if a legacy evidence source exists, make the source-to-target parity relationship explicit
- if `source_platform = mobile` and `ui_fidelity_mode != none`, do not collapse UI fidelity into a generic browser-native or desktop-native overlay task
- if `design_freedom = none`, generated UI nodes must treat source UI evidence as the baseline and must not reinterpret the information architecture as a fresh product design exercise
- node count and node names remain LLM-designed, but the required responsibilities may not be merged away into a single generic runtime-parity node when fidelity is a core user constraint
- if `completion_mode = goal_based`, do not end the workflow after a single accepted slice when major user-facing fidelity surfaces still remain below the requested threshold

### 8. IM / Realtime Messaging Specialization

For Telegram / WhatsApp / Discord / secure-messaging style products:

- read `../knowledge/im-specialization.md`
- classify whether the product is truly `im_realtime`
- if yes, inject the mandatory IM responsibility pack at workflow-planning time

Important:

- the mandatory pack defines logical responsibilities, not rigid node names
- LLM may merge or split nodes
- LLM may not omit realtime / sync / state / moderation / media verification responsibilities once `im_realtime` is confirmed

### 9. Reverse Product Inference

Only when the selected task needs product inference: for reconstruction use the
relevant product evidence; for a local change restrict inference to its affected
scope, and omit a whole-product summary when it does not help that task.
New-product work starts from user intent without a reconstruction phase.
When relevant repository evidence exists:

- read `../knowledge/product-inference.md`
- synthesize an evidence-backed product picture from real code, protocols, UI/page names, configs, and runtime modules
- write `.allforai/bootstrap/product-summary.json`

Rules:

- this is supporting evidence when needed by the selected scope, never approval
- prefer generating `product-summary.json` during bootstrap itself when the evidence is already obvious from repository docs and current artifacts
- do not spend a mainline workflow node on product inference if it does not unblock the next implementation or verification decision
- it should describe user-facing systems, not just tech stacks
- if confidence is low, emit open questions instead of pretending certainty
- in fidelity-oriented replication projects with strong existing parity docs, product inference is supporting context, not a primary execution milestone

### 10. Phase 1 Structured Node-Specs

During the first `spec/design/task` migration phase, keep `node-specs/*.md` as the runtime contract,
but standardize each generated node-spec around these sections:

- `## Spec`
- `## Design`
- `## Task`

Rules:

- `## Spec` defines goal, evidence scope, exit artifacts, and acceptance constraints
- `## Design` records current approach, tradeoffs, and open risks
- `## Task` defines the immediate executable work
- YAML frontmatter with `node_id:` remains required; mirror scoped requirement fields from the canonical contract
- generated run continues to read `node-specs/*.md` first during this phase

For UI-related replication nodes, `## Spec` must additionally include:

- source UI evidence paths or surfaces
- source platform assumptions
- explicit fidelity constraints
- forbidden redesigns
- acceptance by comparison, not just by feature existence

For replication workflows where `source_platform = mobile` and `ui_fidelity_mode != none`, the generated node-spec set as a whole must preserve three distinct responsibilities:

1. source UI evidence capture or refresh
2. source-led UI fidelity implementation
3. UI fidelity verification

These responsibilities may be merged only when the resulting node-spec still contains explicit acceptance criteria and task steps for all three. They may not disappear into a generic runtime-validation or gameplay-port node.

When the repository already contains current parity reports, validation docs, or acceptance artifacts that describe the present state with enough fidelity:

- do not generate extra baseline-preservation nodes whose only purpose is to restate or re-freeze the current state
- instead, treat those existing artifacts as evidence inputs for the next repair, implementation, verification, or acceptance nodes
- only emit a dedicated baseline-refresh node if the existing artifacts are clearly stale, contradictory, or missing the information needed to execute the next slice safely

For all generated workflows:

- every node must have at least one required completion artifact under `.allforai/bootstrap/`
- if a node also updates `docs/bootstrap/*`, list those as secondary outputs in the node-spec body, not as the only completion contract
- avoid reusing pre-existing project docs as the sole completion signal for a new workflow run

For goal-based replication workflows:

- include an acceptance node that evaluates overall goal completion, not only the current slice
- if that acceptance node finds high-priority fidelity gaps above the requested threshold, the workflow must continue with another repair or fidelity slice rather than terminating as fully done
- acceptance nodes may summarize a completed slice, but they must also state whether the user goal remains open

For UI-related replication nodes, `## Task` must require this order:

1. capture or read source UI evidence
2. compare source structure and interactions against the target
3. implement the selected fidelity slice
4. record residual deviations explicitly

Recommended shape:

```md
---
node_id: <node-id>
---

# Node

## Spec

- goal
- evidence inputs
- exit artifacts
- acceptance / invariants

## Design

- approach
- alternatives or tradeoffs
- open risks

## Task

- immediate actions
- concrete file or surface targets
- local verification
- completion signal
```

## Validation Requirements

After generation, verify all of the following:

- `.allforai/bootstrap/bootstrap-profile.json` exists
- `.allforai/bootstrap/workflow.json` exists
- `.allforai/bootstrap/node-specs/*.md` exist
- `.codex/commands/run.md` exists and `render_run_entry.py <template> .codex/commands/run.md --check` passes (re-render on a difference, never hand-edit)
- project-local helper copies exist under `.allforai/bootstrap/`
- `.allforai/codex/flow.py` exists for Codex targets
- every node in `workflow.json` has at least one `exit_artifact` rooted under `.allforai/bootstrap/`

Also verify the bootstrap profile captures the task intent:

- `.allforai/bootstrap/bootstrap-profile.json` contains a non-empty task goal field
- the workflow node goals are consistent with that captured task goal
- replication workflows record fidelity intent fields when source reproduction is the main objective
- high-fidelity reproduction workflows do not narrow the task goal from source-faithful reproduction into only "playable", "usable", or "browser-native" language unless the user explicitly requested that tradeoff
- high-fidelity reproduction workflows record `completion_mode = goal_based` unless the user explicitly chose slice-based execution

For Phase 1 structured node-spec migration, also verify:

- each non-trivial node-spec includes `## Spec`
- each non-trivial node-spec includes `## Design`
- each non-trivial node-spec includes `## Task`

When scoped product inference is emitted, also verify:

- `.allforai/bootstrap/product-summary.json` exists
- `.allforai/bootstrap/scripts/check_product_summary.py` exists
- it contains at least 3 evidence entries
- it includes at least one user-facing system or product classification

For `im_realtime` workflows, also verify:

- at least one realtime infrastructure responsibility exists
- at least one sync responsibility exists
- at least one message-state responsibility exists
- at least one IM-specific verification responsibility exists

For any future high-risk domain hook, also verify:

- if `source_platform = mobile` and `ui_fidelity_mode != none`, the workflow contains explicit UI evidence capture or UI fidelity verification responsibilities
- if `design_freedom = none`, no UI implementation node is framed as open-ended redesign, browser-native reinterpretation, or desktop-first adaptation
- if `source_platform = mobile` and `ui_fidelity_mode != none`, UI evidence, UI implementation, and UI verification responsibilities all exist as distinct obligations even if the LLM chooses different node counts or names

- the domain's minimum responsibility floor exists in the generated workflow

For replication / migration workflows, also verify:

- at least one node locks the rewrite boundary and evidence source
- at least one node maps legacy evidence to target surfaces
- at least one implementation-oriented parity node exists
- at least one runtime or behavioral port node exists
- at least one local runnable validation node exists
- the workflow is not composed entirely of planning / audit nodes
- if parity reports and validation artifacts already exist, the workflow does not spend multiple early nodes merely preserving baseline documents before entering the next repair or fidelity slice
- `docs/bootstrap/*` files may appear as evidence inputs or optional mirrored outputs, but they are not the sole node completion artifacts
- if `completion_mode = goal_based`, acceptance logic cannot mark the workflow fully done while major requested fidelity surfaces still remain explicitly open
