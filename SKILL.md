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
search "<JQL>" [--max N] [--all] [--fields a,b] [--ids]   bare JQL is auto-scoped to the default project
get KEY [--comments] [--raw] [--fields a,b] [--times] [--links] [--ids] [--history]
create "Summary" [--type Task] [-d "markdown"|-] [--file f.md] [--parent KEY] [--labels a,b] [--project KEY]
                 [--field NAME=VALUE]... [--field-json NAME=JSON]... [--assignee WHO]
update KEY [--summary S] [-d markdown|-] [--file f.md] [--labels a,b]
           [--field NAME=VALUE]... [--field-json NAME=JSON]... [--assignee WHO]
comment KEY "markdown" | - | --file f.md
transition KEY [status]                 omit status to list available transitions
assign KEY WHO                          WHO = email | display name | accountId | me | none
fields [filter] [--custom]              list field names -> ids (find custom field ids here)
link-types                              list link types and their outward/inward phrases
link KEY RELATION OTHER                 e.g. link A-1 blocks A-2 | link A-1 "is blocked by" A-2 | link A-1 "relates to" A-3
unlink LINK_ID --yes                    link ids come from: get KEY --links
delete KEY --yes
md2adf "markdown"                       preview the Jira (ADF) conversion
--version
```
Issue type names are per-project (e.g. Task/任務); the default `--type Task` fails where the project uses localized names
(e.g. POC1 has 任務/故事/漏洞/子任務/大型工作 -> pass `--type 任務`). `create` errors with the valid list if wrong.

Markdown notes: panels (`:::info|note|warning|success|error` ... `:::`) only convert when the opening `:::info` is alone on its
line and the closing `:::` is on its own line; otherwise the text is left as a plain paragraph. Preview with `md2adf`.

## Custom fields, assignee, links (v1.1)
- **Fields are addressed by name, id, or alias** — never hardcode `customfield_NNNNN`; ids differ per Jira site, names don't.
  `--field "Agent Lock=orch-0708-a3f2"`, `--field "Reopen Count=3"`, `--field "Stage Entered At=2026-11-25T10:00:00.000+0800"`.
  The value is converted using the field's type (text, number, date/datetime, option, user, multi-value `a,b`, rich-text → ADF).
  Empty value clears the field (`--field "Agent Lock="`). Raw escape hatch: `--field-json NAME='{"value":"x"}'`.
- A raw `customfield_NNNNN` id always works. If two fields share a display name the command refuses and lists the ids;
  pin one with an alias in the profile file (or env): `JIRA_FIELD_AGENT_LOCK=customfield_10046` → `--field "agent lock=..."`.
- **Read extras are opt-in** so default output stays small: `get KEY --fields "Agent Lock,Updated" --times --links --comments`;
  `search "<JQL>" --fields "Agent Lock,Updated" --all`. `--times` adds `created`/`updated` to the issue and each comment.
  Extra values appear under a `fields` object keyed by the name you typed.
- A field must be on the project's create/edit screen to be writable; otherwise Jira answers HTTP 400 (the message is shown).

## Who wrote it: accountIds (v1.2)
Display names are not unique and not stable. Add `--ids` to get stable accountIds:
`get KEY --comments --ids` adds `assigneeId`, `reporterId`, `reporter`, and per comment `authorId` + `authorType`
(`atlassian` = person, `app` = bot/integration); `search ... --ids` adds `assigneeId`/`reporterId` per row.
Compare them with `whoami` (its `accountId`) to tell "my own comment/ticket" from someone else's, or to check that a comment came
from a registered approver. Without `--ids` the output has no extra keys (and no extra fields are requested).

## Backward compatibility (guarantee)
Version 1.2 (like 1.1) is **additive only**. Every 1.0 / 1.1 command, flag, output shape and HTTP request is unchanged when the new flags/commands
are not used (checked by replaying the earlier commands against the previous and new version with identical fake responses). Frameworks or sessions
written against 1.0 keep working without edits, and a profile file without `JIRA_FIELD_*` keys behaves exactly as before.
Check the installed version with `jira.py --version`.

## Mapping from Atlassian-MCP-style operations (for frameworks written against the MCP, e.g. SDLC framework v2)
| MCP-style operation | this CLI |
|---|---|
| search issues (JQL) | `search "<JQL>" [--all] [--fields ...]` |
| get issue / get comments | `get KEY --comments [--times]` |
| create / edit issue | `create ...` / `update KEY ...` (custom fields via `--field`) |
| add comment | `comment KEY ...` |
| get transitions, then transition | `transition KEY` (lists, ids are per current status) then `transition KEY "<status>"` |
| create issue link | `link KEY blocks OTHER` |
| lookup account id / assign | `assign KEY WHO` |
| read/write a custom field (e.g. Agent Lock) | `get KEY --fields "Agent Lock"` / `update KEY --field "Agent Lock=..."` |
| field metadata | `fields [filter] --custom` |
Not covered (use the Jira UI or REST directly): worklogs, Confluence, Compass, attachments.
Note: comments are authored by the account whose token is configured — if the same account is used by a human and by agents,
prefix agent comments with an identifier (e.g. `[agent-id]`) so they can be told apart.

## A field given twice is refused (v1.2.2)
`update`/`create` refuse to run when the same field is set by a dedicated flag AND by `--field`/`--field-json`
(e.g. `update KEY --file spec.md --field "description="`). Before 1.2.2 the later one silently won, so that exact command emptied
the description it had just written. Set a field one way only. `get KEY --history` shows who changed which field when
(text fields as 80-char previews plus lengths) - use it to audit a ticket.

## Text encoding
Text given as an argument, via `--file` (read as UTF-8) or on stdin (`-`, read as UTF-8 since 1.2.1) reaches Jira intact.
Before 1.2.1, on Windows, text piped on stdin (heredocs, pipes) was decoded with the console code page and arrived as `?`:
if you see `?????` in a Jira field that was written with `-d -` / `comment ... -` on 1.2.0 or older, rewrite it.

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
