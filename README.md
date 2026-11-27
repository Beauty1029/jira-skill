# Jira skill (shared across AI tools)

Read and write Jira issues (search / get / create / update / comment / transition / delete) from any AI coding tool.
Descriptions and comments accept Markdown and are converted to Jira rich text. Tool-agnostic: the work is done by
`scripts/jira.py` (Python 3 standard library only). Site, account, token and default project are all configurable.

## For AI agents
Read **[AGENTS.md](AGENTS.md)** and follow it — it installs and activates this skill end to end.

## For humans: quick start (any machine)
```
git clone https://github.com/Beauty1029/jira-skill.git ~/.ai-skills/jira
~/.ai-skills/jira/install.sh auto        # Claude Code + GitHub Copilot, whichever is present
python3 ~/.ai-skills/jira/scripts/jira.py config init myprofile \
  --site https://xxx.atlassian.net --email me@example.com --project KEY --set-default   # token prompted, hidden
python3 ~/.ai-skills/jira/scripts/jira.py whoami
```

## What it can do
search / get / create / update / comment / transition / delete, plus (v1.1) custom fields by name (`--field "Agent Lock=..."`),
assignee, issue links, field discovery (`fields`), opt-in read extras (`--fields --times --links --all`), and (v1.2) `--ids` for author/assignee/reporter accountIds.
v1.1/v1.2 are additive: v1.0 commands and outputs are unchanged. Full reference in [SKILL.md](SKILL.md).

## Using it in other projects / tools
- The Claude and Copilot installs are user-level, so every project on the machine gets the skill. Pick the project per call with `--project KEY` (or `JIRA_PROJECT`).
- Tools that read only a repo-local instructions file: `~/.ai-skills/jira/install.sh file ./AGENTS.md` (or `GEMINI.md`, `.github/copilot-instructions.md`, ...).
- No config file (CI / temporary machines): set `JIRA_URL`, `JIRA_EMAIL`, `JIRA_TOKEN`, `JIRA_PROJECT`.
- Multiple sites/accounts: one profile each (`config init <name> ...`), switch with `config use <name>` or `--profile <name>`.

## Files
```
AGENTS.md        install/activation steps for AI agents
SKILL.md         command reference the AI follows (Claude skill format)
install.sh       auto | claude | copilot | file <path>
scripts/jira.py  the CLI
```
Credentials live only in `~/.config/jira/` (never in this repo).
