# Repair Loop: Stale Completions and Unreachable Repair Node — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A declared repair that really delivered is counted as delivered even when its edit made already-completed nodes stale. Those stale nodes rerun inside the same `/run`. A repair node also runs when sibling QA nodes of its loop never got to run, instead of the loop ending as "budget spent" with nothing spent.

**Architecture:** All three changes are in the Claude engine (`engine-core.js`, inlined into `run-engine.workflow.js`), and each moves Claude toward what Codex `flow.py` already does:
- Codex counts a delivery on ran + binding + produced, without looking at `withheld_by`.
- Codex re-measures every node on every pass.
- Codex makes a routed repair node ready regardless of its other dependencies (`_pending_state`, `if node_id in repair_nodes`).

Pi gets one prose line for the third point. Its core loop already re-checks every node each round.

**Tech Stack:** Node `node:test` (`claude/meta-skill/knowledge/run-engine/tests`), Markdown.

**Spec:** expert synthesis item 1 (2026-11-26, this session), and the feedback in `docs/feedback/inbox/20261116T180642Z-run-engine.md`, `20261123T014235Z-run-engine.md` and `20261124T223305Z-run-engine.md`:
- "a repair node's edits to shared source make already-completed upstream nodes stale … every real repair is measured as unmeasured_repair_delivery and burns attempts; the engine never reruns stale completed nodes inside an invocation … restart 3 times"
- "program-repair is hard_blocked_by all seven QA nodes, including … nodes that are themselves hard_blocked_by the failed QA nodes … the repair node never becomes ready … ends with exhausted_repair_loop with ledger spent=0, a misleading label".

## Global Constraints

- Public repo: before every commit scan the diff for project names, home paths, the email local part and ids.
- No CI. Work on `main`, one commit per task, `git add` with an explicit pathspec (zsh array `F=(...)`, `"${F[@]}"`). No `git stash` / `checkout` / `reset`. Do not push.
- `engine-core.js` is inlined into `run-engine.workflow.js` between `// <<<ENGINE-CORE-START>>>` and `// <<<ENGINE-CORE-END>>>`. Resync after every core edit; `sync-check.test.js` must pass.
- The ledger contract is unchanged:
  - one repair dispatch charges one attempt per authorized QA node;
  - re-gating and rerunning a stale completion charges nothing;
  - `repair_authorization.py` is not touched.
- A delivery is still not a completion. The QA rerun still judges it, and closure still waits for every QA node of the loop to complete.
- Codex `flow-template.py` is not changed. It already behaves this way; the Claude engine is being brought into line with it.
- Engine test command: `cd claude/meta-skill/knowledge/run-engine && node --test tests/` (all must pass; baseline 186).

## Review Focus

1. A stale node deeper than the repair node's direct dependencies: the repair edits source that `build` reads, and `withheld_by` names only `lint` and `verify`. `build` must still be re-checked and rerun before verify reruns (Task 2 test).
2. A withholder that is neither completed nor a QA node of the repair's loop (for example, a node still running in the same wave) → still not a delivery (Task 1 test).
3. A completion whose re-check passes, because the change did not affect it → it does not rerun (Task 2 test).
4. The repair broke a non-QA node, so its rerun fails → the ordinary failure route applies. The ledger shows exactly one repair charge (Task 2 test).
5. A repair node with a non-QA dependency that waits on the failed QA node can never run → the loop is reported as `unreachable_repair_node`, not `exhausted_repair_loop` (Task 3 test).

## Plan review rulings (independent review, 2026-11-27)

- **C1 accepted.** `withheld_by` = `freshness.diff.upstream`, which holds only direct dependencies (`evidence_freshness.py:364-377`, `1130-1140`). Task 2 therefore does not re-check `withheld_by`. It reuses the startup inherit fixed-point after every wave that delivered. That reaches every completion a not-done node depends on, transitively, and it cascades the same way.
- **I1 accepted.** The budget test ends through `blockedFailures`, never in the final branch. Task 3 tests the final branch with a shape that really reaches it.
- **I2 accepted.** A routed repair node treats only its own loop's unrun QA nodes as satisfied, not every dependency. The check runs after the `open` and closure checks.
- **I3 accepted.** When less than the budget was spent, the final branch reports `unreachable_repair_node`.
- **M2 partly accepted.** `deliveryNote` still tells the repair to republish the evidence of upstream files it changed. If it does not, the re-check reruns that producer, and the rerun may regenerate the file and undo the repair. One clause is added: never publish a QA node's evidence.
- **M3 resolved.** Task 2's fixture changed, so the issue is gone.
- **M1 deferred.** The cascade follows only `hard_blocked_by`; the startup check has the same limit.
- **M4.** Ping-pong is bounded by the ledger; no change.

---

### Task 1: A delivery may be withheld by completed nodes and by its own loop's QA nodes

**Files:**
- Modify: `claude/meta-skill/knowledge/run-engine/engine-core.js`:
  - `measuredDelivery` (around line 716);
  - the `openDelivery.set(...)` call in `runEngine` (around line 1213);
  - the `unmeasured_repair_delivery` detail;
  - `deliveryNote` (around line 420).
- Modify: `run-engine.workflow.js` (resync).
- Test: `claude/meta-skill/knowledge/run-engine/tests/declared-loop.test.js` (the `measuredDelivery:` group, around line 150), and `prompts.test.js` or the existing `deliveryNote` test.

**Interfaces:**
- Produces fields on the `openDelivery` record:
  - `completed: string[]` = `[...done]` at dispatch;
  - `loop_qa: string[]` = the QA ids of every declared loop whose `repair_node_id` is this node (`qa_node_ids || qa_nodes`).
- `measuredDelivery(node, gate, open)` keeps its return shape `{ binding_identity, produced }`.
- **Rule:** `withheld_by` is non-empty, and every id in it is in `open.qa ∪ open.loop_qa ∪ open.completed`. An `open` without the new fields behaves as today. All the artifact, digest and produced checks are unchanged.

- [ ] **Step 1: Write the failing tests** (extend `open(digest, extra = {})` to spread `extra`):
  - `measuredDelivery: completions the repair made stale do not withhold its delivery`:
    `withheld_by: ['verify','lint']` with `open('before', { completed: ['build','lint'] })` is truthy.
  - `measuredDelivery: a sibling QA node of the same loop that has not run does not withhold it`:
    `withheld_by: ['verify','verify-b']` with `open('before', { loop_qa: ['verify','verify-b'] })` is truthy.
  - `measuredDelivery: a withholder that is neither completed nor in the loop still refuses`:
    `withheld_by: ['verify','running-now']` with `open('before', { completed: ['build'], loop_qa: ['verify'] })` is `null`.
  - `deliveryNote never lets the repair publish a QA node's evidence`:
    `core.deliveryNote({ qa: ['verify'] })` matches `/never publish .*QA node/i`.
  - The existing `'elsewhere'` and `'somewhere-else'` tests stay as they are and keep passing.
- [ ] **Step 2: Run** `cd claude/meta-skill/knowledge/run-engine && node --test tests/declared-loop.test.js tests/prompts.test.js`.
  Expected: the 4 new tests fail.
- [ ] **Step 3: Implement.**
  - **Rule:** replace the `expected`/`every` check in `measuredDelivery` with the rule above. Rewrite its comment: a repair that edits shared source stales completed work, and Task 2's re-check reruns that work before the QA rerun. This matches Codex `repair_delivered`, which never reads `withheld_by`. A node that is neither done nor in the loop is still refused; that is typically one running in the same wave.
  - **Delivery record:** add both fields in `runEngine`.
  - **Detail text:** `'...withheld only by its own loop\'s QA nodes and completed nodes'`.
  - **`deliveryNote`:** add the sentence `'Never publish a QA node\'s evidence; the engine re-checks every completed node after your delivery and reruns the ones that went stale.'`
  - Resync.
- [ ] **Step 4: Run** the full engine suite.
  Expected: all pass.
- [ ] **Step 5: Commit** with the message `fix(meta-skill): 修复改动让已完成节点过期时，交付仍算数`.

### Task 2: After a delivery, re-check completions the way the startup check does

**Files:**
- Modify: `engine-core.js`:
  - extract the inherit fixed-point in `runEngine` (around lines 985–1013) into `remeasureCompletions`;
  - call it at startup and after a wave with a delivery;
  - export it.
- Modify: `run-engine.workflow.js` (resync).
- Test: `claude/meta-skill/knowledge/run-engine/tests/repair-loop.test.js`.

**Interfaces:**
- Produces: `async function remeasureCompletions({ nodes, done, agent, log, label }) -> Set<string>`, which returns the ids removed from `done`. The body is the current inherit loop moved as-is:
  - a fresh `measured` set per call;
  - gate every completion a not-done node depends on through `hard_blocked_by`, with label `` `${label}:${id}` ``;
  - a gate that is missing, mismatched or not passed → remove it;
  - cascade to completed nodes built on a removed one;
  - repeat until nothing changes.
- Log lines:
  - `inherit` keeps its current wording;
  - `regate` logs `"${id} did not pass its gate after a repair delivery; it will run again"`.
- Call sites:
  - startup uses `label: 'inherit'`, with unchanged behaviour (the existing inherit tests must pass untouched);
  - after the "A delivery is not a completion" commit loop, when any outcome of the wave has `delivered`, call it with `label: 'regate'`.
- `regate:` stays out of `LIGHT_LABEL`. It is a gate and runs on `strong`, like `inherit:`.

- [ ] **Step 1: Write the failing tests.**
  - Fixture:
    - nodes `build`, `lint (build)`, `verify (build)`, `repair (verify, lint)`, `accept (repair)`;
    - `LOOP` with `qa_node_ids: ['verify']`.
  - The repair delivers on its first dispatch:
    - `measure:repair` gives a before-measurement with digest `d0`;
    - the first `verify:repair` gate gives `status 'repair'`, digest `d1`, `withheld_by: ['verify','lint']`;
    - later gates give `passed`.
  - Tests:
    - `runEngine: a delivery that stales a node below the repair's direct dependencies reruns it before the QA rerun`:
      `regate:build` fails once, and `regate:lint` and `regate:verify` are not consulted while build is out. Assert:
      - `res.status === 'complete'`;
      - `agent.counters.build === 2` and `agent.counters.lint === 2` (cascade);
      - `agent.counters.verify === 2`;
      - build's second run precedes verify's second run in `agent.calls`;
      - exactly one `repair-authorize:` label.
    - `runEngine: a completion whose re-check passes after a delivery is not rerun`:
      every `regate:*` gives `passed`. Assert `build`, `lint` once each, and the run completes.
    - `runEngine: a missing re-check answer reruns the node`:
      `regate:build` gives `null`. Assert `agent.counters.build === 2`.
    - `runEngine: a node broken by the repair fails on its own, with no extra charge`:
      `regate:build` fails, and build's second run is `hard_fail` with `invalid_artifact_gate`. Assert:
      - `res.status === 'needs_diagnosis'`;
      - the hard failures name `build`;
      - exactly one `repair-authorize:` label.
    - `runEngine: a wave without a delivery asks no re-check`:
      the existing closure test plus `assert.ok(!agent.calls.some(c => c.label.startsWith('regate:')))`.
- [ ] **Step 2: Run** `node --test tests/repair-loop.test.js`.
  Expected: the new tests fail. Build is never re-checked, and the first test ends with build run once.
- [ ] **Step 3: Implement** the extraction and both call sites.
  Comment at the new call site: a repair stales completions below its own dependencies, which `withheld_by` cannot name, so the same transitive check as startup runs. Not measuring every completed node is still expert item 9.
  Resync.
- [ ] **Step 4: Run** the full engine suite.
  Expected: all pass, including the existing `inherit` tests in `engine-integration.test.js`.
- [ ] **Step 5: Commit** with the message `fix(meta-skill): 修复交付后按开跑时的规则复查已完成节点，过期的本次运行内重跑`.

### Task 3: A routed repair node is not held by its own loop's unrun QA nodes

**Files:**
- Modify: `engine-core.js`:
  - `computeReady` (around line 227);
  - the final branch of `runEngine` (around line 1409).
- Modify: `run-engine.workflow.js` (resync).
- Modify: `pi/meta-skill/knowledge/orchestrator-template.md`, the "Only the declared repair node may proceed on that failed QA node" bullet.
- Test: `repair-loop.test.js`.

**Interfaces:**
- `computeReady`: in the `hard_blocked_by` check, a dependency that is not done also counts as satisfied when:
  - it is a QA node of a declared loop whose `repair_node_id` is this node, and
  - this node is the repair node of some loop in `repair.open`.

  The `done`, `open.has(n)` and `closureBlocked` checks stay first. Every other dependency must still be done.
- Final branch: each hard failure's type is:
  - `unreachable_repair_node` when that pair's `repairAttempts` value is below `repairBudget(loop)`, with detail `` `declared repair node ${loop.repair_node_id} could not be dispatched (${spent} of ${budget} attempts spent): a dependency outside its loop is not complete` ``;
  - otherwise `exhausted_repair_loop`, with the detail prefixed `${spent} of ${budget} attempts spent.`

- [ ] **Step 1: Write the failing tests.**
  - Shared loop: `{ qa_node_ids: ['qa-a','qa-b'], repair_node_id: 'fix', closure_node_ids: [], max_attempts: 2 }`.
  - `computeReady: an open loop's repair node is ready while its sibling QA node waits on the failed one`:
    - nodes `impl`, `qa-a (impl)`, `qa-b (qa-a)` and `fix (qa-a, qa-b)`;
    - `done = {impl}`, `open = [['qa-a', loop]]`.
    Assert that the ready ids include `fix` and not `qa-b`.
  - `computeReady: a routed repair node still waits on a dependency outside its loop`:
    same, plus `prep (impl)` and `fix` also blocked by `prep`, with `prep` not done. Assert `fix` is not ready.
  - `runEngine: a repair blocked behind never-run sibling QA nodes is dispatched, not reported exhausted` (the 11-23 shape):
    - `qa-a` gives `[qaFailed, passed]`, `qa-b` gives `passed`, `fix` gives `passed`.
    Assert:
    - `res.status === 'complete'`;
    - `agent.counters['qa-a'] === 2`;
    - `fix` runs before `qa-a`'s second run;
    - `qa-b` runs after it.
  - `runEngine: a repair node that can never run is reported unreachable, not exhausted`:
    - nodes `impl`, `verify (impl)`, `prep (verify)` and `repair (verify, prep)`;
    - `LOOP` on `verify`; `verify` gives `qaFailed`.
    Assert:
    - `res.status === 'needs_diagnosis'`;
    - `res.hardFailures[0].blocking_findings[0].type === 'unreachable_repair_node'`;
    - the detail matches `/0 of 2 attempts spent/`.
- [ ] **Step 2: Run** `node --test tests/repair-loop.test.js`.
  Expected: the first, third and fourth tests fail. The second already passes and pins the narrow rule.
- [ ] **Step 3: Implement.**
  - **`computeReady`:** comment it with the 11-23 report and the Codex `_pending_state` parity. Codex makes the routed repair node ready outright; Claude dispatches waves in parallel, so it only waives its own loop's QA nodes.
  - **Final branch:** as specified.
  - **Pi bullet:** append "That includes a repair node also waiting on another QA node of its own loop that has not run because it waits on the failed one: the routed repair node runs, and that QA node runs after the failed one's rerun passes. Any other dependency of the repair node must still be complete."
  - Resync.
- [ ] **Step 4: Run** the full engine suite, `python3 -m pytest pi/meta-skill/test_contract.py -q` and `python3 shared/seam-contracts/check_clauses.py`.
  Expected: all pass. Restamp the clause if the Pi bullet is inside one.
- [ ] **Step 5: Commit** with the message `fix(meta-skill): 修复节点不再因同一回路里没跑的 QA 节点永远等不到开跑；开不了跑时如实报告`.

---

**After the tasks:** run the meta-skill unit suite once (`python3 -m pytest claude/meta-skill/tests/unit -q`), because `test_run_policy_session.py` runs the engine through shell runners.

The version bump, the `CLAUDE.md` upgrade note and the push wait for the user. The upgrade note will say that a project bootstrapped earlier keeps its copied engine until `/bootstrap` is rerun.

**Out of scope (named so they are not mistaken for done):**
- the diagnosis-cap double count (20261115);
- the parallel-wave "Inputs changed during freshness evaluation" gate failure (20261116, 20261121);
- `node_modules` counted as source (20261124);
- `known_limits` for repair records (20261124);
- re-measuring completed nodes nothing depends on (expert item 6);
- skipping unchanged re-gates by hash (expert item 9).
