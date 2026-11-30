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


# --- status against the installed adapter ---------------------------------------------

REFRESH = {'claude': '/meta-skill:setup refresh', 'codex': 'setup refresh', 'pi': '/skill:setup refresh'}
NOWHERE = {'CLAUDE_CONFIG_DIR': '/nonexistent/claude', 'CODEX_HOME': '/nonexistent/codex'}


def registry(tmp_path, host, version, adapter=None):
    """Make the host's own record of what is installed say `version`; returns the env for it."""
    if host == 'claude':
        home = tmp_path / 'claude-home'
        (home / 'plugins').mkdir(parents=True, exist_ok=True)
        (home / 'plugins/installed_plugins.json').write_text(json.dumps(
            {'version': 2, 'plugins': {'meta-skill@somewhere': [{'version': version, 'installPath': 'x'}]}}))
        return {'CLAUDE_CONFIG_DIR': str(home)}
    if host == 'codex':
        bundle = tmp_path / 'codex-home/skill-bundles/meta-skill'
        bundle.mkdir(parents=True, exist_ok=True)
        (bundle / 'SKILL.md').write_text(f'---\nname: meta-skill\nmetadata:\n  version: "{version}"\n---\n')
        return {'CODEX_HOME': str(tmp_path / 'codex-home')}
    manifest = json.loads((adapter / 'package.json').read_text())
    (adapter / 'package.json').write_text(json.dumps({**manifest, 'version': version}))
    return {}


def stamped_project(tmp_path, host):
    """An installed project and, for Pi, the private adapter its stamp points at."""
    root = project(tmp_path)
    adapter = mutable_adapter(tmp_path, 'pi') if host == 'pi' else None
    assert install(host, root, adapter)[0] == 0
    return root, adapter


@pytest.mark.parametrize('host', HOSTS)
def test_status_notices_a_newer_adapter(tmp_path, host):
    root, adapter = stamped_project(tmp_path, host)
    was = stamp(root)['plugin_version']
    code, report, _ = run('status', root, env={**NOWHERE, **registry(tmp_path, host, '99.0.0', adapter)})
    assert code == 0 and report['adapter_version'] == '99.0.0'
    assert was in report['notice'] and '99.0.0' in report['notice'] and REFRESH[host] in report['notice']


@pytest.mark.parametrize('host', HOSTS)
@pytest.mark.parametrize('case', ['missing', 'equal', 'older'])
def test_status_says_nothing_when_the_adapter_is_missing_equal_or_older(tmp_path, host, case):
    root, adapter = stamped_project(tmp_path, host)
    env = dict(NOWHERE)
    if case == 'missing':
        if adapter:
            shutil.rmtree(adapter)
    else:
        env.update(registry(tmp_path, host, stamp(root)['plugin_version'] if case == 'equal' else '0.0.1', adapter))
    code, report, _ = run('status', root, env=env)
    assert code == 0 and report['notice'] is None and report['status'] == 'stamped'


def test_a_suffix_only_bump_is_newer(tmp_path):
    assert runtime_install.version_key('0.38.0-codex.2') > runtime_install.version_key('0.38.0-codex.1')
    assert runtime_install.version_key('0.38.0-pi.1') > runtime_install.version_key('0.37.9-pi.9')
    assert runtime_install.version_key('0.38.0') == (0, 38, 0)


def test_an_unstamped_bootstrapped_project_is_told_about_refresh(tmp_path):
    root = project(tmp_path)
    code, report, _ = run('status', '--host', 'claude', '--host-root', CLAUDE, root, env=NOWHERE)
    assert code == 0 and report['status'] == 'unstamped'
    assert 'carry no version' in report['notice'] and REFRESH['claude'] in report['notice']
    (root / '.allforai/bootstrap/workflow.json').unlink()
    assert run('status', '--host', 'claude', '--host-root', CLAUDE, root, env=NOWHERE)[1]['notice'] is None


def test_locally_edited_copies_are_named_in_the_notice_free_report(tmp_path):
    root, _ = stamped_project(tmp_path, 'claude')
    with (root / '.allforai/bootstrap/scripts/run_safety.py').open('a') as stream:
        stream.write('\n')
    report = run('status', root, env=NOWHERE)[1]
    assert report['status'] == 'modified' and report['notice'] is None


# --- the Claude session hook ------------------------------------------------------------

HOOK = CLAUDE / 'hooks/runtime-notice.sh'


def hook(cwd, plugin_root, env=None):
    return subprocess.run(['sh', str(HOOK)], cwd=cwd, capture_output=True, text=True,
                          env={**os.environ, **NOWHERE, 'CLAUDE_PLUGIN_ROOT': str(plugin_root), **(env or {})})


def test_the_session_hook_speaks_only_in_a_bootstrapped_project(tmp_path):
    empty = tmp_path / 'empty'
    empty.mkdir()
    quiet = hook(empty, CLAUDE)
    assert quiet.returncode == 0 and quiet.stdout == ''

    root, _ = stamped_project(tmp_path, 'claude')
    current = hook(root, CLAUDE)
    assert current.returncode == 0 and current.stdout == '', current.stdout

    (root / STAMP).unlink()
    told = hook(root, CLAUDE)
    assert told.returncode == 0 and REFRESH['claude'] in told.stdout

    broken = hook(root, tmp_path / 'no-such-plugin')
    assert broken.returncode == 0 and broken.stdout == ''


def test_the_session_hook_is_registered():
    hooks = json.loads((CLAUDE / 'hooks/hooks.json').read_text())['hooks']
    commands = [h['command'] for group in hooks['SessionStart'] for h in group['hooks']]
    assert any('runtime-notice.sh' in command for command in commands)
    assert any('user-only-skills.sh' in h['command'] for group in hooks['PreToolUse'] for h in group['hooks'])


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
