---
status: accepted
---

# A project's copied runtime carries its version, and can be refreshed without re-planning

`/run` executes project-local copies of the orchestrator scripts, the protocols, the run engine and the run entry. They were copied from three hand-kept lists and carried no version. Nothing could say a project was running old copies, feedback reports said "version unknown", and every fix needed a full interactive `/bootstrap` to reach a project. Version 0.38.0 fixed a readiness deadlock, and the project it was blocking could only get the fix by re-planning.

## Decision

**A. One installer owns the list.** `runtime_install.py` holds the manifest of what a project gets on each host, copies it, renders the run entry, and writes `.allforai/bootstrap/runtime-install.json`: `host`, `plugin_version`, `plan_contract` and a sha256 per file. The stamp holds no timestamp and no absolute path, with one exception: Pi records its package root, because Pi has no registry to find the package through later. The three bootstrap entries call the installer and keep no list of their own.

**B. `status` is advice.** It never blocks, asks or fails. `/run` calls it before the readiness preflight, and repeats a non-null notice in whichever report ends the run, including a preflight stop. On Claude a plugin `SessionStart` hook calls it too; the plugin knows its own root there, so a project bootstrapped before the stamp existed is told as well. The installed version is found through the host's own record: Claude's `installed_plugins.json`, Codex's `skill-bundles/meta-skill`, Pi's recorded package root.

**C. A refresh is allowed by two rules, and both must hold.**

1. *The plan contract matches.* `PLAN_CONTRACT` is an integer in the installer. A release increments it when a project must rerun `/bootstrap` for the new engine or scripts to work with its existing plan or state: a changed record format, script argument or required field. An unstamped project is contract 1 exactly when it has its host's marker: `record_transition.py` on Claude and Pi (shipped since 0.37.0), `repair_authorization.py` on Codex, which records transitions in `flow.py` and never copied the other.
2. *The new validators accept the existing plan.* The new `validate_bootstrap.py` must pass outright. The new readiness check is compared with the project's own copy, counted per blocker code and node, because a project being refreshed is often legitimately blocked: only a blocker the current copy does not report is new. A new validator that crashes, times out or prints no verdict is a refusal.

The second rule alone is not enough. Both independent reviews of the plan showed that validators cannot see an engine and a plan that no longer fit: old copies are a consistent set, and the upgrade notes in `CLAUDE.md` show that compatibility had relied on plan and engine moving together. The contract number is where a release says that they must.

**D. A refused refresh changes nothing.** It also refuses while a wave is open, and on Claude when the session loaded an older plugin than the one installed (`stale_session`); a registry older than what is loaded, as in a development session, is not that. `status` asked by one host's adapter says nothing about a project stamped by another host. The copy replaces every file or none: a failure puts back what it replaced.

## What refresh does not cover

- Node-spec text and capability knowledge. They change only at `/bootstrap`; `setup impact` names the nodes.
- Whether the new driver can resume the existing state. A workflow with repair loops and no ledger passes both rules, and the new driver then refuses dispatch and says why.
- Telling an environment blocker from a planning blocker. A newly detected missing tool refuses the refresh; the refusal lists its action.
- Codex and Pi projects bootstrapped before this release get no notice until they are refreshed once: their run entry has no status call and nothing else runs in the project.
