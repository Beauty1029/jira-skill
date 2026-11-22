#!/usr/bin/env python3
"""Jira CLI for AI agents. stdlib only. Site/account/token/project are all configurable.

Config precedence: CLI flags > env vars > profile file.
  flags: --site --email --token --project --profile
  env:   JIRA_URL JIRA_EMAIL JIRA_TOKEN JIRA_PROJECT JIRA_PROFILE
  file:  ~/.config/jira/<profile>.env  (default profile name in ~/.config/jira/default)
"""
import argparse, base64, getpass, json, os, re, stat, sys, urllib.request, urllib.error, urllib.parse

CFG_DIR = os.path.expanduser("~/.config/jira")

# ---------- config ----------
def read_env_file(path):
    d = {}
    try:
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                d[k.strip()] = v.strip().strip('"').strip("'")
    except FileNotFoundError:
        pass
    return d

def default_profile():
    try:
        return open(os.path.join(CFG_DIR, "default")).read().strip()
    except FileNotFoundError:
        return None

def resolve(a):
    prof = a.profile or os.environ.get("JIRA_PROFILE") or default_profile()
    f = read_env_file(os.path.join(CFG_DIR, prof + ".env")) if prof else {}
    def pick(flag, key):
        return flag or os.environ.get(key) or f.get(key)
    c = {
        "url": pick(a.site, "JIRA_URL"), "email": pick(a.email, "JIRA_EMAIL"),
        "token": pick(a.token, "JIRA_TOKEN"), "project": pick(a.project, "JIRA_PROJECT"),
        "profile": prof,
    }
    if c["url"]:
        c["url"] = c["url"].rstrip("/")
        if not c["url"].startswith("http"):
            c["url"] = "https://" + c["url"]
    return c

def need(c, *keys):
    miss = [k for k in keys if not c.get(k)]
    if miss:
        die("missing config: %s. Run: jira.py config init --site URL --email EMAIL (token via prompt/--token-stdin)" % ", ".join(miss))

def die(msg, code=1):
    print("ERROR: " + msg, file=sys.stderr); sys.exit(code)

# ---------- http ----------
def api(c, method, path, body=None, params=None, ok_empty=True):
    need(c, "url", "email", "token")
    url = c["url"] + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", "Basic " + base64.b64encode(("%s:%s" % (c["email"], c["token"])).encode()).decode())
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        msg = e.read().decode()[:600]
        die("HTTP %d %s %s -> %s" % (e.code, method, path, msg))
    except urllib.error.URLError as e:
        die("connection failed: %s" % e.reason)

# ---------- markdown -> ADF ----------
INLINE = re.compile(r"(`[^`]+`|\*\*[^*]+\*\*|__[^_]+__|~~[^~]+~~|\+\+[^+]+\+\+|\*[^*\n]+\*|_[^_\n]+_|\[[^\]]+\]\([^)]+\)|\{color:#[0-9a-fA-F]{6}\}.+?\{color\})")

def inline(text):
    out, pos = [], 0
    def t(s, marks=None):
        if s:
            n = {"type": "text", "text": s}
            if marks: n["marks"] = marks
            out.append(n)
    for m in INLINE.finditer(text):
        t(text[pos:m.start()]); s = m.group(0); pos = m.end()
        if s.startswith("`"): t(s[1:-1], [{"type": "code"}])
        elif s.startswith("**") or s.startswith("__"): t(s[2:-2], [{"type": "strong"}])
        elif s.startswith("~~"): t(s[2:-2], [{"type": "strike"}])
        elif s.startswith("++"): t(s[2:-2], [{"type": "underline"}])
        elif s.startswith("["):
            mm = re.match(r"\[([^\]]+)\]\(([^)]+)\)", s); t(mm.group(1), [{"type": "link", "attrs": {"href": mm.group(2)}}])
        elif s.startswith("{color:"):
            mm = re.match(r"\{color:(#[0-9a-fA-F]{6})\}(.+?)\{color\}", s); t(mm.group(2), [{"type": "textColor", "attrs": {"color": mm.group(1)}}])
        else: t(s[1:-1], [{"type": "em"}])
    t(text[pos:])
    return out

def para(text):
    return {"type": "paragraph", "content": inline(text)} if text else {"type": "paragraph"}

def md2adf(md):
    """Supports: # headings, **b** *i* ~~s~~ ++u++ `code` [t](url) {color:#rrggbb}x{color},
    -/* bullets, 1. numbered, > quote, ``` code blocks, --- rule, :::info|note|warning|success|error panels."""
    lines = md.replace("\r\n", "\n").split("\n")
    blocks, i = [], 0
    while i < len(lines):
        ln = lines[i]
        if not ln.strip(): i += 1; continue
        m = re.match(r"^```(\w*)\s*$", ln)
        if m:
            i += 1; buf = []
            while i < len(lines) and not lines[i].startswith("```"): buf.append(lines[i]); i += 1
            i += 1
            node = {"type": "codeBlock", "content": [{"type": "text", "text": "\n".join(buf)}] if buf else []}
            if m.group(1): node["attrs"] = {"language": m.group(1)}
            blocks.append(node); continue
        m = re.match(r"^:::(info|note|warning|success|error)\s*$", ln)
        if m:
            i += 1; buf = []
            while i < len(lines) and lines[i].strip() != ":::": buf.append(lines[i]); i += 1
            i += 1
            inner = md2adf("\n".join(buf))["content"] or [para("")]
            blocks.append({"type": "panel", "attrs": {"panelType": m.group(1)}, "content": inner}); continue
        m = re.match(r"^(#{1,6})\s+(.*)$", ln)
        if m:
            blocks.append({"type": "heading", "attrs": {"level": len(m.group(1))}, "content": inline(m.group(2))}); i += 1; continue
        if re.match(r"^(-{3,}|\*{3,})\s*$", ln):
            blocks.append({"type": "rule"}); i += 1; continue
        if ln.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].startswith(">"): buf.append(lines[i].lstrip(">").strip()); i += 1
            blocks.append({"type": "blockquote", "content": [para(" ".join(buf))]}); continue
        m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", ln)
        if m:
            ordered = m.group(2)[0].isdigit(); items = []
            while i < len(lines):
                mm = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", lines[i])
                if not mm or mm.group(2)[0].isdigit() != ordered: break
                items.append({"type": "listItem", "content": [para(mm.group(3))]}); i += 1
            blocks.append({"type": "orderedList" if ordered else "bulletList", "content": items}); continue
        buf = []
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#{1,6}\s|```|>|:::|\s*([-*]|\d+\.)\s)", lines[i]):
            buf.append(lines[i]); i += 1
        if not buf: buf = [ln]; i += 1
        node = {"type": "paragraph", "content": []}
        for k, b in enumerate(buf):
            if k: node["content"].append({"type": "hardBreak"})
            node["content"] += inline(b)
        blocks.append(node)
    return {"type": "doc", "version": 1, "content": blocks}

def adf2text(n):
    if not isinstance(n, dict): return ""
    t = n.get("type")
    if t == "text": return n.get("text", "")
    if t == "hardBreak": return "\n"
    inner = "".join(adf2text(x) for x in n.get("content", []))
    if t in ("paragraph", "heading", "codeBlock", "blockquote", "panel"): return inner + "\n"
    if t == "listItem": return "- " + inner.strip() + "\n"
    return inner

# ---------- commands ----------
def out(o):
    print(json.dumps(o, ensure_ascii=False, indent=2))

def body_text(a, attr="text"):
    v = getattr(a, attr, None)
    if getattr(a, "file", None):
        return open(a.file, encoding="utf-8").read()
    if v == "-": return sys.stdin.read()
    return v

def cmd_config(a, c):
    if a.action == "init":
        prof = a.name or a.profile or "default"
        site = a.site or input("Jira site URL (e.g. https://xxx.atlassian.net): ").strip()
        email = a.email or input("Account email: ").strip()
        if a.token_stdin: token = sys.stdin.readline().strip()
        else: token = a.token or getpass.getpass("API token (hidden): ").strip()
        os.makedirs(CFG_DIR, mode=0o700, exist_ok=True)
        p = os.path.join(CFG_DIR, prof + ".env")
        lines = ["JIRA_URL=" + site.rstrip("/"), "JIRA_EMAIL=" + email, "JIRA_TOKEN=" + token]
        if a.project: lines.append("JIRA_PROJECT=" + a.project)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f: f.write("\n".join(lines) + "\n")
        os.chmod(p, 0o600)
        if a.set_default or not default_profile():
            open(os.path.join(CFG_DIR, "default"), "w").write(prof)
        print("saved profile '%s' -> %s (mode 600)" % (prof, p))
    elif a.action == "list":
        d = default_profile()
        for fn in sorted(os.listdir(CFG_DIR)) if os.path.isdir(CFG_DIR) else []:
            if fn.endswith(".env"):
                n = fn[:-4]; f = read_env_file(os.path.join(CFG_DIR, fn))
                print("%s%s  %s  %s  project=%s" % ("* " if n == d else "  ", n, f.get("JIRA_URL"), f.get("JIRA_EMAIL"), f.get("JIRA_PROJECT", "-")))
    elif a.action == "use":
        if not a.name: die("usage: config use <profile>")
        if not os.path.exists(os.path.join(CFG_DIR, a.name + ".env")): die("no such profile")
        open(os.path.join(CFG_DIR, "default"), "w").write(a.name); print("default profile = " + a.name)
    elif a.action == "show":
        print(json.dumps({k: (("***" + v[-4:]) if k == "token" and v else v) for k, v in c.items()}, indent=2))

def cmd_whoami(a, c):
    r = api(c, "GET", "/rest/api/3/myself")
    out({"site": c["url"], "displayName": r.get("displayName"), "accountId": r.get("accountId"), "active": r.get("active")})

def cmd_projects(a, c):
    r = api(c, "GET", "/rest/api/3/project/search", params={"maxResults": 100})
    out([{"key": p["key"], "name": p["name"]} for p in r.get("values", [])])

def cmd_search(a, c):
    jql = a.jql
    if a.project and "project" not in jql.lower(): jql = "project=%s AND (%s)" % (a.project, jql)
    r = api(c, "GET", "/rest/api/3/search/jql", params={"jql": jql, "maxResults": a.max, "fields": "summary,status,issuetype,assignee"})
    out([{"key": i["key"], "summary": i["fields"]["summary"], "status": i["fields"]["status"]["name"],
          "type": i["fields"]["issuetype"]["name"], "assignee": (i["fields"].get("assignee") or {}).get("displayName")} for i in r.get("issues", [])])

def cmd_get(a, c):
    r = api(c, "GET", "/rest/api/3/issue/" + a.key, params={"fields": "summary,status,issuetype,assignee,description,labels,priority,comment"})
    f = r["fields"]
    res = {"key": r["key"], "summary": f["summary"], "status": f["status"]["name"], "type": f["issuetype"]["name"],
           "assignee": (f.get("assignee") or {}).get("displayName"), "labels": f.get("labels"),
           "description": adf2text(f.get("description")).strip() if f.get("description") else None}
    if a.raw: res["description_adf"] = f.get("description")
    if a.comments:
        res["comments"] = [{"id": x["id"], "author": x["author"]["displayName"], "text": adf2text(x["body"]).strip()} for x in f.get("comment", {}).get("comments", [])]
    out(res)

def issuetype(c, proj, name):
    r = api(c, "GET", "/rest/api/3/issue/createmeta/%s/issuetypes" % proj)
    for t in r.get("issueTypes", []):
        if t["name"] == name or t["id"] == name: return {"id": t["id"]}
    die("issue type '%s' not found in %s. Available: %s" % (name, proj, ", ".join(t["name"] for t in r.get("issueTypes", []))))

def cmd_create(a, c):
    proj = a.project or c["project"]
    if not proj: die("project required: --project KEY or JIRA_PROJECT / profile")
    fields = {"project": {"key": proj}, "issuetype": issuetype(c, proj, a.type), "summary": a.summary}
    d = body_text(a, "description")
    if d: fields["description"] = md2adf(d)
    if a.parent: fields["parent"] = {"key": a.parent}
    if a.labels: fields["labels"] = a.labels.split(",")
    r = api(c, "POST", "/rest/api/3/issue", {"fields": fields})
    out({"key": r["key"], "url": "%s/browse/%s" % (c["url"], r["key"])})

def cmd_update(a, c):
    fields = {}
    if a.summary: fields["summary"] = a.summary
    d = body_text(a, "description")
    if d is not None: fields["description"] = md2adf(d)
    if a.labels: fields["labels"] = a.labels.split(",")
    if not fields: die("nothing to update")
    api(c, "PUT", "/rest/api/3/issue/" + a.key, {"fields": fields})
    out({"key": a.key, "updated": list(fields)})

def cmd_comment(a, c):
    t = body_text(a)
    if not t: die("comment text required (arg, --file, or '-' for stdin)")
    r = api(c, "POST", "/rest/api/3/issue/%s/comment" % a.key, {"body": md2adf(t)})
    out({"key": a.key, "commentId": r["id"]})

def cmd_transition(a, c):
    r = api(c, "GET", "/rest/api/3/issue/%s/transitions" % a.key)
    ts = r.get("transitions", [])
    if not a.status:
        out([{"id": t["id"], "name": t["name"], "to": t["to"]["name"]} for t in ts]); return
    for t in ts:
        if a.status in (t["id"], t["name"], t["to"]["name"]):
            api(c, "POST", "/rest/api/3/issue/%s/transitions" % a.key, {"transition": {"id": t["id"]}})
            out({"key": a.key, "status": t["to"]["name"]}); return
    die("no transition '%s'. Available: %s" % (a.status, ", ".join("%s(->%s)" % (t["name"], t["to"]["name"]) for t in ts)))

def cmd_delete(a, c):
    if not a.yes: die("refusing to delete %s without --yes (confirm with the user first)" % a.key)
    api(c, "DELETE", "/rest/api/3/issue/" + a.key)
    out({"key": a.key, "deleted": True})

def cmd_md2adf(a, c):
    out(md2adf(body_text(a)))

def main():
    g = argparse.ArgumentParser(add_help=False)
    for f in ("--site", "--email", "--token", "--project", "--profile"):
        g.add_argument(f, default=argparse.SUPPRESS)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, parents=[g])
    s = p.add_subparsers(dest="cmd", required=True)
    def add(name, fn, *args, **kw):
        sp = s.add_parser(name, parents=[g], conflict_handler="resolve"); sp.set_defaults(fn=fn)
        for ar, k in args: sp.add_argument(*ar, **k)
        return sp
    sp = add("config", cmd_config, (["action"], {"choices": ["init", "list", "use", "show"]}), (["name"], {"nargs": "?"}),
             (["--token-stdin"], {"action": "store_true"}), (["--set-default"], {"action": "store_true"}))
    add("whoami", cmd_whoami); add("projects", cmd_projects)
    add("search", cmd_search, (["jql"], {}), (["--max"], {"type": int, "default": 20}))
    add("get", cmd_get, (["key"], {}), (["--comments"], {"action": "store_true"}), (["--raw"], {"action": "store_true"}))
    add("create", cmd_create, (["summary"], {}), (["--type"], {"default": "Task"}), (["--description", "-d"], {"help": "Markdown; '-' = stdin"}),
        (["--file"], {"help": "read description from file"}), (["--parent"], {}), (["--labels"], {}))
    add("update", cmd_update, (["key"], {}), (["--summary"], {}), (["--description", "-d"], {}), (["--file"], {}), (["--labels"], {}))
    add("comment", cmd_comment, (["key"], {}), (["text"], {"nargs": "?", "help": "Markdown; '-' = stdin"}), (["--file"], {}))
    add("transition", cmd_transition, (["key"], {}), (["status"], {"nargs": "?", "help": "omit to list"}))
    add("delete", cmd_delete, (["key"], {}), (["--yes"], {"action": "store_true"}))
    add("md2adf", cmd_md2adf, (["text"], {"help": "Markdown; '-' = stdin"}), (["--file"], {}))
    a = p.parse_args()
    for f in ("site", "email", "token", "project", "profile"):
        if not hasattr(a, f): setattr(a, f, None)
    a.fn(a, resolve(a))

if __name__ == "__main__":
    main()
