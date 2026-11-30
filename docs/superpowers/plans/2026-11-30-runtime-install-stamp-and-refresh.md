# Runtime Install Stamp and Refresh — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A project knows which meta-skill version its copied scripts and run engine came from. The user is told when the installed plugin is newer. A fix that changes no planning rule reaches the project with one command instead of a full interactive `/bootstrap`.

**Architecture:** One deterministic script, `runtime_install.py`, owns the list of files a project gets (today three hand-maintained lists in the three bootstrap entries). It copies them, renders the run entry, and writes a stamp: version, plan contract number, and a hash per file. It has three subcommands:
- `install`: what `/bootstrap` calls.
- `status`: informational, never blocks. `/run` calls it before its preflight. On Claude a plugin `SessionStart` hook calls it too, which is how a project bootstrapped before this release hears about it.
- `refresh`: what the user-only setup entry calls. It is allowed when the plan contract number matches and the new version's validators accept the existing plan.

**Tech Stack:** Python 3 standard library; pytest under `claude/meta-skill/tests/unit`; one POSIX shell hook; Markdown skill files.

**Spec:** expert synthesis item 7 (2026-11-26, this session):
- "bootstrap 时写一份安装记录：版本号，加上每个文件的哈希。"
- "`/run` 开跑前提示『副本是 0.33，插件是 0.36』。"
- "规划规则没变时，加一个只刷新脚本、不重新规划的入口。"
- "这样还能顺带解决反馈里 15 份写着『版本未知』的问题。"

The motivating case is 0.38.0: the readiness deadlock fix reached the stuck project only through a full interactive `/bootstrap`.

## Global Constraints

- Public repo: before every commit scan the diff for project names, home paths, the email local part and ids.
- No CI. A guard that must run automatically goes in `.githooks/pre-commit`.
- Work on `main`, one commit per task, explicit pathspec (zsh array `F=(...)`, `"${F[@]}"`). No `git stash` / `checkout` / `reset`. Do not push; do not bump the version.
- `/run` asks nothing and waits for no one (ADR-0018). The version notice is text in its reports; it is never a blocker or a question.
- The setup entries are user-only. The model never starts one. `refresh` is a mode of the existing entry.
- Skills state acceptance, not method. Never hard-code a model name.
- A rule stated in more than one file is a registered clause (`shared/seam-contracts/clauses.json`; `check_clauses.py --hashes` prints stamps). Changing an authority text means restamping every copy. Insert clause entries as text; never rewrite the file with `json.dumps`.
- Every bash block in a run template is marked `snippet:` (and executed by `test_template_snippets.py`) or `illustrative:` with a reason.
- Pi skill text is written in Chinese, like the file it is in. Codex and Claude text is English, except `claude/meta-skill/commands/setup.md`, which is Chinese.
- `pi/meta-skill/scripts` and `codex/meta-skill/scripts` are symlinks to `claude/meta-skill/scripts`. The script lives once.
- The stamp holds no absolute path and no timestamp, except `host_root` on Pi (see Task 2).

## Review Focus

1. A project bootstrapped before the stamp existed → `status` reports `unstamped`. On Claude the session hook still tells the user about `refresh`. `refresh` works when the project is at contract 1 and writes the first stamp (Tasks 2, 3).
2. The adapter cannot be found at `/run` (uninstalled, registry unreadable, another machine) → no notice, exit 0, the run proceeds (Task 2).
3. The plan contract differs, or the new validators reject the existing plan, or a new validator crashes → `refresh` copies nothing. Every project file is byte-identical before and after (Task 3).
4. On Claude the plugin was updated while the session stayed open → `refresh` refuses with `stale_session` instead of answering `current` from the old plugin directory (Task 3).
5. A copy that fails halfway → the files already replaced are restored. The project is left as it was (Task 1).

## Plan review rulings (two independent reviews, 2026-11-30)

Both reviewers found the first draft unsound. Each ruling below was checked against the code.

- **Old projects never see a notice** (both, Critical). Accepted.
  - The notice moves before the readiness preflight, and into the blocked-run message.
  - Claude gets a `SessionStart` hook, which reaches unstamped projects.
  - Codex and Pi projects bootstrapped before this release learn of `refresh` from the release note only. That limit is stated in `CLAUDE.md`.
- **Same-session stale plugin on Claude** (Opus, Critical). Accepted. The script compares its own root with `installed_plugins.json` and refuses with `stale_session`.
- **Validator delta proves no compatibility** (both, Critical). Accepted.
  - An explicit `PLAN_CONTRACT` integer is the primary rule.
  - The validator check stays as the second rule, and is made stricter and simpler: the new `validate_bootstrap.py` must pass outright.
- **Codex layout** (both, Important). Accepted.
  - `host_root` is the bundle.
  - `--canonical-root` is required for Codex and Pi.
  - The Codex version is read from `metadata.version`.
- **`check_product_summary.py`** (both). Its source is outside the roots and it is copied only when product inference is emitted. It stays a bootstrap instruction and is exempted by name in the template-path test.
- **Candidate validator crash, timeout or no JSON** (both). Accepted: refusal.
- **Clause `run-entry-rendered`** (both). Accepted: restamped in Task 1.
- **Tests on stand-ins only** (both). Accepted.
  - Tests use the real repo trees as adapters.
  - One test refreshes a project that carries the pre-0.38.0 readiness rule and then passes readiness.
- **Staging and rollback** (Codex). Accepted in the small form: back up each replaced file, restore on failure.
- **Absolute path in the stamp** (both, Minor). Accepted. Claude and Codex are located through their registries; only Pi records a path.
- **`in-flight-wave.json`** (Opus, Minor). Accepted: `refresh` refuses while it exists.
- **"Can the candidate resume?" check** (Codex): a workflow with repair loops and no ledger passes, then the new driver refuses dispatch. Not built. The driver's refusal names the reason, and a state-format change is what `PLAN_CONTRACT` is for. Cost if wrong: a refresh that succeeds and a next run that stops with a ledger message.
- **Newly detected environment blockers** (Codex) wrongly refusing. Not built: the refusal lists each blocker with its action, so the user fixes the environment and refreshes again.

---

### Task 1: `runtime_install.py` — one file list, an install, a stamp

**Files:**
- Create: `claude/meta-skill/scripts/orchestrator/runtime_install.py`
- Test: `claude/meta-skill/tests/unit/test_runtime_install.py`
- Modify: `claude/meta-skill/skills/bootstrap/SKILL.md`:
  - Step 4's render instruction (inside clause `run-entry-rendered`, about lines 736–751);
  - Step 6.2 (the `cp` list becomes one command; the "Why copy?" note stays).
- Modify: `pi/meta-skill/skills/bootstrap/SKILL.md` (§3 list → the command; the render line near line 45).
- Modify: `codex/meta-skill/skills/bootstrap.md` (the copy and "materialize" instructions; the render line near line 200) and `codex/meta-skill/execution-playbook.md:36-42`.
- Modify: `CLAUDE.md` (the `.allforai/bootstrap/` listing gains `runtime-install.json`).

**Interfaces:**
- CLI: `python3 <host_root>/scripts/orchestrator/runtime_install.py install --host {claude,codex,pi} --host-root <dir> [--canonical-root <dir>] <project_root>`
  - `host_root` is the adapter's own root: the Claude plugin root, the Codex bundle (the folder holding `AGENTS.md`, `scripts/`, `knowledge/`), or the Pi package root.
  - `canonical_root` is the Claude tree. On Claude it defaults to `host_root`. On Codex and Pi it is required (a source checkout's `claude/meta-skill`, or `<host_root>/canonical`); omitting it is a refusal.
- Sources:
  - scripts come from `<host_root>/scripts/`;
  - the run template is `<host_root>/knowledge/orchestrator-template.md`;
  - protocols and the Claude run engine come from `<canonical_root>/knowledge/`;
  - the Codex `flow-template.py` comes from `<host_root>/knowledge/`.
- `MANIFEST` (module constant, the single list). Destinations are relative to the project:
  - Every file Step 6.2 copies today → `.allforai/bootstrap/scripts/` (`engine/evidence.py` and `engine/identity.py` → `scripts/engine/`), plus `runtime_install.py` itself.
  - `input-freshness.md`, `diagnosis.md`, `learning-protocol.md`, `feedback-protocol.md` → `.allforai/bootstrap/protocols/`.
  - Host `claude`: `knowledge/run-engine/run-engine.workflow.js` → `.allforai/bootstrap/run-engine/`.
  - Host `codex`: `knowledge/flow-template.py` → `.allforai/codex/flow.py` (a byte copy; `codex/meta-skill/tests/unit/test_bootstrap_scope.py:186` already pins that).
  - Run entry, rendered with `render_run_entry.body` (import it):
    - `.claude/commands/run.md`, with `${CLAUDE_PLUGIN_ROOT}` → `host_root`;
    - `.codex/commands/run.md`;
    - `.pi/skills/run/SKILL.md`.
- `CONDITIONAL = {"check_product_summary.py"}`: named by the Codex and Pi templates, copied by bootstrap only when product inference is emitted, and never in the manifest.
- `PLAN_CONTRACT = 1` (module constant). It is what a refresh may not cross (Task 3).
- Stamp `.allforai/bootstrap/runtime-install.json`:
  `{"schema_version": 1, "host": str, "plugin_version": str, "plan_contract": int, "files": {"<dest>": "<sha256>"}}`.
  Pi adds `"host_root": str`.
- `adapter_version(host, host_root) -> str | None` reads:
  - `claude`: `.claude-plugin/plugin.json` `version`;
  - `codex`: the first `version:` inside the `SKILL.md` frontmatter (it is nested under `metadata:`);
  - `pi`: `package.json` `version`.
- Copy procedure:
  1. Check every source exists.
  2. Write each new file beside its destination under a temporary name.
  3. Move each into place, keeping the replaced file as a backup.
  4. Write the stamp last through a temp file and `replace`.
  5. On any exception after the first move, restore every backup and remove files that did not exist before. The project is left as it was.
- Receipt on stdout: `{"status": "installed", "plugin_version", "plan_contract", "files": <count>}`. A refusal prints `{"status": "refused", "reason"}` and exits 1.
- `status <project_root>`, the part with no adapter needed, prints `{"status": "stamped"|"unstamped"|"modified", "plugin_version": str|null, "modified": [dest...]}` and always exits 0. An unreadable stamp is `unstamped`.

- [ ] **Step 1: Write the failing tests.**
  - Adapters are the real repo trees, used read-only:
    - `claude/meta-skill`;
    - `codex/meta-skill` with canonical `claude/meta-skill`;
    - `pi/meta-skill` with canonical `claude/meta-skill`.
  - A helper `mutable_adapter(tmp_path, host)` copies a tree (following the `scripts` symlink) for the tests that must change it.
  - The project is a temp dir with `.allforai/bootstrap/workflow.json`.
  - Tests:
    - `test_install_copies_every_manifest_file_and_writes_the_stamp` (three hosts):
      - the receipt status is `installed`;
      - every dest exists;
      - the stamp's `files` keys equal the dests, and each hash equals the file's sha256;
      - `plugin_version` equals the adapter's version file;
      - `plan_contract == 1`;
      - the stamp has no `host_root` on claude and codex, and no key holding a timestamp.
    - `test_the_run_entry_is_the_templates_body`: `render_run_entry.py <template> <entry> --check` exits 0 for each host.
    - `test_codex_and_pi_need_a_canonical_root`: without `--canonical-root` → exit 1, `refused`, nothing written.
    - `test_a_missing_source_refuses_before_anything_is_copied`: a mutable adapter with one source deleted → exit 1, no dest and no stamp.
    - `test_a_copy_that_fails_halfway_leaves_the_project_as_it_was`: install once; make one destination's parent read-only so its move fails, and change two adapter files; install again → exit 1, and a sha256 of every project file equals the one taken before.
    - `test_status_without_a_stamp_is_unstamped`, `test_status_survives_an_unreadable_stamp` (`{not json` → `unstamped`, exit 0).
    - `test_status_names_a_locally_edited_copy`: append a byte to one copied script → `modified` deep-equals `[that dest]`.
    - `test_every_project_local_path_the_run_templates_name_is_installed`: for each real run template, every `.allforai/bootstrap/(scripts|protocols|run-engine)/<file>` it mentions is a manifest dest for that host or is in `CONDITIONAL`.
    - `test_the_bootstrap_entries_call_the_installer_and_keep_no_copy_list`:
      - each of the three bootstrap entry files contains `runtime_install.py install`;
      - none contains a line matching `cp \$\{CLAUDE_PLUGIN_ROOT\}/scripts/`;
      - the Pi file has no line starting ``- `scripts/orchestrator/``.
- [ ] **Step 2: Run** `python3 -m pytest claude/meta-skill/tests/unit/test_runtime_install.py -q`.
  Expected: FAIL (script missing).
- [ ] **Step 3: Implement** the script.
  Before finalizing the manifest, read Pi §3 and the Codex bootstrap file and add any unconditional file they name that Step 6.2 does not. Ledger each addition.
- [ ] **Step 4: Replace the three copy instructions and the three render instructions** with the command for that host and one sentence of acceptance: the receipt says `installed`, otherwise bootstrap stops.
  - The `--check` validation lines stay.
  - Update the `run-entry-rendered` authority text to say the installer renders the entry, and restamp its copies.
  - The Codex `flow.py` behaviour rules stay; only "materialize" changes.
  - The conditional `check_product_summary.py` instruction stays where it is.
- [ ] **Step 5: Run** the new test file, `test_render_run_entry.py` (both copies), `test_template_snippets.py`, `python3 -m pytest pi/meta-skill/test_contract.py codex/meta-skill/tests -q`, `python3 shared/seam-contracts/check_clauses.py` and `python3 claude/meta-skill/scripts/orchestrator/validate_meta_contracts.py`.
  Expected: all pass. A contract test that pinned a removed list line is changed to pin the command; ledger it.
- [ ] **Step 6: Commit** with the message `feat(meta-skill): 项目里的脚本和引擎由一个安装脚本复制，并记下版本和每个文件的指纹`.

### Task 2: Telling the user the copies are older; feedback carries the version

**Files:**
- Modify: `runtime_install.py` (`status` learns to find the adapter).
- Modify: `claude/meta-skill/scripts/orchestrator/record_meta_skill_feedback.py`.
- Modify: the three run templates. The preflight section is clause `run-preflight-readiness`: authority in the Claude template, stamped copies in Codex and Pi.
- Modify: `shared/seam-contracts/clauses.json` only if a new clause is needed (prefer extending `run-preflight-readiness` and restamping).
- Create: `claude/meta-skill/hooks/runtime-notice.sh`; modify `claude/meta-skill/hooks/hooks.json` (a `SessionStart` entry).
- Modify: `claude/meta-skill/tests/unit/test_template_snippets.py` (`EXECUTED` gains `runtime-status`).
- Test: `test_runtime_install.py`, `test_template_snippets.py`, and the feedback test file (`grep -l record_meta_skill_feedback claude/meta-skill/tests/unit`).

**Interfaces:**
- `status [--host H --host-root <dir>] <project_root>` output gains `"adapter_version": str|null` and `"notice": str|null`.
- Finding the adapter when no `--host-root` is given, by the stamp's `host`:
  - `claude`: `${CLAUDE_CONFIG_DIR:-~/.claude}/plugins/installed_plugins.json`, the first `plugins` key starting `meta-skill@`, its entry's `version`.
  - `codex`: `${CODEX_HOME:-~/.codex}/skill-bundles/meta-skill/SKILL.md`, through `adapter_version`.
  - `pi`: the stamp's `host_root`, through `adapter_version`.
  - Anything missing or unreadable → `adapter_version` is `null`.
- With `--host-root` (the hook's path), the version is read from that root and the host is the argument, so an unstamped project can be answered.
- Version order: the tuple of every integer in the string (`0.38.0-codex.2` → `(0, 38, 0, 2)`).
- `notice` is set when:
  - the adapter version is higher than the stamped one; or
  - the project is unstamped, an adapter version is known, and `.allforai/bootstrap/workflow.json` exists.

  It is `null` otherwise.
- Notice text, with `<entry>` per host: `/meta-skill:setup refresh` (claude), `setup refresh` through the meta-skill command router (codex), `/skill:setup refresh` (pi).
  - Stamped: `"Project copies are meta-skill <stamped>; the installed plugin is <adapter>. Run <entry> to update them."`
  - Unstamped: `"This project's copied scripts carry no version; the installed plugin is <adapter>. Run <entry> to update them."`
- Always exits 0; never raises.
- `record_feedback`: when `version` is `None`, use the stamp's `plugin_version`; `unknown` when there is no stamp.
- Template rule (same in all three): a `<!-- snippet:runtime-status -->` block running `python3 .allforai/bootstrap/scripts/runtime_install.py status .`, placed before the readiness preflight. The text:
  - A non-null `notice` is shown to the user at once, and repeated verbatim in whichever report ends the run, including the report of a run the preflight stopped.
  - `modified` copies are listed the same way.
  - It never blocks, delays or asks.

  The preflight-stop message's list of remedies gains the refresh entry.
- Hook `runtime-notice.sh`: exits 0 silently unless `./.allforai/bootstrap/workflow.json` exists. Otherwise it runs `status --host claude --host-root "$CLAUDE_PLUGIN_ROOT" .` and prints the `notice` when it is non-null. It must never fail the session (any error → exit 0, no output).

- [ ] **Step 1: Write the failing tests.**
  - `test_status_notices_a_newer_adapter` (three hosts). Build the host's registry in a temp home:
    - claude: an `installed_plugins.json` under a temp `CLAUDE_CONFIG_DIR`, with version `9.0.0`;
    - codex: a temp `CODEX_HOME` with `skill-bundles/meta-skill/SKILL.md` at `9.0.0-codex.1`;
    - pi: a mutable adapter whose `package.json` is bumped after install.

    Assert the `notice` names both versions and the host's entry.
  - `test_status_says_nothing_when_the_adapter_is_missing_equal_or_older`: three cases → `notice is None`, exit 0.
  - `test_a_suffix_only_bump_is_newer`: `0.38.0-codex.1` stamped, `0.38.0-codex.2` installed → notice not null.
  - `test_an_unstamped_bootstrapped_project_is_told_about_refresh`: `status --host claude --host-root <claude tree>` on a project with a workflow and no stamp → notice contains `carry no version`. The same project without `workflow.json` → `None`.
  - `test_feedback_takes_its_version_from_the_stamp`: the body contains `Meta-skill version: <stamped>`; without a stamp it contains `unknown`.
  - `test_runtime_status_snippet_runs_in_an_installed_project` (in `test_template_snippets.py`, three templates): install from the real tree, execute the snippet, and assert stdout is JSON whose `status == "stamped"` and whose `plugin_version` equals the adapter's.
  - `test_the_status_snippet_comes_before_the_preflight`: in each template the `snippet:runtime-status` marker's offset is smaller than the readiness preflight command's.
  - `test_the_session_hook_speaks_only_in_a_bootstrapped_project`: run `runtime-notice.sh` with `CLAUDE_PLUGIN_ROOT` set to the real tree, in three places:
    - an empty dir → no output;
    - a project stamped at the current version → no output;
    - an unstamped bootstrapped project → output contains `setup refresh`.

    Exit 0 each time. Also with `CLAUDE_PLUGIN_ROOT` pointing nowhere → exit 0, no output.
- [ ] **Step 2: Run** the three test files.
  Expected: the new tests fail (no `notice` key, body says `unknown`, snippet and hook missing).
- [ ] **Step 3: Implement** the script changes, the feedback default, the hook and its registration.
  Then the template text: authority in the Claude template, restamped copies in Codex and Pi.
- [ ] **Step 4: Run** the three test files, `check_clauses.py`, `python3 -m pytest pi/meta-skill/test_contract.py codex/meta-skill/tests -q`, and the existing hook test if there is one (`grep -rl user-only-skills claude/meta-skill/tests`).
  Expected: all pass.
- [ ] **Step 5: Commit** with the message `feat(meta-skill): 项目副本比插件旧时告诉用户（/run 开跑前、Claude 会话开始时）；反馈自动带上版本号`.

### Task 3: `refresh` — new scripts and engine without re-planning

**Files:**
- Modify: `runtime_install.py` (`refresh`).
- Modify: `claude/meta-skill/commands/setup.md` (Chinese), `codex/meta-skill/commands/setup.md`, `pi/meta-skill/skills/setup/SKILL.md` (Chinese): a `refresh` mode, routed before the capability checks like `update` and `impact`.
- Create: `docs/adr/0022-runtime-refresh-without-replanning.md`.
- Modify: `CLAUDE.md`:
  - the upgrade paragraph;
  - the "Recommended Workflow" block;
  - a rule in "Tests" about `PLAN_CONTRACT`.
- Test: `test_runtime_install.py`.

**Interfaces:**
- CLI: `runtime_install.py refresh --host H --host-root <dir> [--canonical-root <dir>] <project_root>`. Every outcome is one JSON object on stdout. Exit 0 for `refreshed` and `current`, 1 otherwise.
- Checks, in order. The first that fails ends the command with nothing copied:
  1. No `.allforai/bootstrap/workflow.json` → `{"status": "refused", "reason": "not bootstrapped"}`.
  2. `.allforai/bootstrap/in-flight-wave.json` exists → `refused`, reason: a run is in progress or was interrupted; finish or recover it first.
  3. Host `claude` only: the version in `host_root` differs from the registry's (Task 2 lookup) → `{"status": "stale_session", "loaded_version", "installed_version"}`. A registry that cannot be read does not refuse.
  4. Plan contract.
     - The project's contract is the stamp's `plan_contract`.
     - An unstamped project is contract 1 exactly when `.allforai/bootstrap/scripts/record_transition.py` exists (shipped since 0.37.0).
     - Otherwise, or when it differs from `PLAN_CONTRACT` → `{"status": "needs_bootstrap", "reason": "plan_contract", "project_contract", "plugin_contract"}`.
  5. Validators, run as `python3 -B` with the project as cwd and a 300-second timeout each:
     - **`validate_bootstrap.py`:** the adapter's `validate_bootstrap.py .allforai/bootstrap/` must print JSON with `passed: true`. Otherwise → `needs_bootstrap`, reason `validate_bootstrap`, with its `errors`.
     - **Readiness:** the adapter's and the project's own `validate_unattended_readiness.py .` (no `--write-report`) are both run. Blockers are counted per `(code, node_id or "")`. Any key the adapter reports more times than the project's copy → `needs_bootstrap`, reason `readiness`, with `new_blockers: [{"code", "node_id", "message", "action"}]`.
     - **Unreadable output:**
       - a project copy that is missing or prints no JSON counts as reporting nothing;
       - an adapter validator that crashes, times out or prints no JSON → `{"status": "refused", "reason": "validator_failed", "detail"}`.
  6. Run the Task 1 copy procedure.
     - Result: `{"status": "refreshed", "from_version": str|null, "to_version": str, "changed": [dest...], "overwritten_local_edits": [dest...]}`.
     - `changed` never lists the stamp itself.
     - `overwritten_local_edits` lists dests that were `modified` against the old stamp.
     - When no file would change and the stamp already matches → `{"status": "current", "plugin_version"}` and the stamp file's bytes are untouched.
- Setup mode text (acceptance, not method). Run the command for this host from the current adapter root and report by status:
  - `refreshed`: the two versions and what changed.
  - `needs_bootstrap`: this version changes planning rules; list what is new with its action, and say the interactive bootstrap is needed. Never start it.
  - `stale_session`: tell the user to restart and run it again.
  - `refused`: give the reason.
  - `current`: say so.

  Never edit a copied file by hand. Never run the copy when the command refused.
- `CLAUDE.md` rule: a release whose upgrade note says a project must rerun `/bootstrap` for the new engine or scripts to work with its existing plan or state (a changed record format, script argument, required field) increments `PLAN_CONTRACT` in the same commit. A release that only fixes behaviour does not.
- ADR content:
  - the two-rule decision and why the validator comparison alone is not enough (both reviews);
  - what refresh does not cover: node-spec text and capability knowledge (`/setup impact` names the nodes); a ledger the new driver cannot prove;
  - the stamp shape;
  - how each host locates its adapter;
  - the first-release limit: Codex and Pi projects bootstrapped earlier get no notice until refreshed once.

- [ ] **Step 1: Write the failing tests.** Use real trees as adapters. For "a new rule" cases use a mutable adapter and append a rule to its validator copy (a few lines that add one error or blocker), so the real argument forms and imports are exercised.
  - `test_refresh_delivers_the_readiness_fix_to_a_project_with_the_old_rule` (the motivating case):
    - Build the deadlock fixture of `test_external_change_recovery.py::test_a_node_whose_latest_attempt_failed_is_not_kept_from_rerunning_by_its_stale_evidence`.
    - Install from the real tree. In the project's copy of `validate_unattended_readiness.py` replace `("superseded", "failed")` with `("superseded",)`, and fix the stamp hash for it.
    - Assert the project's own readiness reports `stale_evidence`.
    - Bump the mutable adapter's version and refresh → `refreshed`. The project's readiness copy no longer reports `stale_evidence`. `transition_log` and every file outside the manifest are byte-identical.
  - `test_refresh_refuses_when_the_plan_contract_differs`: a stamp with `plan_contract: 0` → exit 1, `needs_bootstrap`, reason `plan_contract`, project files byte-identical.
  - `test_an_unstamped_project_needs_the_0_37_marker`:
    - hand-copied scripts with `record_transition.py` → `refreshed`, `from_version is None`, the stamp exists;
    - without it → `needs_bootstrap`.
  - `test_refresh_refuses_when_the_new_bootstrap_validator_rejects_the_plan`: an adapter whose `validate_bootstrap.py` reports one extra error → `needs_bootstrap`, reason `validate_bootstrap`, byte-identical.
  - `test_refresh_refuses_a_blocker_the_current_copy_does_not_report`: an adapter readiness with an extra blocker `new_rule` → `new_blockers[0]["code"] == "new_rule"`, byte-identical.
  - `test_refresh_counts_blockers_under_the_same_key`: the project's copy reports one `stale_evidence` for node `a`, the adapter reports two → refused.
  - `test_refresh_ignores_blockers_the_current_copy_already_reports` → `refreshed`.
  - `test_a_crashing_new_validator_is_a_refusal_not_a_pass`: an adapter readiness that raises → `refused`, reason `validator_failed`, byte-identical.
  - `test_refresh_leaves_no_bytecode_behind`: after a refused and after a successful refresh, no `__pycache__` exists under the project.
  - `test_refresh_is_refused_while_a_wave_is_open`: write `in-flight-wave.json` → `refused`.
  - `test_refresh_from_a_stale_claude_session_is_refused`: the registry says `9.0.0`, `host_root` is the real tree → `stale_session` with both versions. With no registry → proceeds.
  - `test_refresh_names_local_edits_it_overwrote`, `test_refresh_with_nothing_to_do_is_current` (stamp bytes unchanged), `test_refresh_without_a_bootstrap_is_refused`.
  - `test_the_setup_entries_offer_refresh`: each of the three setup files contains `runtime_install.py refresh`, `needs_bootstrap` and `stale_session` (the last on claude only).
  - `test_refresh_works_from_each_real_host_layout` (codex and pi with `--canonical-root`): install, change one file in a mutable adapter, refresh → `refreshed`.
- [ ] **Step 2: Run** `python3 -m pytest claude/meta-skill/tests/unit/test_runtime_install.py -q`.
  Expected: the new tests fail (no `refresh` subcommand).
- [ ] **Step 3: Implement** `refresh`. Then the three setup modes, the ADR, and the `CLAUDE.md` edits.
- [ ] **Step 4: Run** the test file, `validate_meta_contracts.py`, `python3 -m pytest pi/meta-skill/test_contract.py codex/meta-skill/tests -q`, then the whole `python3 -m pytest claude/meta-skill/tests/unit -q` once.
  Expected: all pass.
- [ ] **Step 5: Commit** with the message `feat(meta-skill): setup refresh 只换脚本和引擎、不重新规划；新版本改了规划规则时拒绝并说明`.

---

**After the tasks:** the version bump, the release wording and the push wait for the user. A thought-test (思维测试) of the three setup entries and the run-template notice is worth running before release. The tests above pin the script, not whether a model follows the new prose.

**Out of scope:**
- refreshing node-specs or capability knowledge;
- a read-only "can the new driver resume this state" check;
- telling environment blockers from planning blockers;
- the hook check "plugin files changed but the version was not bumped" (expert item 8);
- a notice for Codex and Pi projects bootstrapped before this release (they have no status snippet until refreshed once).
