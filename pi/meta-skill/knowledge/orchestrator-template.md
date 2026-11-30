# Orchestrator Template (Pi)

> Template for generating `.pi/skills/run/SKILL.md` inside target projects.
> Bootstrap reads this template and writes a project-local Pi run skill.
> Pi keeps a markdown loop in that generated skill. It does not invoke the
> Claude Workflow JS engine or Codex `flow.py`. Shared contracts stay on
> `workflow.json` and the copied `scripts/orchestrator` helpers.

## Template: SKILL.md

Below is the Pi-native content that bootstrap should render into `.pi/skills/run/SKILL.md`.

~~~markdown
---
name: run
description: Execute the generated myskills workflow toward a natural-language goal. User-invoked only via /skill:run after bootstrap; never invoke it yourself.
---

# Run — Workflow Orchestrator

User goal: the argument appended as `User: <args>` after `/skill:run`. If that line is missing or empty, reuse the task goal captured during `bootstrap` from `.allforai/bootstrap/bootstrap-profile.json`.

## Ground Truth

Read `.allforai/bootstrap/workflow.json` at every iteration.
Trust project-local artifacts over conversation history.
If `.allforai/bootstrap/product-summary.json` exists, treat it as provisional inference;
recorded user decision_inputs remain the product authority.

Treat `.allforai/bootstrap/*` artifacts as the canonical completion surface for workflow nodes.
Every scoped node declares `source_inputs` (the project-relative product source it reads to produce
its own work, never what a node depending on it writes later; explicit `[]` only when none applies),
and every node that writes product source declares `parallel_write_scopes` — the only declaration that
keeps a delivery from invalidating the planners upstream of it. Both follow
`.allforai/bootstrap/protocols/input-freshness.md`. Readiness reports
`missing_source_inputs` / `invalid_source_inputs` as blockers, planning refuses `source_inputs` that
reach into the declared write scope of a node depending on them (`inverted_source_inputs`), and the
artifact gate withholds completion for such nodes; return them to `bootstrap` instead of declaring
inside the run.
Retained legacy nodes without provenance are warning-only when dependency declarations
and recorded freshness state are valid. Malformed declarations or unreadable state block
even retained nodes because their dependency impact cannot be established.
Project docs under `docs/bootstrap/` may be updated, but they should not be the only completion signal for a node.

## Runtime Version Notice

<!-- clause:run-runtime-version-notice@84c6dbbd -->
First, before the preflight, ask the project's copied runtime which version it is:

<!-- snippet:runtime-status -->
```bash
python3 .allforai/bootstrap/scripts/runtime_install.py status .
```

This is advice, never a gate: it does not block, delay or ask, and a missing script or any
error here is ignored. When the JSON it prints carries a non-null `notice`, show it to the
user at once and repeat it verbatim in whichever report ends this run — including the
report of a run the preflight stops, where it also names the remedy for a blocker a newer
version already fixes. List `modified` copies (files changed by hand since they were
installed) the same way. Never edit a copied helper by hand.

## Preflight Gate

Before executing any workflow node:

<!-- snippet:preflight-readiness -->
```bash
python3 .allforai/bootstrap/scripts/record_run_event.py . --event run_started --status started --message "pi run skill invoked"
python3 .allforai/bootstrap/scripts/validate_unattended_readiness.py . --write-report
```

<!-- clause:run-preflight-readiness@b7f3faa3 -->
If the readiness command exits non-zero or `.allforai/bootstrap/unattended-run-readiness.json` has `status != "ready"`, stop immediately. Do not start partial execution and do not silently weaken validation. Report the blockers from `.allforai/bootstrap/unattended-run-readiness.md`.
Missing scripts, missing/invalid readiness reports, and failed expanders also block execution.
Before stopping, record `preflight_blocked` with `record_run_event.py`, then run `summarize_run_log.py --write-report`.

Then record the repair-ledger origin, still before the first node — this is the only moment `initialize` can prove zero spend, because it refuses a workflow that already shows execution:

<!-- snippet:repair-ledger-initialize -->
```bash
printf '{"operation":"initialize","run_id":"%s"}' "$(cat .allforai/bootstrap/run-id)" \
  | python3 .allforai/bootstrap/scripts/repair_authorization.py .
```

<!-- clause:run-repair-ledger-origin@dac30f1c -->
A `replayed: true` answer on a resumed run is the same statement, not a reset. If the step was skipped and the workflow already ran nodes but never dispatched a declared repair node, recover with `adopt_history` and evidence `{"source_path": ".allforai/bootstrap/workflow.json", "source_digest": "<sha256>", "absence_of": "repair_history", "complete": true}`; the helper verifies the absence against the transition log. If declared repair nodes did run, the same `adopt_history` takes `{"reconstruct_from": "transition_log", "complete": true}` and rebuilds one settled attempt per repair transition, bounded by the declared loops. Any other history stays blocked until reconstructed.

## Model tiers (the one question before the first node)

<!-- clause:run-model-tiers@c0f6c32f -->
Every step runs on a tier, never on a model a skill names: `strong` for work that decides
or judges, `standard` for building to a settled spec, `light` for running a command and
reporting what it printed or writing a record. A node runs on the `model_tier` bootstrap
declared for it, `strong` when it declares none; the node gate, reviews, diagnosis and
repair are `strong` whatever the node declares (ADR-0021).

Which model runs a tier is set in `.allforai/bootstrap/model-tiers.json`:

```json
{"profile": "223", "claude": {"1": "<name>", "2": "<name>", "3": "<name>"}}
```

- **Levels are the run's choice, per host.** When the file has no entry for this host
  (`claude`, `codex` or `pi`), look at the models this host can run now and choose
  three yourself, `1` the cheapest that can still run a command and report it faithfully,
  `3` the strongest available (never weaker than the session model), `2` between them;
  write them under this host's key without asking.
- **The profile is the user's choice, for every host.** Its three digits give the level
  for light, standard and strong work in that order, never decreasing: `123` spends least,
  `223` keeps light work off the cheapest level, `222` runs everything on the middle level,
  `333` runs everything on the strongest. When the file has no `profile`, recommend one
  with a reason and ask the user once — this is the only question a run asks (ADR-0021
  narrows ADR-0018). When nobody can answer, record the recommendation.
- A step runs on `levels[profile[position of its tier]]`; a level with no name runs on the
  session model. List the profile and this host's levels at completion, marking whichever
  the run chose. An existing value is used as it is: the user edits the file to change
  it, or deletes the `profile` or this host's entry to have the next run ask or choose
  again. Never write a model name into a skill or a template.

## Run Policy — recorded, never asked

Apart from the model-tier profile above, the run asks nothing, before the first node or after it; questions belong to
bootstrap (ADR-0018). Run `python3 .allforai/bootstrap/scripts/product_intent.py . --run-policy`
before the first node and use the `run_policy_ready` policy it returns. With no usable
policy on record the script records the defaults itself — repeated failure `continue`,
needs_iteration (the concept-acceptance coverage gate names behaviour mappings without
evidence) `halt_with_report`, safety warning `continue` — marked `chosen_by: default`
and disclosed at completion. A user who wants another choice states it outside the run;
persist it as JSON `{operation: "run-policy", answers: {...}, user_reference}` through
that CLI. The markdown loop consume it; execution never opens an interview.
Continue/accept cannot confirm product intent.

### Dynamic preflight reconciliation

Before every execution wave, run every idempotent expander declared by `workflow.json.expanders`, including `expand_game_2d_production.py` when that script was copied. An expander may add or repair nodes after an upstream node creates a trigger artifact. Re-read the changed DAG and rerun `validate_unattended_readiness.py`; do not execute newly exposed work when readiness is not `ready`.


## Pi Dispatch

<!-- clause:run-freshness-publish@79fab02b -->
The main session is the orchestrator. It owns `workflow.json`, `transition_log`,
`check_artifacts.py`, `repair_authorization.py`, `run_safety.py`, readiness
re-runs, and the final report. Node workers return observations, the files they were asked to produce, and
`acceptance_argv` — the JSON argv of the command that accepts their work and exits
non-zero when it is not accepted (the node's acceptance check, or its exit artifacts'
`validation_commands`; a no-op is not acceptance). They do not record completion,
publish freshness or edit the ledger.

- Skill discovery is not subagent capability. Use only already-loaded tools.
  Do not install extensions or start another harness.
- If `subagent` exists, first `subagent({action:"list", capabilities:true})`.
  Use only executable, non-disabled native Pi agents. Do not use external CLI
  runners (`codex-exec`, `claude-code`, `cursor-agent`): they start another
  harness and another model, not this session's, and they are not managed by
  this host. `runner.available === true` only means the command is on PATH; it
  is neither a use case nor login/launch proof.
- Independent pending nodes may run in **one** top-level `subagent` call with
  `workflowScript`, `async:true`, explicit `cwd`, and `runs.all` when their
  write sets are disjoint: exit artifacts do not overlap, and their declared
  `parallel_write_scopes` do not overlap each other or another lane's exit
  artifacts. That one predicate decides; a shared cwd is fine when it holds.
  Sequence the rest with `runs.run`. Honor `globalConcurrencyLimit`.
  `runs.all` returns an ordered array, not a key map.
- Prefer worktree isolation when the tool provides it. In the shared project
  cwd, two lanes whose write sets overlap — or a lane whose writes are
  undeclared — are the "two writers in one cwd" case: run them one at a time.
- Give every lane a deadline sized to its node. pi-subagents falls back to a
  30-minute `timeoutMs` for a single-agent run, and an implement or verify node
  that installs, builds and tests routinely needs more: set `timeoutMs` (alias
  `maxRuntimeMs`) on the `subagent` request or on each `runs.run` / `runs.all`
  item — 90 minutes is a sane floor for implement nodes, 45 for verify — and add
  `checkpointBeforeDeadlineMs` so a lane that runs out checkpoints its work
  instead of losing it. A lane that still expires is a failed transition to
  diagnose (usually: split the node), never a semantic verdict on the delivery.
- A child runs on the `pi` level that the profile in `model-tiers.json` gives its step's
  tier (§ Model tiers), passed as that child's `provider/id`; a tier with no name keeps the
  current session model. Do not start an external CLI to change models. Thinking level
  stays available for finer cost control (`off/minimal/low/medium/high/xhigh/max`) within
  host/user limits. Record the effective model and level from host metadata or receipts;
  write unknown when the host does not expose them, and never claim a cross-model check
  that did not happen.
- No usable child: execute the node in this session and disclose
  non-independent execution. After a dispatch has started, infrastructure
  failure stops that path; record the exact error and run/cwd/ref/workspace
  state. Retry only with the same protocol. Do not switch to `pi -ne`, another
  CLI, or a foreground fallback.
- Asynchronous runs have native completion notices: continue independent
  orchestrator work or return control; merge when notified. Do not poll,
  sleep, or call `bg_wait` only to wait.
- A worker writes only what its node owns: exit artifacts, required documents and the
  files its declared `parallel_write_scopes` cover. It never creates, edits or deletes
  any other file another node produces, with one exception: the declared repair node of
  a loop whose QA node has failed may also change an exit artifact or required document
  of a node that QA node is `hard_blocked_by`, directly or transitively — only a file a
  QA finding requires changed, and never a decision input. Changing such a file stales
  the evidence of the node that produced it, and a stale producer withholds the QA rerun
  and the repair alike: before the worker finishes, each node whose file it changed must
  have valid evidence again (observe it, run its own declared validation commands,
  publish it); a validation that fails on the change means the change is wrong. Outside
  that exception a defect in another node's file fails the worker's node only when it keeps that node from
  meeting its own acceptance — the file is what the node judges, or an input it cannot work from: it is then
  returned as a finding naming the producing node, and the orchestrator records a failed transition with that
  node as repair owner. A defect that leaves the node's own acceptance met — a typo, a wording or style slip,
  something the worker merely noticed — is not a failure: the worker finishes and returns it as a warning
  `defect in <producing node>: <file> — <what is wrong>`, which the orchestrator records in
  `.allforai/bootstrap/run-warnings.json` and the run later sends back to that node
  (§ Reported defects go back to their owner). A file
  another node produces is an input only along a declared dependency: when `read`
  answers `unpublished_producer` (a leftover or unfinished work) or
  `producer_outside_graph` (a node the plan does not order before this one) it is not
  consumed, and a worker that cannot finish without it returns the missing dependency
  as a finding.
- Nobody interviews the user during a run — not a worker, not the main session. A
  user-visible choice a worker's node owns and nothing settles is taken by the worker on
  its recommendation and written to `.allforai/bootstrap/run-decisions/<node_id>.json`
  (`defensive-patterns.md` Pattern I); the main session lists it at completion.

## Core Loop

每轮：
1. Read `.allforai/bootstrap/workflow.json`
2. Run `python3 .allforai/bootstrap/scripts/check_artifacts.py .allforai/bootstrap/workflow.json --json`
3. Review which nodes are done and which are pending
4. Decide the next node:
   - prefer nodes whose `hard_blocked_by` nodes are complete
   - prefer nodes whose upstream artifacts already exist
   - parallelize only when write sets are disjoint (the predicate in Pi Dispatch)
   - skip a node only when the same independent artifact gate passes on current project state
   - re-run a failed node only after addressing the cause
   - a failed QA node with a declared repair loop routes to that repair node first
     (see Declared cross-node repair loop below), then re-runs
5. Read `.allforai/bootstrap/node-specs/<node-id>.md`
6. Send `{"operation":"begin-wave","node_ids":[...]}` to `evidence_freshness.py .` for the
   nodes about to run, then dispatch execution using that node-spec as the task contract
   (see Pi Dispatch). After recording each node's transition in step 9 or 10, send
   `end-wave` with its id.
7. When the node reports success, publish its freshness — contract, then evidence —
   with the `acceptance_argv` the worker returned (Pi Dispatch). The helper runs that
   command itself, so the worker's check is rerun, not reported — but it is still the
   check the worker chose. The independent verification is the artifact gate in step 8,
   which applies the completion checks `workflow.json` declares. A worker that returned
   no `acceptance_argv` has not finished:
   record a failed transition. `check_artifacts.py --json` cannot serve as the argv:
   it always exits 0 and carries its verdict in the JSON.
   Write the returned `acceptance_argv` JSON verbatim with the file-write tool — not
   through the shell, whose quoting rewrites it — to a file outside the project (for
   example under `$TMPDIR`), and put that path in place of `<acceptance_argv_file>`.

   <!-- snippet:freshness-publish -->
   ```bash
   (
     set -o pipefail
     acceptance=$(cat '<acceptance_argv_file>') || exit 1
     for kind in contract evidence; do
       token=$(printf '{"operation":"observe","node_id":"%s","kind":"%s"}' '<node_id>' "$kind" \
         | python3 .allforai/bootstrap/scripts/evidence_freshness.py . \
         | python3 -c 'import json,sys; print(json.load(sys.stdin)["observation"])') || exit 1
       printf '{"operation":"publish","observation":"%s","verification_command":%s}' "$token" "$acceptance" \
         | python3 .allforai/bootstrap/scripts/evidence_freshness.py . \
         | python3 -c 'import json,sys; r=json.load(sys.stdin); print(json.dumps(r)); sys.exit(r.get("status") != "valid")' \
         || exit 1
     done
   )
   ```

   A non-zero exit — any `status` other than `valid` — is a failed transition, not
   something to record around.
8. Then independently run the artifact gate, which reads the freshness just published:
   `python3 .allforai/bootstrap/scripts/check_artifacts.py .allforai/bootstrap/workflow.json --node <node_id> --json`
   Non-empty production gaps, blocking status values, or `all_exist != true` cannot be recorded as complete.
   Missing checker, nonzero exit, empty/invalid JSON, mismatched node identity or non-boolean success are failures, never implicit passes. Final bootstrap validation must also succeed before reporting the workflow complete.
9. On success: record a completed transition with `record_transition.py` (see Recording Transitions)
10. On failure: record a failed transition the same way, then read `.allforai/bootstrap/protocols/diagnosis.md`
11. Repeat

## Declared cross-node repair loop

A QA node whose finding belongs to another node cannot repair itself, and a failed node
never completes, so a repair successor wired only through `hard_blocked_by` would be
unreachable exactly when it is needed. The route is the declared one:
`.allforai/bootstrap/unattended-run-readiness-spec.json.required_repair_loops` —
`{scope, qa_node_ids, repair_node_id, closure_node_ids, max_attempts}`.
`validate_unattended_readiness.py` checks that shape before the run: every QA, repair and
closure node exists, the repair node is `hard_blocked_by` each QA node, each closure node
is `hard_blocked_by` the repair node, and a declared `max_attempts` is a positive integer.
It does not check that the declared repair can actually fix the finding. This loop applies it:

- A QA node that failed **with its own current report published and readable** routes to
  its declared `repair_node_id`, for at most `max_attempts` attempts **of its own**. The
  budget is per QA node, so one repair node serving several QA nodes owes each of them a
  full budget; attempts spent on one are never charged to a sibling. A QA node that never
  ran, published nothing, or whose report cannot be read has no verdict to repair against:
  re-run it instead.
- "Current" is bound to the run being judged and to the inputs it judged, and existence
  plus parseability is proof of neither. Three things must hold together:
  - **A failed attempt on record.** This node's latest `transition_log` entry is `failed`,
    and the report was written no earlier than that entry's `started_at`. A node that never
    ran, or whose latest attempt completed, has no failure to repair.
  - **That attempt produced the report.** The driver records `qa_evidence` on every failed
    transition of a declared QA node: `produced`, the exit artifacts written while the
    attempt ran, each with its digest, and `binding`, the identity of the input snapshot
    the node was observed against. The route needs a non-empty `produced` whose digests
    still match what is on disk. An artifact counts as produced when its **content** changed
    between the two measurements the driver took around the attempt. A write time is not
    proof of execution: `touch` moves it without any report being generated, so it never
    admits anything on its own. A leftover report therefore cannot open a repair however
    recently it was touched, and a report edited after the attempt that wrote it no longer
    matches its digest.

    Only the driver writes this. It also keeps its own entry as the node's latest
    transition, dropping any the worker appended behind it: the process being judged does
    not get to file the evidence. A transition with no `qa_evidence` — an older log, or one
    written by something else — carries no proof and does not qualify.

    One case cannot be decided from outside: content that did not change while something
    did write the file. A node that re-ran and reached the same verdict looks exactly like a
    file nobody produced. The driver guesses neither way — it records `ambiguous` on the
    transition and says so in the error line, the repair route stays shut, and repeated
    failure is diagnosed. **A QA node that can repeat a verdict must say which attempt
    reached it**: put a run or attempt identifier in the report, so the same finding twice is
    two distinct verdicts and nothing has to be inferred from a timestamp.
  - **Inputs still current.** The recorded freshness state — the same one the independent
    artifact gate reads, through `check_artifacts.py --json`'s `freshness` — reports
    `readiness_status: valid` for the node. That field, not `status`, is the test: `status`
    tracks published *evidence*, which a failing QA node has none of and can never produce,
    so requiring it would refuse every repair the loop exists for. `readiness_status` is the
    contract-level answer — the node's most recent binding, contract preferred over older
    evidence, still matches its inputs, with no undecided external change. So a node that
    once delivered and published passing evidence, whose inputs have since moved, is not
    denied forever by that stale snapshot: observing its contract against the inputs as they
    are now restores the binding. Touching a file restores nothing — provenance is recorded
    at observation, not at mtime.

    `binding` names the snapshot, not the answer to a question about it. Two independent
    "the inputs are current" answers do not prove they describe the same inputs — a source
    can change and be re-observed between them, and both say yes. The driver records the
    identity at the start of the attempt and again at the end, keeps it only if it did not
    move, and admission requires the node to still be bound to that same identity. So a
    contract observation published after a report exists, or a source changed and
    republished either during or after the attempt, can never turn that report into a
    current verdict: it binds inputs, not history.

    A state that claims no provenance is not a pass here. `freshness: null` (a project with
    no freshness state), a `legacy` node's `undeclared`, a `missing` or `invalid`
    declaration, and an `uncertain` status all refuse the route. This does not change what
    completes: a legacy node still completes on the pre-freshness gate, exactly as before.
    It changes only what may be started automatically — an unattended repair is work this
    run begins on the strength of a report, so the absence of proof is not permission to
    begin it. Such a QA node is re-run, and repeated failure is diagnosed under the
    recorded Run Policy, the same route as any other unrepairable QA failure.

  - **A positive QA verdict.** The report states a failing outcome the node itself reached,
    or lists non-empty gaps or findings. An empty document, empty gap arrays, a report that
    states no outcome, or an environment, authority or never-ran status (`failed_env`,
    `blocked`, `not_ready`, `not_generated`, `existence_only`, `blocked_by_*`) carries
    nothing for a repair node to act on — the same exclusion the engine applies through
    `NON_QA_FAILURE_TYPES`.

  Anything short of all four is re-run or diagnosed, never repaired against.

- **An attempt is spent when a repair dispatch is authorized, not when it succeeds.** The
  canonical ledger is `.allforai/bootstrap/repair-authorizations.json`, and the driver
  reaches it only through `repair_authorization.py` — never by reading or writing the file
  itself, because a second implementation of the accounting rules is a second set of bugs.
  It is a separate document from `workflow.json` so a concurrent workflow writer and the
  budget ledger can never lose each other's write.

  A dispatch is two durable steps, both before the executor: `authorize` records the
  charge against every eligible obligation all-or-none, and `start` claims the single
  execution that charge pays for. `authorize` is never permission to run, and only the
  first `start` returns `execution_allowed`; a replay, a resumed driver or a second worker
  is refused. When the attempt finishes under this driver's eye it is `settle`d, which
  records an outcome and returns no budget. An attempt that was interrupted, timed out, or
  quarantined is deliberately left unresolved: whether its execution occurred is a
  question for `reconcile` and evidence that can be checked, never an assumption. The
  helper then refuses a further grant for those obligations rather than replaying
  uncertain work or refunding an attempt that may already have edited the tree.

  Every one of those verdicts is checked for the request it answers: a receipt naming a
  different authorization or a different run is not an answer about this dispatch, and
  reading it as one would attribute a charge, a claim or an outcome to the wrong attempt.
  A settlement the ledger did not confirm is the same uncertainty as a crash — the node is
  **not** completed on it, and the run stops for reconciliation, because the ledger is the
  record of what a dispatch did and accepting work whose authorization stays open would
  make that record decorative.

  **Uncertain execution stops the whole run, up front.** An authorization with no recorded
  outcome may already have edited the tree; no branch may proceed on the assumption that
  it did not, including one that never failed. The run is refused before the first
  dispatch — not when the affected repair node happens to come up — and it is reported as
  `unresolved_repair_authorizations` with the ids, plus a note that reconciliation against
  attributable evidence is what releases it. That is deliberately not the same stop as an
  ordinary QA failure: report-backed QA blocking names `exhausted_obligations` or
  `unbounded_repair_loops`, where the evidence is complete and the answer is that an
  obligation was never satisfied. One list is a verdict, the other is a question, and they
  are never merged.

  Zero is a claim about history and is verified, never assumed: `initialize` is reached
  only when there is no ledger at all, and it refuses a workflow that already shows
  execution. A missing, unreadable or ambiguous ledger blocks every node — absence of
  records is not proof of unused budget. Two consequences follow, and the Claude engine
  shares both. A repair whose executor errors, or that writes nothing, costs the
  same one attempt as one that delivered and did not fix the finding: a budget that only
  charged for success would bound neither, and the loop could repeat without end. And an
  interruption between the authorization and the work leaves the attempt spent —
  over-counting the one attempt that was cut short is recoverable, re-granting it is not,
  because the work it authorized may already be in the tree. A route that opens and is
  interrupted before any dispatch costs nothing, on either host.

  Opening the route is not the charge. The QA node's failed `transition_log` entry records
  that this QA node failed; it is the QA node's history, never the budget. The ledger is
  durable, so a restarted driver resumes the spent budget instead of handing the same
  attempts out again.

- **A shared repair charges only the obligations that still have budget.** One repair node
  may answer several QA nodes, and each carries its own declared bound. The dispatch is
  authorized for the funded obligations alone: an exhausted sibling is never charged
  again, and it is never discharged by the attempt that answers another obligation. It
  still has to be satisfied.
- A loop that declares no `max_attempts` takes the documented default of three attempts
  per QA node. A declared `max_attempts` that is not a positive integer is unbounded, not
  a request for that default: nothing is routed, and a QA node that has already failed is
  **not re-run** — re-running it would reproduce the same failure with nothing able to fix
  it and bury the planning error in a busy run. The driver blocks that QA node and reports
  it, naming the loop under `unbounded_repair_loops`; the Claude engine stops with the same
  QA failure in `needs_diagnosis`. Both validators reject the shape before the run starts;
  this is only what happens if one ever gets past them.
- Only the declared repair node may proceed on that failed QA node. No other successor
  advances on a failed dependency, a failed node is never recorded `completed`, and its
  report is never edited to look passed.
  That includes a repair node also waiting on another QA node of its own loop that has not
  run because it waits on the failed one: the routed repair node runs, and that QA node
  runs after the failed one's rerun passes. Any other dependency of the repair node must
  still be complete.
- When the repair node **delivers**, the QA node **re-runs**. Delivery, not completion, is
  the signal, and the difference is structural rather than a shortcut: a declared repair
  node is `hard_blocked_by` the QA node it repairs, so while that QA node is failing the
  repair node's own evidence is stale by definition and the freshness gate refuses it.
  Waiting for the repair node to complete first would invert the loop and hang it. A repair
  attempt has delivered when it wrote the repair node's declared exit artifacts, which the
  driver records the same way it records a QA attempt's.

  Nothing is waived by that. The repair transition stays `failed`, the node stays
  incomplete, the attempt still spends a budgeted attempt, and the QA rerun — never this
  record — decides whether the repair worked. Once the rerun passes, the repair node is
  dispatched again as an ordinary node, publishes its evidence with its upstream now valid,
  and completes on its own merits; only then does closure become reachable. Every
  `closure_node_ids` entry stays blocked until the QA node itself completes; a delivered
  repair is not a passing QA.
- A repair dispatch that delivered nothing is bounded the same way: it spent its attempt,
  so the loop dispatches the next one and stops at the declared `max_attempts` rather than
  retrying a non-delivery until the generic consecutive-failure threshold catches it. The
  declared budget is therefore the single bound on every repair dispatch for that QA node,
  whatever the dispatch produced. The Claude engine applies the same bound.
- When the budget is spent and the QA node still fails, the obligation is **blocked and
  reported**, not re-run. No attempt is left that could fix it, so another rerun would
  reproduce the same failure; and the run may not finish around it either — an exhausted
  obligation is refused, never accepted. A repair that has already delivered is not
  exhausted: its QA rerun judges that delivery and is not another repair attempt. The
  Claude engine reaches the same verdict and ends in `needs_diagnosis`.

  What satisfies the obligation is its own QA attempt, and only the attempt the driver
  recorded says whether that happened. A ready exit artifact does not: the exit artifact
  of a QA node is a file, and anything dispatched for another reason can write it. So an
  obligation whose latest recorded attempt failed stays blocked however passed its report
  now reads. Its loop's repair node is blocked with it — nothing is left to pay for a
  dispatch, and a repair node run as an ordinary pending node is an unpaid attempt, not a
  free one.
- **A node's blockers hold in every role it plays.** A node may repair one loop and be a
  QA obligation of another; that shape stays supported, and `validate_bootstrap` refuses
  only a repair node that is its own loop's QA or closure node. So blocked-ness is
  decided before the repair role is: a node that is routed, awaiting its own repair,
  exhausted, or under an unbounded loop is not dispatched as a repairer for anything
  else. Otherwise the dispatch one loop authorized would put that node in front of the
  executor with its own QA report among its exit artifacts, and success in one role would
  cancel another role's blocker — which it never may (ADR 0006).
<!-- clause:run-invocation-allowance@5c8d09b8 -->
- **The budget counts attempts without progress, within one invocation.** A declared
  `max_attempts` bounds repair attempts in a row that left the QA node with no fewer
  blocking findings. When a QA node of a declared loop fails on its own report, record
  the verdict before routing it — count the blocking findings in that report, the same
  way every time:
  `printf '%s' '{"operation":"verdict","repair_node_id":"<repair>","qa_node_id":"<qa>","blocking_count":<n>}' | python3 .allforai/bootstrap/scripts/repair_authorization.py .`
  A count lower than every earlier one of this invocation starts the count of attempts
  again; the `spent` it prints is what the next `authorize` is bounded by. No invocation
  grants one obligation more than ten attempts (or its `max_attempts`, when higher).
  Attempts recorded before this invocation's `run_started` are history and the ledger
  leaves them out. So a loop that stopped is reported with its open findings and the
  words "run again to continue"; it never sends the user to interactive bootstrap. Only
  an unanswered product decision, an unconfirmed plan change, or a defect in the plan
  itself (a deadlock, an undeclared loop, a node-spec that has to change) goes back there.
- **A declared `max_attempts` outranks the generic caps.** The consecutive-failure
  threshold and the stagnation cap are backstops for nodes nobody planned a bound for.
  They rise to the most attempts the ledger grants one obligation in an invocation — ten,
  or the declared budget when higher — plus the failure that opened the loop, and two
  transitions per attempt, so a loop that keeps closing findings is never ended at the
  generic 3 while reporting a supervisor threshold instead of an exhausted budget. They
  stay finite.
- When no node is dispatchable but pending nodes remain, the graph is blocked. Report the
  blocked nodes; that state is never a completed workflow.

#### Recovering a legacy node's repair route

A legacy QA node that genuinely needs its declared repair loop is one declaration and one
observation away from it:

1. Add `source_inputs` to the node in `workflow.json` — the product sources it reads to judge, or
   an explicit `[]` when none applies, never what a node downstream of it writes — and
   `input_dependencies` for the files it reads. A node that writes product source also declares
   `parallel_write_scopes`.
2. Observe and publish the node once through the generated helper:

   <!-- illustrative: request shape only; the argv is the QA node's own acceptance command (input-freshness.md) -->
   ```bash
   echo '{"operation":"observe","node_id":"<qa-node>","kind":"contract"}' \
     | python3 .allforai/bootstrap/scripts/evidence_freshness.py .
   echo '{"operation":"publish","observation":"<token>","verification_command":[...]}' \
     | python3 .allforai/bootstrap/scripts/evidence_freshness.py .
   ```

3. Let the QA node **run again**. The binding applies to attempts that start after it, so
   the route opens on the next attempt's own report — never on the one that was already on
   disk when you observed. If an input moves afterwards, the route closes again until the
   node is reobserved.

Declare the inputs at planning time rather than mid-run wherever the node still exists in
the plan; step 1 inside `/skill:run` is a migration for retained history, not a way to open a
route for work that never declared what it judges.

## Recording Transitions

<!-- clause:run-record-transition@fcc8f1a4 -->
After each node completes or fails, record it with the helper; never edit `transition_log` by hand:

<!-- snippet:record-transition -->
```bash
printf '%s' '{"node_id":"<node_id>","status":"completed","artifacts_created":["<path>"]}' \
  | python3 .allforai/bootstrap/scripts/record_transition.py .
```

A failed attempt carries `"status":"failed"` and a one-line `"error"`; `started_at`,
`verification` (verbatim, never upgraded) and `assumed_decisions` are optional. The command
prints a receipt, and the transition counts only when that receipt reads `"status":"recorded"`
for this node. Running the same request again is a replay, not a second entry.

## Session Resume

On the first iteration, if `transition_log` is non-empty:

1. run `check_artifacts.py .allforai/bootstrap/workflow.json --json` to inspect current state
2. trust artifact readiness over the saved transition log; a JSON report with
   blocking status, fallback/placeholder/prototype gaps, or failed validation is
   not complete merely because the file exists. `conditional_pass`, `partial`,
   `accepted_with_gaps`, `accepted_with_warnings`, `passed_with_warnings`, `blocked_by_*`, or any
   non-empty `gaps`, `code_gaps`, `test_gaps`, `asset_gaps`, `audio_gaps`,
   `remaining_gaps`, `blockers`, `major_findings`, or `unresolved_findings`
   means the workflow must continue repair/revalidation.
3. continue from the current project state

Before the first dispatch of every session, send `{"operation":"recover-waves"}` on stdin to
`python3 .allforai/bootstrap/scripts/evidence_freshness.py .`: it returns the nodes of a
dispatch an earlier session never saw end to the reads and evidence they had, so an
interrupted run needs no cleanup by hand.

## Safety

- Diagnosis corrections go to `.allforai/bootstrap/diagnosis-corrections/<node_id>.json`
  (`{node_id, diagnosis, corrections: [...]}`), never into node-specs during a run: a
  changed node-spec stales A0's decision coverage. The dispatched node reads its file
  directly, never through the freshness `read`, and it is removed when the node completes. Reset a diagnosed closure only with
  `compute_reset_closure.py <workflow.json> --apply --diagnosis <ref> <root...>`, which marks
  its completed transitions `superseded`; never edit `transition_log` by hand.
- **Inline review.** When a node declares `inline_review` and a `subagent` tool is
  available, review it as soon as it passes its gate, before recording it completed:
  dispatch a fresh subagent that did not produce the output, give it the node-spec, the
  node-spec of `inline_review.qa_node_id` when one is named, and the node's exit
  artifacts, and have it write its blocking findings to
  `.allforai/bootstrap/inline-review/<node_id>.json` as
  `{node_id, round, status, blocking: [{id, criterion, artifact, detail}]}` and change
  nothing else. With findings, dispatch the node's worker again to fix them in its own
  outputs from that file (read directly, never through the freshness `read`), re-run its
  gate, and review again. Continue while each review finds fewer findings than the best
  so far, six at most; when they stop falling, complete the node and leave the file as
  the record of what is still open — the QA node downstream judges it. Only a revision
  that fails the node's own gate fails the node. Without `subagent` there is no
  independent reviewer: skip the review, never self-review, and say in the final report
  which nodes went unreviewed.
- Same node fails 3 times: diagnose and record `diagnosis_history`; consume
  `product_intent.py . --policy-event on_repeated_failure`. Continue retries only
  for recorded `continue`; out-of-scope, convergence and stagnation caps still halt.
- For non-blocking safety warnings, consume `--policy-event on_safety_warning`:
  continue logs, halt stops with a report. In this loop, nodes publish a
  `warnings` array of strings to `.allforai/bootstrap/run-warnings.json`. The supervisor
  reads it **immediately after the executor and before the node is recorded completed**,
  never only on the next iteration: by then the node would already have completed and
  released its successors. An unreadable warnings report is not an empty one and stops the
  run the same way. Hard safety blockers remain failures.
- **A halt is run-wide, and its outputs are quarantined rather than accepted.** Pi
  cannot cancel a worker that has already finished, so the attempt's outputs exist.
  The driver calls `run_safety.py . --nodes-json <ids> --reason <reason>`, which fences
  them behind `.allforai/bootstrap/safety-quarantine.json` without deleting or accepting
  anything, records the node `failed`, and stops. While that marker — or the
  `safety-quarantine.lock` left behind by a quarantine that could not be published —
  exists, **no node is dispatchable**, including branches that never failed, and no repair
  route opens: a safety halt is not an ordinary QA failure and a repair is not its answer.
  `validate_unattended_readiness.py` refuses both paths, so the halt survives a restart and
  is released only by independent revalidation.

  Persistence of the canonical marker is reported (`quarantine_persisted`), never assumed —
  and it is not what makes the halt durable. Whatever `run_safety.py` answers, and whether
  or not it is there to answer at all, the driver leaves the lock behind before it reports:
  a halt whose only record was the warnings file a worker writes and a Run Policy a user
  can edit would be released by editing either, and the quarantined outputs would read as a
  completed node on the next start. `halt_fenced` states whether that fence is in place.
- 5 iterations with no new artifacts: stop and output current best state plus TODOs
- Single node running too long: warn, do not silently discard work

## Reported defects go back to their owner

A node that notices a defect in a file another node owns does not fail over it and does not
edit the file: it finishes and reports the warning `defect in <producing node>: <file> — <what
is wrong>`, which the orchestrator records in
`.allforai/bootstrap/run-warnings.json`. When no node is left to run, and before the success report, run
`python3 .allforai/bootstrap/scripts/compute_reset_closure.py .allforai/bootstrap/workflow.json --route-defects`.
For each such warning not routed before, it writes the defect into
`diagnosis-corrections/<owner>.json`, resets the nodes the change reaches, and records the
routing in `routed-defects.json`. Those nodes are the owner, every node that recorded reading
the named file, and what depends on those; a node that only waits for the owner keeps its
completion. Where the reach cannot be told — the warning names no file, or no freshness record
exists — everything downstream of the owner is reset. If `routed` is not empty, continue the Core Loop: the owner fixes
its own file under the correction, and the nodes that read it are judged again. If `routed` is empty
the run is finished. Run it once per completion, never per node: a file is changed, and its
consumers rerun, once for every defect reported so far. A defect is routed once and an owner
is sent back at most twice; what the command returns under `kept` stays a warning and is
listed in the final report with its reason. This is not a diagnosis and spends none of its
budget.

## Termination

<!-- clause:run-delegations-disclosure@9091ea54 -->
<!-- clause:run-termination-user-steps@d32ba725 -->
- All required exit artifacts are ready: report success. End the report with
  `workflow.json.user_steps` in order (`cross-exam`, then `product-review`) as the skills the
  user invokes next; they are never dispatched, never started by a node, and never
  reported as done (ADR-0008). A list without `product-review` means bootstrap suppressed it
  (CLI, library-sdk: no UI to critique); `cross-exam` is never dropped.
  Before those user steps, run
  `python3 .allforai/bootstrap/scripts/product_intent.py . --delegations` and print what it
  returns, each list under its own heading: `Decisions you delegated to the model` — every
  `delegations` entry: its id, the proposal title, the user turn that handed the decision
  over, and the reason (`No delegated decisions.` when empty); `Decisions this run took on
  its own recommendation` — every `run_decisions` entry: the node, the question, the
  options it weighed, the one it took and why (`No decisions taken by the run.` when
  empty); `Run Policy left at its defaults` — every `run_policy_defaults` key with its
  value, left out when the object is empty. The user must be able to see every decision
  that was made for them without opening a file. This disclosure informs; it never blocks
  the report, never changes the outcome, and asks the user nothing.
<!-- clause:run-product-decision-gap@80ae3b31 -->
- A product decision nobody settled never stops the run (ADR-0018). A node that owns a
  user-visible rule the frozen intent does not settle weighs at least two options, builds
  with the one it recommends and records the choice in
  `.allforai/bootstrap/run-decisions/<node_id>.json`; it passes or fails on its work like
  any other node, completion lists the choice, and the user overturns it at interactive
  bootstrap, which asks it in Phase A. A node never takes a choice that contradicts a
  recorded decision. A workflow bootstrapped before this may still park a node with
  `.allforai/bootstrap/product-decision-gaps/<node_id>.json` and end
  `needs_product_decision`: record `run_halted` with that status, list every decision —
  node, question, options, recommendation — and say that rerunning bootstrap answers them
  and brings the workflow to the unattended rule. Never ask here.
- `concept-acceptance` names missing behaviour mappings
  (`acceptance-report.json.missing_mappings` non-empty): read `--policy-event
  on_needs_iteration`. An empty list is the gate passing — proceed, ask nothing. A report
  that still carries a `verdict`, `overall_score` or `pass_threshold`, or no
  `missing_mappings` list, is refused by name; it is a scored report, not this gate's
  output (ADR-0008). halt_with_report writes the summary and stops. auto_fix_once makes the
  list one bounded QA repair request under the existing authorization path: the gate is a
  declared QA node whose current report is a positive verdict, this loop routes it to its
  declared repair node, and the dispatch is charged to the ledger before it runs (ADR-0005,
  ADR-0006) — nothing is repaired by an executor of the policy's own. A gate no
  `required_repair_loops` entry names, or whose budget is spent or unknown, halts as an
  unauthorized repair (exit 6, reason named). After the one repair delivers the gate reruns;
  a list that still names mappings halts with its report (exit 5), whatever budget the loop
  has left. accept records accepted_with_gaps without claiming verified/completed work; the
  artifact gate treats an `accepted_with_gaps` report status as blocking. Never ask during
  execution.
- A node withheld by freshness carries `freshness.diff` and `freshness.repair`:
  repair at the named `owner` (the node, a stale producer, or `interactive-bootstrap`
  for a pending or unreplanned product decision), re-observe and republish. A
  missing, drifted or outdated required document is that node's documentation
  inconsistency: publication executes each document's declared `document_verification`
  against the current source, so a code-only acceptance cannot complete a delivery
  whose facts are stale, and rewriting a document without correcting its facts fails
  the same check. A product-decision owner returns to `bootstrap`, never to an in-run answer.
- An `unresolved_external_change`, `unverified_external_change`,
  `external_change_repair_pending` or `undetermined_external_change` readiness blocker
  is source changed outside the delivery flow. All four are preflight blockers: report
  and refuse the affected work. An `unverified_external_change` means no verification
  stands for the current source; the gates deliberately do not run the project's
  acceptance to find out, so it is settled at the interactive `bootstrap` entry, never
  by executing anything inside the run. An `undetermined_external_change` is
  project-wide rather than node-scoped: the comparison itself could not be completed,
  so no delivery can be shown to be free of a waiting product conflict. Repair the
  unreadable state at the interactive `bootstrap` entry; never read an undeterminable
  comparison as a clear one. Never interview during execution, never read
  the changed code as the approved requirement, and never let a Run Policy `accept`
  stand in for that decision. The user resolves it at the interactive `bootstrap`
  entry; a rejected change leaves scoped implementation repair whose confirmed
  acceptance must republish before the node completes.
- for goal-based replication workflows, do not treat an accepted current slice as final success when the acceptance artifact says major requested fidelity surfaces remain open
- User interrupts: the next run resumes from `workflow.json`

## Post-Completion

1. Record this invocation's terminal outcome with `record_run_event.py` before
   summarizing. After the final artifact gate and bootstrap validation pass with
   no required work pending, run
   `python3 .allforai/bootstrap/scripts/record_run_event.py . --event run_completed --status completed --message "All required workflow nodes verified; final gates passed"`.
   If execution stopped early, record `--event run_blocked --status blocked`
   with the concrete `--blocking-reason` and `--message` instead (or keep the
   terminal failure event already recorded for this stop). An accepted gap or
   unreadable gate is not completion. Append the outcome; never rewrite earlier
   failures or repair spend. If recording fails, disclose that the run log could
   not be finalized rather than presenting the old summary as current.
   Then run `python3 .allforai/bootstrap/scripts/summarize_run_log.py . --write-report`
   when that script exists. Summarizing existing events does not record an outcome.
2. Run `python3 .allforai/bootstrap/scripts/product_intent.py . --delegations` and disclose the
   delegated product decisions as the success report does, `No delegated decisions.` when the
   list is empty. Run it whether the run succeeded or stopped early; it asks nothing and blocks nothing
3. If `.allforai/bootstrap/product-summary.json` exists, run `python3 .allforai/bootstrap/scripts/check_product_summary.py .allforai/bootstrap/product-summary.json`
4. Read `.allforai/bootstrap/protocols/learning-protocol.md`
5. Read `.allforai/bootstrap/protocols/feedback-protocol.md`
6. Summarize reusable experience and proposed feedback

## Driver

This generated skill is the driver. Keep looping until a termination condition
below fires. There is no `.allforai/codex/flow.py` and no Claude Workflow JS
engine on Pi. Do not generate either.
~~~
