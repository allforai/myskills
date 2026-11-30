# Meta-Skill Execution Playbook (Codex)

## Installation layout

Run `bash codex/meta-skill/install.sh` from a complete checkout downloaded from the desired
remote revision. `codex/install.sh` delegates to the same installer for meta-skill.
Only the lightweight entry and unchanged invocation metadata go under `skills/meta-skill/`;
the complete standalone payload goes under the sibling `skill-bundles/meta-skill/`.
Do not install the whole adapter with a generic recursive skill copy or symlink.

`MYSKILLS_CODEX_INSTALL_DIR` overrides the entry location (leaf must be `meta-skill`).
`MYSKILLS_CODEX_BUNDLE_DIR` optionally overrides the payload location (under `skill-bundles`,
outside skill discovery roots). Defaults follow `CODEX_HOME`. Existing directory installs
and source symlinks migrate automatically; source symlink targets are never removed.
The installer builds and validates a staged payload before replacement, restores the old
installation on promotion failure, and removes obsolete files after successful replacement.

## Bootstrap

1. Capture the concrete task goal for this bootstrap run.
2. If the goal is not explicit enough, ask one concise question before generating anything.
   If the user is asking for faithful reproduction, keep their fidelity constraints intact rather than rewriting the goal as only "playable" or "usable".
3. Read the target project directory.
4. Detect tech stacks, modules, architecture patterns, and any existing `.allforai/` artifacts.
5. Collect or infer supporting context around the task goal.
6. Load canonical capability references from `./knowledge/capabilities/`.
7. Use research-first specialization:
   - prefer project evidence over hardcoded assumptions
   - for high-risk domains, load Codex-only specialization guidance such as `./knowledge/high-risk-specialization.md`
   - then load the domain-specific guidance file, for example `./knowledge/im-specialization.md`
   - when the project is clearly a fidelity-oriented rewrite, also load `./knowledge/replication-specialization.md`
   - when the product shape can be inferred from code evidence, load `./knowledge/product-inference.md`
8. Follow the canonical bootstrap protocol from `./skills/bootstrap.md`.
9. Generate:
   - `.allforai/bootstrap/bootstrap-profile.json`
   - `.allforai/bootstrap/product-summary.json` when supported by repository evidence
   - `.allforai/bootstrap/workflow.json`
   - `.allforai/bootstrap/node-specs/*.md`
   - `.allforai/bootstrap/scripts/*`
   - `.allforai/bootstrap/protocols/*`
   - `.allforai/codex/flow.py`, installed from `./knowledge/flow-template.py` by `runtime_install.py`
   - `.codex/commands/run.md`
10. Ensure `bootstrap-profile.json` records the captured task goal and any key constraints that shaped the workflow.
    For mobile high-fidelity replication, ensure the generated workflow preserves explicit UI evidence, UI implementation, and UI verification responsibilities even if the node names are free-form.
    If parity and validation artifacts already exist, treat them as evidence inputs and avoid generating multiple baseline-only nodes before the next real repair slice.
    Ensure each node's required completion artifact lives under `.allforai/bootstrap/`; `docs/bootstrap/` may be mirrored or updated, but it is not the primary completion contract.
    For goal-based high-fidelity replication, ensure workflow completion is tied to overall fidelity acceptance rather than only the current slice finishing.
11. Validate the bootstrap products.
12. Present a summary and next-step usage instructions.

## Run (Generated)

The generated Codex orchestrator entry is written to `.codex/commands/run.md` in the target project.

It must:

1. Run unattended-readiness preflight (`record_run_event.py`, `validate_unattended_readiness.py`) before the first node.
2. Read `.allforai/bootstrap/workflow.json` at every iteration.
3. Use project-local helper scripts under `.allforai/bootstrap/scripts/`.
4. Run any `workflow.json.expanders` before each execution wave.
5. Read node-specs from `.allforai/bootstrap/node-specs/`.
6. After a node reports success, independently run `check_artifacts.py .allforai/bootstrap/workflow.json --node <id> --json`.
7. Record transitions to `workflow.json`.
8. Resume safely from current project-local artifacts.
9. If the same node fails 3 times, stop retries, read `.allforai/bootstrap/protocols/diagnosis.md`, and record `diagnosis_history`.
10. If 5 consecutive transitions produce no new artifacts, stop and report stagnation instead of looping forever.

### Execution policy and recovery

Nodes inherit what the Codex session that launched the driver may do. The driver reads that
session's command line from its process ancestry and passes its sandbox mode (including
`--dangerously-bypass-approvals-and-sandbox`), `--add-dir` roots, profile and `-c` overrides to
every `codex exec`; the environment is inherited as it is. Only when neither that command line
nor `config.toml` selects a sandbox mode does the driver add `--sandbox workspace-write`,
because bare `codex exec` would otherwise be read-only. Approvals stay disabled: a headless
node has nobody to ask, so a request the inherited mode does not allow fails. A node that fails
for lack of access is a fact about the host session; report it rather than widening permissions
from inside the run.

Optional `.allforai/codex/execution-policy.json` accepts only:

```json
{"sandbox": "inherit", "node_timeout_seconds": 1800, "helper_timeout_seconds": 300}
```

`sandbox` may instead pin `read-only`, `workspace-write` or `danger-full-access` for a project
whose nodes must not follow the host; timeouts must be integers from 1 to 86400 seconds.
Bootstrap should record user-selected overrides, not silently infer them. A timeout terminates
the subprocess group on POSIX, records a failed attempt and stops the driver. Ctrl-C terminates the active group and stops as well;
rerun the driver to revalidate existing artifacts before resuming. Validators must be repeatable
and non-mutating: resume runs the same completion gate as initial execution.
Missing checkers, failed/invalid checker output, missing readiness evidence, failed expanders,
and failed final checks block completion. Worker self-reported success never overrides the gate.

For JSON completion reports, declare `required_fields` and `accepted_statuses` on the
`exit_artifacts` object (for example `["status", "evidence"]` and `["passed"]`). Domain data
files need not invent a status field; use a domain validator in `validation_commands` instead.
Malformed JSON is always rejected. Validation commands have a 300-second per-command timeout. A completion with known limits is declared, never implied: list that status in `accepted_statuses` and again in `limited_statuses`, and the report must then carry `known_limits`, a non-empty list of `{limit, evidence}`. The checker refuses a limited status without them, and the run gate accepts a declared status as declared; a status in the checker's blocking list (`partial`, `conditional_pass`, `accepted_with_gaps`, …) can never be declared accepted.

`state-machine.json` is a retired format. Nothing reads it; a bootstrap directory that holds only it fails validation with `retired_bootstrap_format` and must be regenerated.
