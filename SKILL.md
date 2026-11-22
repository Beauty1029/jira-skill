---
name: jira
description: Read and write Jira issues (search, get, create, update, comment, transition, delete) with rich-text (Markdown -> Jira formatting) descriptions and comments. Use whenever the user asks to look up, create, edit, comment on, move or delete a Jira ticket/工單.
---

# Jira skill

Single CLI: `python3 ~/.ai-skills/jira/scripts/jira.py <command>` (stdlib only, no installs).
Site, account, API token and default project are all configurable — nothing is hardcoded.

## Configuration (precedence: flags > env vars > profile file)
| Setting | Flag | Env | Profile key |
|---|---|---|---|
| Site URL | `--site` | `JIRA_URL` | `JIRA_URL` |
| Account email | `--email` | `JIRA_EMAIL` | `JIRA_EMAIL` |
| API token | `--token` | `JIRA_TOKEN` | `JIRA_TOKEN` |
| Default project | `--project` | `JIRA_PROJECT` | `JIRA_PROJECT` |
| Profile name | `--profile` | `JIRA_PROFILE` | — |

Profiles live in `~/.config/jira/<name>.env` (mode 600); `~/.config/jira/default` names the default one.

First-time setup (token is prompted hidden, or piped with `--token-stdin`):
```
jira.py config init boris-lin --site https://xxx.atlassian.net --email me@x.com --project ABC --set-default
jira.py config list | use <name> | show
```
Prefer `--token-stdin` / the prompt over `--token` (flags are visible in `ps`).

## Commands
```
whoami                                  verify connection
projects                                list projects
search "<JQL>" [--max N]                bare JQL is auto-scoped to the default project
get KEY [--comments] [--raw]
create "Summary" [--type Task] [-d "markdown"|-] [--file f.md] [--parent KEY] [--labels a,b] [--project KEY]
update KEY [--summary S] [-d markdown|-] [--file f.md] [--labels a,b]
comment KEY "markdown" | - | --file f.md
transition KEY [status]                 omit status to list available transitions
delete KEY --yes
md2adf "markdown"                       preview the Jira (ADF) conversion
```
Issue type names are per-project (e.g. Task/任務); `create` errors with the valid list if wrong.

## Rich text (descriptions AND comments)
Markdown is converted to Jira formatting: `# headings`, `**bold**`, `*italic*`, `~~strike~~`, `++underline++`,
`` `code` ``, `[text](url)`, `{color:#de350b}red{color}`, `- bullets`, `1. numbered`, `> quote`,
fenced ``` code blocks (with language), `---` rule, and panels:
```
:::info
text   (also: note | warning | success | error)
:::
```
For multi-line text use stdin or a file: `jira.py comment ABC-1 - <<'EOF' ... EOF`.

## Rules for the agent
- **Delete is destructive and irreversible**: ask the user first; only then run with `--yes`.
- Never print the API token or write it into project files / git.
- Output is compact JSON; use `get` for one issue rather than dumping raw API responses.
- On HTTP 401/403 re-check `whoami`; on 400 read the error body (usually wrong issue type/field).
