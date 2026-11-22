# Instructions for AI agents: install and activate this skill

If a user asked you to "install / enable / set up the jira skill" and pointed you at this repository, do exactly this.
Do not ask the user for their API token in chat, and never print or commit it.

## 1. Get the files (skip if already at ~/.ai-skills/jira)
```
mkdir -p ~/.ai-skills
git clone https://github.com/Beauty1029/jira-skill.git ~/.ai-skills/jira      # or: git -C ~/.ai-skills/jira pull   if it exists
```
Requires only `python3` (3.8+) and `git`.

## 2. Register it with the AI tools on this machine
```
~/.ai-skills/jira/install.sh auto
```
This links the skill into Claude Code (`~/.claude/skills/jira`) and adds a pointer block to GitHub Copilot's
`~/.copilot/copilot-instructions.md`, for whichever of them are present. Safe to re-run.
For another tool / a repo-local instructions file (AGENTS.md, GEMINI.md, .github/copilot-instructions.md, ...):
```
~/.ai-skills/jira/install.sh file <path-to-that-instructions-file>
```

## 3. Configure the Jira account (needs the user)
Check first: `python3 ~/.ai-skills/jira/scripts/jira.py whoami`. If it already works, you are done.
Otherwise ask the user for: site URL, account email, default project key. The API token must be entered by the
user themselves (create one at https://id.atlassian.com/manage-profile/security/api-tokens). Have them run
(in Claude Code they can type the command prefixed with `!`):
```
python3 ~/.ai-skills/jira/scripts/jira.py config init <profile> --site https://<site>.atlassian.net \
  --email <email> --project <KEY> --set-default
```
The token is prompted with hidden input and stored in `~/.config/jira/<profile>.env` (mode 600).
Headless/CI alternative: export `JIRA_URL`, `JIRA_EMAIL`, `JIRA_TOKEN`, `JIRA_PROJECT` instead.

## 4. Verify
`python3 ~/.ai-skills/jira/scripts/jira.py whoami` must print the user's displayName. Then tell the user it is ready and
point to `SKILL.md` for the commands. Deleting issues always requires asking the user first.
