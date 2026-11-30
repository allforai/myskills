"""runtime_install.py: the one list of files a project gets, the stamp that says which
version they came from, and the refresh that replaces them without re-planning
(expert review 2026-11-26, item 7; ADR-0022)."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[4]
CLAUDE = REPO / 'claude/meta-skill'
ADAPTERS = {'claude': CLAUDE, 'codex': REPO / 'codex/meta-skill', 'pi': REPO / 'pi/meta-skill'}
SCRIPT = CLAUDE / 'scripts/orchestrator/runtime_install.py'
ENTRY = {'claude': '.claude/commands/run.md', 'codex': '.codex/commands/run.md',
         'pi': '.pi/skills/run/SKILL.md'}
STAMP = '.allforai/bootstrap/runtime-install.json'
HOSTS = ['claude', 'codex', 'pi']

sys.path.insert(0, str(SCRIPT.parent))
import runtime_install  # noqa: E402


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot(root):
    return {str(p.relative_to(root)): sha(p) for p in sorted(Path(root).rglob('*')) if p.is_file()}


def project(tmp_path):
    root = tmp_path / 'project'
    (root / '.allforai/bootstrap').mkdir(parents=True)
    (root / '.allforai/bootstrap/workflow.json').write_text(json.dumps({'nodes': [], 'transition_log': []}))
    return root


def roots(host, adapter=None):
    args = ['--host', host, '--host-root', str(adapter or ADAPTERS[host])]
    if host != 'claude':
        args += ['--canonical-root', str(CLAUDE)]
    return args


def run(*args, env=None):
    done = subprocess.run([sys.executable, '-B', str(SCRIPT), *map(str, args)], capture_output=True,
                          text=True, env={**os.environ, **(env or {})})
    return done.returncode, json.loads(done.stdout), done


def install(host, root, adapter=None, env=None):
    return run('install', *roots(host, adapter), root, env=env)


def mutable_adapter(tmp_path, host):
    """A private copy of a host's tree (symlinks followed) for tests that change it."""
    target = tmp_path / f'adapter-{host}'
    shutil.copytree(ADAPTERS[host], target, symlinks=False,
                    ignore=shutil.ignore_patterns('__pycache__', 'node_modules', 'tests', '.pytest_cache'))
    return target


def stamp(root):
    return json.loads((root / STAMP).read_text())


# --- install -------------------------------------------------------------------------

@pytest.mark.parametrize('host', HOSTS)
def test_install_copies_every_manifest_file_and_writes_the_stamp(tmp_path, host):
    root = project(tmp_path)
    code, receipt, done = install(host, root)
    assert code == 0, done.stdout + done.stderr
    record = stamp(root)
    dests = runtime_install.destinations(host)
    assert receipt == {'status': 'installed', 'plugin_version': record['plugin_version'],
                       'plan_contract': 1, 'files': len(dests)}
    assert sorted(record['files']) == sorted(dests)
    for dest, digest in record['files'].items():
        assert sha(root / dest) == digest, dest
    assert record['plugin_version'] == runtime_install.adapter_version(host, ADAPTERS[host])
    assert record['plugin_version'] and record['plan_contract'] == 1 and record['host'] == host
    assert ('host_root' in record) == (host == 'pi')
    assert not [key for key in record if 'at' == key or key.endswith('_at')], 'no timestamp: it would churn the file'
    assert ENTRY[host] in dests and '.allforai/bootstrap/scripts/runtime_install.py' in dests


@pytest.mark.parametrize('host', HOSTS)
def test_the_run_entry_is_the_templates_body(tmp_path, host):
    root = project(tmp_path)
    install(host, root)
    check = [sys.executable, str(CLAUDE / 'scripts/orchestrator/render_run_entry.py'),
             str(ADAPTERS[host] / 'knowledge/orchestrator-template.md'), str(root / ENTRY[host]), '--check',
             '--plugin-root', str(ADAPTERS[host])]
    assert subprocess.run(check, capture_output=True).returncode == 0


@pytest.mark.parametrize('host', ['codex', 'pi'])
def test_codex_and_pi_need_a_canonical_root(tmp_path, host):
    root = project(tmp_path)
    code, receipt, _ = run('install', '--host', host, '--host-root', ADAPTERS[host], root)
    assert code == 1 and receipt['status'] == 'refused'
    assert not (root / STAMP).exists() and not (root / '.allforai/bootstrap/scripts').exists()


def test_a_missing_source_refuses_before_anything_is_copied(tmp_path):
    adapter = mutable_adapter(tmp_path, 'claude')
    (adapter / 'scripts/orchestrator/run_safety.py').unlink()
    root = project(tmp_path)
    code, receipt, _ = install('claude', root, adapter)
    assert code == 1 and receipt['status'] == 'refused' and 'run_safety.py' in receipt['reason']
    assert not (root / STAMP).exists() and not (root / '.allforai/bootstrap/scripts').exists()


@pytest.mark.skipif(os.geteuid() == 0, reason='root ignores directory permissions')
def test_a_copy_that_fails_halfway_leaves_the_project_as_it_was(tmp_path):
    adapter = mutable_adapter(tmp_path, 'claude')
    root = project(tmp_path)
    assert install('claude', root, adapter)[0] == 0
    before = snapshot(root)
    for name in ('check_artifacts.py', 'run_safety.py'):
        with (adapter / 'scripts/orchestrator' / name).open('a') as stream:
            stream.write('\n# newer\n')
    with (adapter / 'knowledge/diagnosis.md').open('a') as stream:
        stream.write('\nnewer\n')
    protocols = root / '.allforai/bootstrap/protocols'
    protocols.chmod(0o555)
    try:
        code, receipt, _ = install('claude', root, adapter)
    finally:
        protocols.chmod(0o755)
    assert code == 1 and receipt['status'] == 'refused'
    assert snapshot(root) == before


def test_a_move_that_fails_after_others_succeeded_puts_them_back(tmp_path, monkeypatch):
    root = project(tmp_path)
    (root / 'a.txt').write_text('old a')
    (root / 'b.txt').write_text('old b')
    real, moved = Path.replace, []

    def flaky(self, target):
        if self.name.startswith('.runtime-new-') and Path(target).name == 'b.txt':
            raise OSError('disk full')
        moved.append(Path(target).name)
        return real(self, target)

    monkeypatch.setattr(Path, 'replace', flaky)
    with pytest.raises(runtime_install.Refused):
        runtime_install.promote(root, {'a.txt': b'new a', 'new/c.txt': b'new c', 'b.txt': b'new b'})
    monkeypatch.undo()
    assert 'a.txt' in moved, 'the first file really was replaced before the failure'
    assert (root / 'a.txt').read_text() == 'old a' and (root / 'b.txt').read_text() == 'old b'
    assert not (root / 'new/c.txt').exists()
    assert not [p.name for p in root.rglob('.runtime-*')]


# --- status, no adapter needed --------------------------------------------------------

def test_status_without_a_stamp_is_unstamped(tmp_path):
    root = project(tmp_path)
    (root / '.allforai/bootstrap/scripts').mkdir()
    shutil.copy(SCRIPT, root / '.allforai/bootstrap/scripts/')
    code, report, _ = run('status', root, env={'CLAUDE_CONFIG_DIR': str(tmp_path / 'none'),
                                              'CODEX_HOME': str(tmp_path / 'none')})
    assert code == 0 and report['status'] == 'unstamped' and report['plugin_version'] is None


def test_status_survives_an_unreadable_stamp(tmp_path):
    root = project(tmp_path)
    (root / STAMP).write_text('{not json')
    code, report, _ = run('status', root)
    assert code == 0 and report['status'] == 'unstamped'


def test_status_names_a_locally_edited_copy(tmp_path):
    root = project(tmp_path)
    install('claude', root)
    edited = '.allforai/bootstrap/scripts/check_artifacts.py'
    with (root / edited).open('a') as stream:
        stream.write('\n')
    code, report, _ = run('status', root)
    assert code == 0 and report['status'] == 'modified' and report['modified'] == [edited]


# --- the list itself -------------------------------------------------------------------

@pytest.mark.parametrize('host', HOSTS)
def test_every_project_local_path_the_run_templates_name_is_installed(host):
    text = (ADAPTERS[host] / 'knowledge/orchestrator-template.md').read_text()
    named = set(re.findall(r'\.allforai/bootstrap/(?:scripts|protocols|run-engine)/[A-Za-z0-9_./-]+\.(?:py|md|js)', text))
    dests = set(runtime_install.destinations(host))
    missing = sorted(p for p in named if p not in dests and Path(p).name not in runtime_install.CONDITIONAL)
    assert named and not missing, missing


def test_the_bootstrap_entries_call_the_installer_and_keep_no_copy_list():
    entries = {'claude': CLAUDE / 'skills/bootstrap/SKILL.md', 'codex': ADAPTERS['codex'] / 'skills/bootstrap.md',
               'pi': ADAPTERS['pi'] / 'skills/bootstrap/SKILL.md'}
    for host, path in entries.items():
        text = path.read_text()
        assert f'runtime_install.py install --host {host}' in text, path
        assert not re.search(r'^cp \$\{CLAUDE_PLUGIN_ROOT\}/scripts/', text, re.M), path
        assert not re.search(r'^- `scripts/orchestrator/', text, re.M), path
