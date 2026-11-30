#!/usr/bin/env python3
"""Install the files a project runs from, and record which version they came from.

`/run` executes project-local copies of the orchestrator scripts, the protocols, the run
engine and the rendered run entry. They used to be copied from three hand-kept lists and
carried no version, so nothing could say a project was running old copies, and every fix
needed a full interactive bootstrap to reach it. This script owns the one list (MANIFEST),
copies it, and writes `.allforai/bootstrap/runtime-install.json`: the adapter version, the
plan contract, and a hash per file (ADR-0022).

    runtime_install.py install --host H --host-root <dir> [--canonical-root <dir>] <project>
    runtime_install.py status  [--host H --host-root <dir>] <project>
    runtime_install.py refresh --host H --host-root <dir> [--canonical-root <dir>] <project>

`host_root` is the adapter's own root (the Claude plugin, the Codex bundle, the Pi package);
`canonical_root` is the Claude tree the protocols and the Claude engine come from (required
on Codex and Pi). Every command prints one JSON object. `status` always exits 0.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

HOSTS = ('claude', 'codex', 'pi')
BOOTSTRAP = '.allforai/bootstrap'
STAMP = f'{BOOTSTRAP}/runtime-install.json'
# What a refresh may not cross. Increment it in the release whose upgrade note says a project
# must rerun /bootstrap for the new engine or scripts to work with its existing plan or state
# (a changed record format, script argument or required field). A release that only fixes
# behaviour leaves it alone.
PLAN_CONTRACT = 1
# Named by a run template, copied by bootstrap only when product inference is emitted.
CONDITIONAL = {'check_product_summary.py'}

ORCHESTRATOR = (
    'check_artifacts.py', 'product_intent.py', 'evidence_freshness.py', 'repair_authorization.py',
    'record_transition.py', 'run_safety.py', 'validate_bootstrap.py', 'expand_game_2d_production.py',
    'reconcile_bootstrap_workflow.py', 'validate_unattended_readiness.py',
    'render_approval_dashboard.py', 'serve_approval.py', 'apply_approval_action.py',
    'record_meta_skill_feedback.py', 'record_run_event.py', 'summarize_run_log.py',
    'runtime_install.py',
)
SCRIPTS = ('check_decision_inputs.py', 'compute_completeness.py', 'check_evidence.py',
           'compute_reset_closure.py', 'engine/evidence.py', 'engine/identity.py')
PROTOCOLS = ('input-freshness.md', 'diagnosis.md', 'learning-protocol.md', 'feedback-protocol.md')
RUN_ENTRY = {'claude': '.claude/commands/run.md', 'codex': '.codex/commands/run.md',
             'pi': '.pi/skills/run/SKILL.md'}
TEMPLATE = 'knowledge/orchestrator-template.md'

# (root kind, source relative to that root, destination relative to the project)
MANIFEST = (
    *(('host', f'scripts/orchestrator/{name}', f'{BOOTSTRAP}/scripts/{name}') for name in ORCHESTRATOR),
    *(('host', f'scripts/{name}', f'{BOOTSTRAP}/scripts/{name}') for name in SCRIPTS),
    *(('canonical', f'knowledge/{name}', f'{BOOTSTRAP}/protocols/{name}') for name in PROTOCOLS),
)
HOST_MANIFEST = {
    'claude': (('canonical', 'knowledge/run-engine/run-engine.workflow.js',
                f'{BOOTSTRAP}/run-engine/run-engine.workflow.js'),),
    'codex': (('host', 'knowledge/flow-template.py', '.allforai/codex/flow.py'),),
    'pi': (),
}


class Refused(Exception):
    pass


def entries(host):
    return (*MANIFEST, *HOST_MANIFEST[host])


def destinations(host):
    """Every project-relative path an install of this host writes, the stamp excluded."""
    return [dest for _, _, dest in entries(host)] + [RUN_ENTRY[host]]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def adapter_version(host, host_root):
    """The version the adapter at `host_root` declares, or None when it cannot be read."""
    root = Path(host_root)
    try:
        if host == 'claude':
            return str(json.loads((root / '.claude-plugin/plugin.json').read_text())['version'])
        if host == 'pi':
            return str(json.loads((root / 'package.json').read_text())['version'])
        frontmatter = (root / 'SKILL.md').read_text().split('---', 2)[1]
        found = re.search(r'^\s*version:\s*["\']?([^"\'\n]+)', frontmatter, re.M)
        return found.group(1).strip() if found else None
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None


def payload(host, host_root, canonical_root):
    """{destination: bytes} for everything an install writes; refuses on any missing source."""
    from render_run_entry import PLUGIN_ROOT, body
    base = {'host': Path(host_root), 'canonical': Path(canonical_root)}
    files, missing = {}, []
    for kind, source, dest in entries(host):
        try:
            files[dest] = (base[kind] / source).read_bytes()
        except OSError:
            missing.append(str(base[kind] / source))
    try:
        entry = body((base['host'] / TEMPLATE).read_text(encoding='utf-8'))
        files[RUN_ENTRY[host]] = entry.replace(PLUGIN_ROOT, str(base['host']).rstrip('/')).encode('utf-8')
    except (OSError, ValueError) as error:
        missing.append(f"{base['host'] / TEMPLATE}: {error}")
    if missing:
        raise Refused('missing or unreadable source: ' + '; '.join(missing))
    return files


def read_stamp(root):
    try:
        record = json.loads((Path(root) / STAMP).read_text())
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) and isinstance(record.get('files'), dict) else None


def locally_modified(root, record):
    """Stamped files whose content no longer matches the stamp, or that are gone."""
    changed = []
    for dest, digest in sorted(record['files'].items()):
        try:
            if sha256((Path(root) / dest).read_bytes()) != digest:
                changed.append(dest)
        except OSError:
            changed.append(dest)
    return changed


def promote(root, files):
    """Replace every destination or none: on failure what was replaced is put back."""
    root = Path(root)
    staged, backups, created = [], [], []
    try:
        for dest, data in files.items():
            target = root / dest
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=target.parent, prefix='.runtime-new-', delete=False) as stream:
                stream.write(data)
            os.chmod(stream.name, 0o644)   # a temp file is 0600; a copied script was readable
            staged.append((Path(stream.name), target))
        for new, target in staged:
            if target.exists():
                backup = target.with_name(f'.runtime-old-{target.name}')
                target.replace(backup)
                backups.append((backup, target))
            else:
                created.append(target)
            new.replace(target)
    except OSError as error:
        for target in created:
            target.unlink(missing_ok=True)
        for backup, target in backups:
            backup.replace(target)
        for new, _ in staged:
            new.unlink(missing_ok=True)
        raise Refused(f'could not write the project copies, nothing was changed: {error}')
    for backup, _ in backups:
        backup.unlink(missing_ok=True)


def write_stamp(root, record):
    target = Path(root) / STAMP
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=target.parent, prefix='.runtime-stamp-', delete=False) as stream:
        stream.write(json.dumps(record, indent=2, sort_keys=True) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(stream.name, 0o644)
    Path(stream.name).replace(target)


def resolve_roots(args):
    if not args.host_root:
        raise Refused('--host-root is required')
    host_root = Path(args.host_root).resolve()
    if args.canonical_root:
        return host_root, Path(args.canonical_root).resolve()
    if args.host != 'claude':
        raise Refused(f'--canonical-root is required on {args.host}: the protocols come from the Claude tree')
    return host_root, host_root


def build_stamp(host, host_root, files):
    version = adapter_version(host, host_root)
    if not version:
        raise Refused(f'{host_root} declares no version for host {host}')
    record = {'schema_version': 1, 'host': host, 'plugin_version': version, 'plan_contract': PLAN_CONTRACT,
              'files': {dest: sha256(data) for dest, data in files.items()}}
    if host == 'pi':   # the only host with no registry to find the package through later
        record['host_root'] = str(host_root)
    return record


def copy_in(root, host, host_root, canonical_root):
    files = payload(host, host_root, canonical_root)
    record = build_stamp(host, host_root, files)
    promote(root, files)
    write_stamp(root, record)
    return record


def install(args):
    host_root, canonical_root = resolve_roots(args)
    record = copy_in(args.project_root, args.host, host_root, canonical_root)
    return {'status': 'installed', 'plugin_version': record['plugin_version'],
            'plan_contract': record['plan_contract'], 'files': len(record['files'])}


def version_key(version):
    """Order versions by every integer in them: `0.38.0-codex.2` -> (0, 38, 0, 2)."""
    return tuple(int(part) for part in re.findall(r'\d+', version or ''))


REFRESH_ENTRY = {'claude': '/meta-skill:setup refresh',
                 'codex': 'setup refresh through the meta-skill command router',
                 'pi': '/skill:setup refresh'}


def registered_version(host, record=None, project_root=None):
    """The version the host itself says is installed, or None. No path is kept in the project
    for this on Claude and Codex: each has its own record of what is installed. Pi has none,
    so its stamp carries the package root.

    Claude can hold several installs of the plugin: per marketplace, and per scope. The one
    installed for this project wins; otherwise the user-wide one; a project-scoped install
    for some other project says nothing about this one."""
    try:
        if host == 'claude':
            home = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude')
            plugins = json.loads((home / 'plugins/installed_plugins.json').read_text())['plugins']
            here = str(Path(project_root).resolve()) if project_root else None
            mine, shared = [], []
            for name, installs in plugins.items():
                if not name.startswith('meta-skill@'):
                    continue
                for entry in installs or []:
                    if not isinstance(entry, dict) or not entry.get('version'):
                        continue
                    where = entry.get('projectPath')
                    if where and here and str(Path(where).resolve()) == here:
                        mine.append(str(entry['version']))
                    elif not where:
                        shared.append(str(entry['version']))
            found = mine or shared
            return max(found, key=version_key) if found else None
        if host == 'codex':
            home = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')
            return adapter_version('codex', home / 'skill-bundles/meta-skill')
        if host == 'pi' and record and record.get('host_root'):
            return adapter_version('pi', record['host_root'])
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None
    return None


def status(args):
    root = Path(args.project_root)
    record = read_stamp(root)
    host = (record or {}).get('host') or args.host
    if args.host_root and args.host:      # asked by the adapter itself (the Claude session hook)
        # Another host's project is not this adapter's to advise: its refresh would write this
        # host's files over it.
        foreign = record is not None and record.get('host') != args.host
        host, installed = args.host, None if foreign else adapter_version(args.host, args.host_root)
    else:
        installed = registered_version(host, record, root) if host in HOSTS else None
    report = {'status': 'unstamped', 'plugin_version': None, 'modified': [],
              'adapter_version': installed, 'notice': None}
    entry = REFRESH_ENTRY.get(host, '')
    if record is None:
        if installed and (root / BOOTSTRAP / 'workflow.json').is_file():
            report['notice'] = (f"This project's copied scripts carry no version; the installed plugin is "
                                f"{installed}. Run {entry} to update them.")
        return report
    modified = locally_modified(root, record)
    stamped = record.get('plugin_version')
    report.update(status='modified' if modified else 'stamped', plugin_version=stamped, modified=modified)
    if installed and stamped and version_key(installed) > version_key(str(stamped)):
        report['notice'] = (f'Project copies are meta-skill {stamped}; the installed plugin is {installed}. '
                            f'Run {entry} to update them.')
    return report


VALIDATOR_TIMEOUT = 300   # seconds; a readiness pass on a large project takes well under this
# How an unstamped project shows it was bootstrapped under plan contract 1. Claude and Pi
# record transitions through record_transition.py since 0.37.0. Codex records them in flow.py
# and never copied that script; its floor is the repair ledger its driver has required since
# ADR-0006.
CONTRACT_1_MARKER = {'claude': f'{BOOTSTRAP}/scripts/record_transition.py',
                     'pi': f'{BOOTSTRAP}/scripts/record_transition.py',
                     'codex': f'{BOOTSTRAP}/scripts/repair_authorization.py'}


class Outcome(Exception):
    """A refresh that ends without copying: carries the JSON to print."""

    def __init__(self, status, **fields):
        super().__init__(status)
        self.report = {'status': status, **fields}


def run_validator(script, argument, project_root):
    """The JSON a validator prints when run against the project, or None when it prints none.
    Bytecode is disabled so that judging a project never writes into it."""
    import subprocess
    try:
        done = subprocess.run([sys.executable, '-B', str(script), argument], cwd=project_root,
                              capture_output=True, text=True, timeout=VALIDATOR_TIMEOUT,
                              env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
        report = json.loads(done.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return report if isinstance(report, dict) else None


def blocker_counts(report):
    from collections import Counter
    found = (report or {}).get('blockers')
    return Counter((b.get('code'), b.get('node_id') or '') for b in found if isinstance(b, dict)) \
        if isinstance(found, list) else Counter()


def judge_plan(root, host_root):
    """Refuse unless the new version's validators accept the plan the project already has.

    The plan contract says whether records and arguments still fit; this says whether the
    new rules still accept the plan. The bootstrap validator must pass outright. Readiness is
    compared with the project's own copy, because a project may be legitimately blocked
    (that is often why it is being refreshed): only a blocker the current copy does not
    report, counted per code and node, is new. A new validator that cannot answer is never a
    pass."""
    orchestrator = Path(host_root) / 'scripts/orchestrator'
    bootstrap = run_validator(orchestrator / 'validate_bootstrap.py', f'{BOOTSTRAP}/', root)
    if bootstrap is None or not isinstance(bootstrap.get('errors'), list):
        raise Outcome('refused', reason='validator_failed',
                      detail='the new validate_bootstrap.py printed no verdict for this project')
    if bootstrap.get('passed') is not True:
        raise Outcome('needs_bootstrap', reason='validate_bootstrap', errors=bootstrap['errors'])
    new = run_validator(orchestrator / 'validate_unattended_readiness.py', '.', root)
    if new is None or not isinstance(new.get('blockers'), list):
        raise Outcome('refused', reason='validator_failed',
                      detail='the new validate_unattended_readiness.py printed no verdict for this project')
    current = blocker_counts(run_validator(Path(root) / BOOTSTRAP / 'scripts/validate_unattended_readiness.py',
                                           '.', root))
    extra, seen = [], blocker_counts(None)
    for blocker in new['blockers']:
        if not isinstance(blocker, dict):
            continue
        key = (blocker.get('code'), blocker.get('node_id') or '')
        seen[key] += 1
        if seen[key] > current[key]:
            extra.append({field: blocker.get(field) for field in ('code', 'node_id', 'message', 'action')})
    if extra:
        raise Outcome('needs_bootstrap', reason='readiness', new_blockers=extra)


def refresh(args):
    root = Path(args.project_root)
    host = args.host
    if not (root / BOOTSTRAP / 'workflow.json').is_file():
        raise Outcome('refused', reason='not_bootstrapped')
    try:
        wave = json.loads((root / BOOTSTRAP / 'in-flight-wave.json').read_text())
    except FileNotFoundError:
        wave = {}
    except (OSError, ValueError):
        wave = None
    if wave is None or not isinstance(wave, dict) or wave:
        raise Outcome('refused', reason='run_in_progress',
                      detail='a run is in progress or was interrupted (open wave: '
                             f'{sorted(wave) if isinstance(wave, dict) else "unreadable marker"}); '
                             'let it finish, or start the run once so it recovers the wave, then refresh')
    host_root, canonical_root = resolve_roots(args)
    loaded = adapter_version(host, host_root)
    if host == 'claude':
        # The session keeps the plugin directory it started with. After an update that is the
        # old version, and refreshing from it would answer "current" forever.
        # Only a registry that is NEWER means that: a development session, or an install for
        # another scope, is older than what is loaded, and no restart changes it.
        registered = registered_version('claude', None, root)
        if registered and loaded and version_key(registered) > version_key(loaded):
            raise Outcome('stale_session', loaded_version=loaded, installed_version=registered)
    files = payload(host, host_root, canonical_root)
    target = build_stamp(host, host_root, files)
    record = read_stamp(root)
    changed = []
    for dest, data in sorted(files.items()):
        try:
            same = (root / dest).read_bytes() == data
        except OSError:
            same = False
        if not same:
            changed.append(dest)
    if not changed and record == target:
        return {'status': 'current', 'plugin_version': target['plugin_version']}
    if record is not None:
        contract = record.get('plan_contract')
    else:
        contract = 1 if (root / CONTRACT_1_MARKER[host]).is_file() else None
    if contract != PLAN_CONTRACT:
        raise Outcome('needs_bootstrap', reason='plan_contract', project_contract=contract,
                      plugin_contract=PLAN_CONTRACT)
    judge_plan(root, host_root)
    edited = set(locally_modified(root, record)) if record else set()
    promote(root, files)
    write_stamp(root, target)
    return {'status': 'refreshed', 'from_version': (record or {}).get('plugin_version'),
            'to_version': target['plugin_version'], 'changed': changed,
            'overwritten_local_edits': [dest for dest in changed if dest in edited]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('command', choices=('install', 'status', 'refresh'))
    parser.add_argument('project_root', type=Path)
    parser.add_argument('--host', choices=HOSTS)
    parser.add_argument('--host-root')
    parser.add_argument('--canonical-root')
    args = parser.parse_args(argv)
    if args.command == 'status':
        try:
            print(json.dumps(status(args)))
        except Exception:   # status is advisory: it never fails a run
            print(json.dumps({'status': 'unstamped', 'plugin_version': None, 'modified': [],
                              'adapter_version': None, 'notice': None}))
        return 0
    try:
        if not args.host:
            raise Refused('--host is required')
        print(json.dumps(refresh(args) if args.command == 'refresh' else install(args)))
        return 0
    except Outcome as outcome:
        print(json.dumps(outcome.report))
        return 1
    except Refused as refusal:
        print(json.dumps({'status': 'refused', 'reason': str(refusal)}))
        return 1


if __name__ == '__main__':
    sys.exit(main())
