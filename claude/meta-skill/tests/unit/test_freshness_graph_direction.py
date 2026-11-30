"""Invalidation travels the way the flow does.

A node's `source_inputs` are what it reads to produce its own work. When they
reach into the write scope of a node that depends on it, the graph is inverted:
delivering that work stales the node that planned it, the planner sits behind a
freeze a run may not reopen, and neither can publish again. Planning refuses the
inversion as `inverted_source_inputs`; the engine, which also meets plans written
before that refusal existed, declines to deadlock on one — a path covered by a
transitive consumer's declared `parallel_write_scopes` does not invalidate its
planner. Only that declaration exempts, and only downstream: a node cannot exempt
its own inputs, and an undeclared write scope exempts nothing.
"""
import json
import sys

import pytest

from .test_bootstrap_scope import (ATTENTION_CONTRACT_BODY, REF, REQUIREMENTS, confirm_plan, project,
                                   publish_contract, write)
from .test_freshness_admission_corrections import _artifacts, _bootstrap, NODE, WORKFLOW
from .test_evidence_freshness import invoke as freshness_invoke
from ..module_isolation import load

DOWNSTREAM = "ship-export"
# The engine meets plans the planner refuses: a workflow written before that refusal
# existed is what the exemption is for, so these publish against a plain contract check
# rather than the plan gate that now rejects the inversion outright.
LEGACY_CHECK = [sys.executable, "-c", "import json; json.load(open('.allforai/bootstrap/workflow.json'))"]


def _consumer(root, *, write_scopes):
    """Add a node that depends on NODE and declares what it writes."""
    node = {"node_id": DOWNSTREAM, "goal": "Ship the export NODE planned",
            "capability": "implement", "hard_blocked_by": [NODE],
            "exit_artifacts": [".allforai/bootstrap/shipped.json"],
            "source_inputs": ["orders.py"], "requirement_refs": [REF],
            "responsibilities": ["implementation"], "decision_inputs": [REQUIREMENTS]}
    if write_scopes is not None:
        node["parallel_write_scopes"] = write_scopes
    workflow = json.loads((root / WORKFLOW).read_text())
    workflow["nodes"] = [n for n in workflow["nodes"] if n.get("node_id") != DOWNSTREAM]
    workflow["nodes"].append(node)
    write(root, WORKFLOW, workflow)
    confirm_plan(root, reason="Presented the delivery node with the plan")
    (root / ".allforai/bootstrap/node-specs" / (DOWNSTREAM + ".md")).write_text(
        "---\n" + json.dumps(node) + "\n---\n" + ATTENTION_CONTRACT_BODY)


def _deliver(root):
    """The delivery edits the product source it is responsible for."""
    (root / "orders.py").write_text("def export(account):\n    return [account]\n", encoding="utf-8")


def test_declared_downstream_write_scope_does_not_stale_its_planner(tmp_path):
    project(tmp_path, confirmed=True)
    _consumer(tmp_path, write_scopes=["orders.py"])
    publish_contract(tmp_path, verification_command=LEGACY_CHECK)

    _deliver(tmp_path)

    # Only the contract is published here, so the node is still owed its evidence;
    # what the delivery must not do is show up as changed input on the node that planned it.
    checked = _artifacts(tmp_path, NODE)
    assert checked["freshness"]["admission"] == "declared"
    assert "files" not in checked["freshness"]["diff"], checked["freshness"]["diff"]


def test_new_files_inside_a_declared_downstream_scope_are_not_unmapped_input(tmp_path):
    """A delivery that creates product source nobody declared as an input is still
    inside the scope its consumer declared, so the planner's whole-tree snapshot must
    not report it as an unmapped change and downgrade the planner to uncertain."""
    project(tmp_path, confirmed=True)
    (tmp_path / "src").mkdir()
    _consumer(tmp_path, write_scopes=["src/**"])
    publish_contract(tmp_path, verification_command=LEGACY_CHECK)

    (tmp_path / "src" / "scheduler.py").write_text("def due():\n    return []\n", encoding="utf-8")

    checked = _artifacts(tmp_path, NODE)
    assert checked["freshness"]["status"] != "uncertain", checked["freshness"]
    assert "src/scheduler.py" not in checked["freshness"].get("diff", {}).get("files", {}), checked["freshness"]


def test_undeclared_write_scope_exempts_nothing(tmp_path):
    project(tmp_path, confirmed=True)
    _consumer(tmp_path, write_scopes=None)
    publish_contract(tmp_path, verification_command=LEGACY_CHECK)

    _deliver(tmp_path)

    checked = _artifacts(tmp_path, NODE)
    assert checked["freshness"]["status"] == "stale", checked["freshness"]
    assert "orders.py" in checked["freshness"]["diff"]["files"], checked["freshness"]["diff"]


def test_a_node_cannot_exempt_its_own_inputs(tmp_path):
    """The exemption follows the graph, never a node's claim about itself."""
    project(tmp_path, confirmed=True)
    workflow = json.loads((tmp_path / WORKFLOW).read_text())
    node = next(n for n in workflow["nodes"] if n["node_id"] == NODE)
    node["parallel_write_scopes"] = ["orders.py"]
    write(tmp_path, WORKFLOW, workflow)
    (tmp_path / ".allforai/bootstrap/node-specs" / (NODE + ".md")).write_text(
        "---\n" + json.dumps(node) + "\n---\n" + ATTENTION_CONTRACT_BODY)
    publish_contract(tmp_path, verification_command=LEGACY_CHECK)

    _deliver(tmp_path)

    checked = _artifacts(tmp_path, NODE)
    assert checked["freshness"]["diff"]["files"] == {"orders.py": "changed"}, checked["freshness"]["diff"]


def test_planning_refuses_the_inversion(tmp_path):
    project(tmp_path, confirmed=True)
    _consumer(tmp_path, write_scopes=["orders.py"])

    code, errors = _bootstrap(tmp_path)

    assert code == 1
    inverted = [e for e in errors if e.startswith("inverted_source_inputs:")]
    assert inverted, errors
    assert NODE in inverted[0] and DOWNSTREAM in inverted[0] and "orders.py" in inverted[0]


def test_a_plan_that_reads_what_nobody_writes_downstream_is_accepted(tmp_path):
    project(tmp_path, confirmed=True)
    _consumer(tmp_path, write_scopes=["shipping/**"])

    code, errors = _bootstrap(tmp_path)

    assert not [e for e in errors if e.startswith("inverted_source_inputs:")], errors
    assert code in (0, 1)  # unrelated fixture errors stay this test's business only if they name us


def test_the_inventory_leaves_out_what_the_project_ignores(tmp_path):
    """A build output is the project saying it generates the file, not product source."""
    import subprocess

    project(tmp_path, confirmed=True)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("ios/\n", encoding="utf-8")
    generated = tmp_path / "ios" / "Pods"
    generated.mkdir(parents=True)
    (generated / "Generated.xcconfig").write_text("BUILT=1\n", encoding="utf-8")

    freshness = load("evidence_freshness")
    tree = freshness.source_tree(tmp_path)

    assert "orders.py" in tree
    assert not [p for p in tree if p.startswith("ios/")], sorted(tree)


def test_a_path_the_project_starts_ignoring_is_reclassified_not_changed(tmp_path):
    """Recorded state outlives a change in what the project calls product source."""
    import subprocess

    project(tmp_path, confirmed=True)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "out.txt").write_text("built\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("kept\n", encoding="utf-8")
    publish_contract(tmp_path, verification_command=LEGACY_CHECK)

    (tmp_path / ".gitignore").write_text("build/\n", encoding="utf-8")
    _, checked = freshness_invoke(tmp_path, "check")
    # .gitignore itself is a new undeclared file and is reported; what left the
    # inventory without leaving the disk is not a change anyone has to decide.
    assert "build/out.txt" not in checked["uncertain_inputs"], checked["uncertain_inputs"]

    (tmp_path / "notes.txt").unlink()
    _, checked = freshness_invoke(tmp_path, "check")
    assert "notes.txt" in checked["uncertain_inputs"], checked["uncertain_inputs"]


def test_an_ignored_output_that_was_also_deleted_is_reclassified_not_removed(tmp_path):
    """Ignoring an output directory and cleaning it out is one decision, not a source removal."""
    import subprocess

    project(tmp_path, confirmed=True)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "out.txt").write_text("built\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("kept\n", encoding="utf-8")
    publish_contract(tmp_path, verification_command=LEGACY_CHECK)

    (tmp_path / ".gitignore").write_text("build/\n", encoding="utf-8")
    (tmp_path / "build" / "out.txt").unlink()
    (tmp_path / "notes.txt").unlink()
    _, checked = freshness_invoke(tmp_path, "check")
    assert "build/out.txt" not in checked["uncertain_inputs"], checked["uncertain_inputs"]
    assert "notes.txt" in checked["uncertain_inputs"], "a removed file the project does not ignore is still reported"


def test_a_hosts_generated_entry_points_are_not_product_source(tmp_path):
    """`.pi/skills/run/SKILL.md` is the flow writing down how to run itself."""
    project(tmp_path, confirmed=True)
    for host in (".claude/commands", ".codex/commands", ".pi/skills/run"):
        (tmp_path / host).mkdir(parents=True)
        (tmp_path / host / "run.md").write_text("generated entry point\n", encoding="utf-8")

    tree = load("evidence_freshness").source_tree(tmp_path)

    assert "orders.py" in tree
    assert not [p for p in tree if p.startswith((".claude/", ".codex/", ".pi/"))], sorted(tree)


def test_a_repository_git_cannot_read_is_undeterminable_not_a_bare_walk(tmp_path, monkeypatch):
    """Losing Git must not silently swap in a different idea of what product source is."""
    import subprocess

    project(tmp_path, confirmed=True)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("ios/\n", encoding="utf-8")
    (tmp_path / "ios").mkdir()
    (tmp_path / "ios" / "Pods.xcconfig").write_text("BUILT=1\n", encoding="utf-8")
    module = load("evidence_freshness")
    assert not [p for p in module.source_tree(tmp_path) if p.startswith("ios/")]

    monkeypatch.setattr(module.subprocess, "run",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("git: command not found")))

    with pytest.raises(ValueError, match="undeterminable"):
        module.source_tree(tmp_path)
