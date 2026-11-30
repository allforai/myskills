#!/bin/sh
# SessionStart: tell the user when this project's copied meta-skill runtime is older than the
# installed plugin, or carries no version at all. The plugin knows its own root here, so this
# reaches projects bootstrapped before the install stamp existed. Advisory only: it prints one
# line or nothing, and it never fails the session.
[ -f ./.allforai/bootstrap/workflow.json ] || exit 0
installer="${CLAUDE_PLUGIN_ROOT}/scripts/orchestrator/runtime_install.py"
[ -f "$installer" ] || exit 0
command -v python3 >/dev/null 2>&1 || exit 0
python3 -B "$installer" status --host claude --host-root "$CLAUDE_PLUGIN_ROOT" . 2>/dev/null \
  | python3 -c 'import json, sys
try:
    notice = json.load(sys.stdin).get("notice")
except Exception:
    notice = None
if notice:
    print("[meta-skill] " + notice)' 2>/dev/null
exit 0
