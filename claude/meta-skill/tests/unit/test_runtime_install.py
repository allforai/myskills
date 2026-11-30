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
    assert told.returncode == 0
    shown = json.loads(told.stdout)
    # systemMessage is what the user sees; plain stdout would reach only the model's context
    assert REFRESH['claude'] in shown['systemMessage']
    assert shown['hookSpecificOutput']['hookEventName'] == 'SessionStart'
    assert REFRESH['claude'] in shown['hookSpecificOutput']['additionalContext']

    broken = hook(root, tmp_path / 'no-such-plugin')
    assert broken.returncode == 0 and broken.stdout == ''


def test_the_session_hook_is_silent_in_another_hosts_project(tmp_path):
    """A Codex project opened in Claude must not be told to run Claude's refresh over it."""
    root = project(tmp_path)
    assert install('codex', root)[0] == 0
    adapter = mutable_adapter(tmp_path, 'claude')
    bump(adapter)
    assert hook(root, adapter).stdout == ''
    report = run('status', '--host', 'claude', '--host-root', adapter, root, env=NOWHERE)[1]
    assert report['notice'] is None and report['status'] == 'stamped'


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


# --- refresh --------------------------------------------------------------------------

from .test_bootstrap_scope import write  # noqa: E402
from .test_external_change_recovery import (CONFLICTING, NODE, WORKFLOW, _wave, drift_project)  # noqa: E402

READINESS = 'scripts/orchestrator/validate_unattended_readiness.py'
PROJECT_READINESS = '.allforai/bootstrap/scripts/validate_unattended_readiness.py'
NEW_RULE = '{"code": "new_rule", "node_id": "a", "message": "a rule this version adds"}'


def refresh(root, adapter, host='claude', env=None):
    return run('refresh', *roots(host, adapter), root, env={**NOWHERE, **(env or {})})


def bump(adapter, version='99.0.0'):
    manifest = adapter / '.claude-plugin/plugin.json'
    manifest.write_text(json.dumps({**json.loads(manifest.read_text()), 'version': version}))


def edit(path, old, new):
    text = path.read_text()
    assert old in text, f'{old!r} not in {path}'
    path.write_text(text.replace(old, new, 1))


def restamp(root, dest):
    record = stamp(root)
    record['files'][dest] = sha(root / dest)
    (root / STAMP).write_text(json.dumps(record))


def blockers(root, script):
    done = subprocess.run([sys.executable, '-B', str(script), '.'], cwd=root, capture_output=True, text=True)
    return [(b['code'], b.get('node_id')) for b in json.loads(done.stdout)['blockers']]


def deadlocked(tmp_path):
    """A real bootstrapped project whose QA node failed and still holds stale evidence."""
    root = tmp_path / 'project'
    root.mkdir()
    drift_project(root, 'claude')
    _wave(root, 'begin-wave', 'repair')
    (root / 'orders.py').write_text(CONFLICTING)
    _wave(root, 'end-wave', 'repair')
    workflow = json.loads((root / WORKFLOW).read_text())
    workflow['transition_log'].append({'node_id': NODE, 'status': 'failed', 'error': 'QA failed',
                                       'artifacts_created': []})
    write(root, WORKFLOW, workflow)
    return root


def installed(tmp_path):
    """The deadlock project with the current runtime installed from a private adapter."""
    adapter = mutable_adapter(tmp_path, 'claude')
    root = deadlocked(tmp_path)
    assert install('claude', root, adapter)[0] == 0
    return root, adapter


def with_readiness(path, reported):
    """Make a readiness copy start from these blockers, whatever else it finds."""
    edit(path, '    blockers: list[dict] = []\n    warnings: list[dict] = []',
         f'    blockers: list[dict] = [{", ".join(reported)}]\n    warnings: list[dict] = []')


def test_refresh_delivers_the_readiness_fix_to_a_project_with_the_old_rule(tmp_path):
    root, adapter = installed(tmp_path)
    edit(root / PROJECT_READINESS, '("superseded", "failed")', '("superseded",)')   # the pre-0.38.0 rule
    restamp(root, PROJECT_READINESS)
    assert ('stale_evidence', NODE) in blockers(root, root / PROJECT_READINESS), 'the deadlock, reproduced'
    outside = {p: h for p, h in snapshot(root).items() if p not in runtime_install.destinations('claude') and p != STAMP}
    bump(adapter)

    code, report, done = refresh(root, adapter)
    assert code == 0, done.stdout + done.stderr
    assert report['status'] == 'refreshed' and report['to_version'] == '99.0.0'
    assert report['changed'] == [PROJECT_READINESS] and report['overwritten_local_edits'] == []
    assert ('stale_evidence', NODE) not in blockers(root, root / PROJECT_READINESS)
    assert stamp(root)['plugin_version'] == '99.0.0'
    after = snapshot(root)
    assert {p: after.get(p) for p in outside} == outside, 'plan, records and state are untouched'
    assert run('status', root, env={**NOWHERE, **registry(tmp_path, 'claude', '99.0.0')})[1]['notice'] is None


def refused_untouched(tmp_path, prepare, expect_status, expect_reason):
    root, adapter = installed(tmp_path)
    prepare(root, adapter)
    before = snapshot(root)
    code, report, done = refresh(root, adapter)
    assert code == 1 and report['status'] == expect_status, done.stdout + done.stderr
    assert report.get('reason') == expect_reason, report
    assert snapshot(root) == before, 'a refused refresh changes nothing, bytecode included'
    return report


def test_refresh_refuses_when_the_plan_contract_differs(tmp_path):
    def older_contract(root, adapter):
        record = stamp(root)
        (root / STAMP).write_text(json.dumps({**record, 'plan_contract': 0}))
        bump(adapter)
    report = refused_untouched(tmp_path, older_contract, 'needs_bootstrap', 'plan_contract')
    assert report['project_contract'] == 0 and report['plugin_contract'] == 1


def test_an_unstamped_project_needs_the_0_37_marker(tmp_path):
    root, adapter = installed(tmp_path)
    (root / STAMP).unlink()
    code, report, done = refresh(root, adapter)
    assert code == 0 and report['status'] == 'refreshed' and report['from_version'] is None, done.stdout
    assert stamp(root)['plan_contract'] == 1

    (root / STAMP).unlink()
    (root / '.allforai/bootstrap/scripts/record_transition.py').unlink()
    code, report, _ = refresh(root, adapter)
    assert code == 1 and report['status'] == 'needs_bootstrap' and report['reason'] == 'plan_contract'
    assert not (root / STAMP).exists()


def test_refresh_refuses_when_the_new_bootstrap_validator_rejects_the_plan(tmp_path):
    def stricter(root, adapter):
        edit(adapter / 'scripts/orchestrator/validate_bootstrap.py',
             '    result = {"errors": errors, "passed": len(errors) == 0}',
             '    errors.append("new_rule: this version requires a field the plan lacks")\n'
             '    result = {"errors": errors, "passed": len(errors) == 0}')
    report = refused_untouched(tmp_path, stricter, 'needs_bootstrap', 'validate_bootstrap')
    assert any(error.startswith('new_rule') for error in report['errors'])


def test_refresh_refuses_a_blocker_the_current_copy_does_not_report(tmp_path):
    report = refused_untouched(tmp_path, lambda root, adapter: with_readiness(adapter / READINESS, [NEW_RULE]),
                               'needs_bootstrap', 'readiness')
    assert report['new_blockers'][0]['code'] == 'new_rule' and report['new_blockers'][0]['node_id'] == 'a'
    assert report['new_blockers'][0]['action'], 'each new blocker says what to do'


def test_refresh_counts_blockers_under_the_same_key(tmp_path):
    def one_then_two(root, adapter):
        with_readiness(root / PROJECT_READINESS, [NEW_RULE])
        restamp(root, PROJECT_READINESS)
        with_readiness(adapter / READINESS, [NEW_RULE, NEW_RULE])
    report = refused_untouched(tmp_path, one_then_two, 'needs_bootstrap', 'readiness')
    assert len(report['new_blockers']) == 1


def test_refresh_ignores_blockers_the_current_copy_already_reports(tmp_path):
    root, adapter = installed(tmp_path)
    with_readiness(root / PROJECT_READINESS, [NEW_RULE])
    restamp(root, PROJECT_READINESS)
    with_readiness(adapter / READINESS, [NEW_RULE])
    bump(adapter)
    code, report, done = refresh(root, adapter)
    assert code == 0 and report['status'] == 'refreshed', done.stdout + done.stderr


def test_a_crashing_new_validator_is_a_refusal_not_a_pass(tmp_path):
    def crash(root, adapter):
        edit(adapter / READINESS, 'from __future__ import annotations',
             'from __future__ import annotations\nraise RuntimeError("boom")')
    report = refused_untouched(tmp_path, crash, 'refused', 'validator_failed')
    assert 'validate_unattended_readiness' in report['detail']


def test_refresh_leaves_no_bytecode_behind(tmp_path):
    root, adapter = installed(tmp_path)
    with (adapter / 'scripts/orchestrator/run_safety.py').open('a') as stream:
        stream.write('\n# newer\n')
    compiled = lambda: sorted(str(p.relative_to(root)) for p in root.rglob('*.pyc'))  # noqa: E731
    before = compiled()   # the fixture's own helper runs left some; the refresh must add none
    assert refresh(root, adapter)[1]['status'] == 'refreshed'
    assert compiled() == before


def test_refresh_is_refused_while_a_wave_is_open(tmp_path):
    report = refused_untouched(tmp_path, lambda root, adapter: _wave(root, 'begin-wave', NODE),
                               'refused', 'run_in_progress')
    assert NODE in report['detail']


def test_refresh_from_a_stale_claude_session_is_refused(tmp_path):
    root, adapter = installed(tmp_path)
    before = snapshot(root)
    code, report, _ = refresh(root, adapter, env=registry(tmp_path, 'claude', '99.0.0'))
    assert code == 1 and report['status'] == 'stale_session'
    assert report['installed_version'] == '99.0.0'
    assert report['loaded_version'] == runtime_install.adapter_version('claude', adapter)
    assert snapshot(root) == before


def test_a_registry_older_than_the_loaded_plugin_is_not_a_stale_session(tmp_path):
    """A dev session, or a registry entry for another scope, is older than what is loaded:
    restarting would never fix that, so it must not be refused."""
    root, adapter = installed(tmp_path)
    with (adapter / 'scripts/orchestrator/run_safety.py').open('a') as stream:
        stream.write('\n# newer\n')
    code, report, done = refresh(root, adapter, env=registry(tmp_path, 'claude', '0.0.1'))
    assert code == 0 and report['status'] == 'refreshed', done.stdout


def test_the_registry_entry_for_this_project_wins_over_other_scopes(tmp_path):
    root = project(tmp_path)
    home = tmp_path / 'claude-home'
    (home / 'plugins').mkdir(parents=True)
    (home / 'plugins/installed_plugins.json').write_text(json.dumps({'version': 2, 'plugins': {
        'meta-skill@aaa': [{'scope': 'project', 'projectPath': str(tmp_path / 'elsewhere'), 'version': '50.0.0'}],
        'meta-skill@bbb': [{'scope': 'user', 'version': '7.0.0'}],
        'meta-skill@ccc': [{'scope': 'project', 'projectPath': str(root), 'version': '9.0.0'}]}}))
    env = {'CLAUDE_CONFIG_DIR': str(home)}
    monkey = dict(os.environ)
    os.environ.update(env)
    try:
        assert runtime_install.registered_version('claude', None, root) == '9.0.0'
        assert runtime_install.registered_version('claude', None, tmp_path / 'third') == '7.0.0'
    finally:
        os.environ.clear()
        os.environ.update(monkey)


def test_an_unstamped_codex_project_can_be_refreshed(tmp_path):
    """Codex never copied record_transition.py, so its marker for the current contract differs."""
    adapter = mutable_adapter(tmp_path, 'codex')
    root = deadlocked(tmp_path)
    assert install('codex', root, adapter)[0] == 0
    (root / STAMP).unlink()
    (root / '.allforai/bootstrap/scripts/record_transition.py').unlink()
    code, report, done = refresh(root, adapter, 'codex')
    assert code == 0 and report['status'] == 'refreshed', done.stdout + done.stderr


def test_installed_files_are_readable_like_copied_ones(tmp_path):
    root = project(tmp_path)
    install('claude', root)
    for dest in [STAMP, '.allforai/bootstrap/scripts/check_artifacts.py', ENTRY['claude']]:
        assert (root / dest).stat().st_mode & 0o777 == 0o644, dest


def test_the_codex_and_pi_bootstraps_say_their_install_replaces_the_canonical_step():
    for host in ('codex', 'pi'):
        path = ADAPTERS[host] / ('skills/bootstrap.md' if host == 'codex' else 'skills/bootstrap/SKILL.md')
        text = path.read_text()
        assert '--host claude' in text and 'Step 6.2' in text, path


def test_refresh_names_local_edits_it_overwrote(tmp_path):
    root, adapter = installed(tmp_path)
    edited = '.allforai/bootstrap/scripts/run_safety.py'
    with (root / edited).open('a') as stream:
        stream.write('\n# mine\n')
    code, report, _ = refresh(root, adapter)
    assert code == 0 and report['overwritten_local_edits'] == [edited] and report['changed'] == [edited]
    assert sha(root / edited) == sha(adapter / 'scripts/orchestrator/run_safety.py')


def test_refresh_with_nothing_to_do_is_current(tmp_path):
    root, adapter = installed(tmp_path)
    before = snapshot(root)
    code, report, _ = refresh(root, adapter)
    assert code == 0 and report == {'status': 'current', 'plugin_version': stamp(root)['plugin_version']}
    assert snapshot(root) == before


def test_refresh_without_a_bootstrap_is_refused(tmp_path):
    root = tmp_path / 'empty'
    root.mkdir()
    code, report, _ = refresh(root, CLAUDE)
    assert code == 1 and report['status'] == 'refused' and report['reason'] == 'not_bootstrapped'
    assert not list(root.iterdir())


@pytest.mark.parametrize('host', ['codex', 'pi'])
def test_refresh_works_from_each_real_host_layout(tmp_path, host):
    adapter = mutable_adapter(tmp_path, host)
    root = deadlocked(tmp_path)
    assert install(host, root, adapter)[0] == 0
    template = adapter / 'knowledge/orchestrator-template.md'
    template.write_text(template.read_text().replace('## Preflight Gate', '## Preflight Gate\n\n(newer)', 1))
    code, report, done = refresh(root, adapter, host)
    assert code == 0 and report['status'] == 'refreshed', done.stdout + done.stderr
    assert report['changed'] == [ENTRY[host]]


def test_the_setup_entries_offer_refresh():
    entries = {'claude': CLAUDE / 'commands/setup.md', 'codex': ADAPTERS['codex'] / 'commands/setup.md',
               'pi': ADAPTERS['pi'] / 'skills/setup/SKILL.md'}
    for host, path in entries.items():
        text = path.read_text()
        assert f'runtime_install.py refresh --host {host}' in text, path
        assert 'needs_bootstrap' in text, path
    assert 'stale_session' in entries['claude'].read_text()
