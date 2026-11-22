#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BEGIN="<!-- ai-skill:jira BEGIN -->"; END="<!-- ai-skill:jira END -->"
block() { cat <<B
$BEGIN
## Jira
To read/write Jira issues (search, get, create, update, comment, transition, delete), read and follow
$HERE/SKILL.md and use \`python3 $HERE/scripts/jira.py\`. Confirm with the user before deleting.
$END
B
}
add_block() {  # $1 = file
  mkdir -p "$(dirname "$1")"; touch "$1"
  if grep -qF "$BEGIN" "$1"; then
    python3 - "$1" "$BEGIN" "$END" "$(block)" <<'PY'
import sys,re
p,b,e,new=sys.argv[1:5]; s=open(p).read()
s=re.sub(re.escape(b)+r".*?"+re.escape(e), lambda m:new, s, flags=re.S); open(p,"w").write(s)
PY
    echo "updated block in $1"
  else
    { [ -s "$1" ] && echo; block; } >> "$1"; echo "added block to $1"
  fi
}
case "${1:-}" in
  claude)  mkdir -p ~/.claude/skills; ln -sfn "$HERE" ~/.claude/skills/jira; echo "linked ~/.claude/skills/jira -> $HERE" ;;
  copilot) add_block "$HOME/.copilot/copilot-instructions.md" ;;
  file)    [ -n "${2:-}" ] || { echo "usage: install.sh file <path>"; exit 1; }; add_block "$2" ;;
  auto)    # install for every supported tool that appears to be present on this machine
           [ -d "$HOME/.claude" ]  && "$0" claude  || echo "skip claude (no ~/.claude)"
           { [ -d "$HOME/.copilot" ] || command -v copilot >/dev/null 2>&1 || gh extension list 2>/dev/null | grep -qi copilot; } \
             && "$0" copilot || echo "skip copilot (not detected)" ;;
  *) echo "usage: install.sh auto | claude | copilot | file <path>"; exit 1 ;;
esac
