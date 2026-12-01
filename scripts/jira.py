#!/usr/bin/env python3
"""Jira CLI for AI agents. stdlib only. Site/account/token/project are all configurable.

Config precedence: CLI flags > env vars > profile file.
  flags: --site --email --token --project --profile
  env:   JIRA_URL JIRA_EMAIL JIRA_TOKEN JIRA_PROJECT JIRA_PROFILE
  file:  ~/.config/jira/<profile>.env  (default profile name in ~/.config/jira/default)
"""
import argparse, base64, getpass, json, os, re, stat, sys, urllib.request, urllib.error, urllib.parse

__version__ = "1.2.2"  # 1.2.2: refuse a field given twice (flag + --field: the later silently clobbered the earlier, e.g. description emptied); get --history. 1.2.1: stdin ('-') is always read as UTF-8 (was the console code page on Windows -> '?'). 1.2.0: opt-in --ids (accountIds of authors/assignee/reporter). 1.1.0: custom fields, links, assign, read extras. All additive; 1.0.x outputs unchanged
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
        # optional field-name aliases: JIRA_FIELD_AGENT_LOCK=customfield_11719 (profile file or env)
        "aliases": {k.upper(): v for k, v in list(f.items()) + list(os.environ.items()) if k.upper().startswith("JIRA_FIELD_")},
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
    if hasattr(sys.stderr, "reconfigure"): sys.stderr.reconfigure(encoding="utf-8")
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

# ---------- fields / users (additive helpers, v1.1) ----------
_CACHE = {}

def field_index(c):
    if "fields" not in _CACHE:
        _CACHE["fields"] = api(c, "GET", "/rest/api/3/field")
    return _CACHE["fields"]

def find_field(c, name):
    """name may be: alias (JIRA_FIELD_<NAME>), field id (customfield_123 / summary), or display name (case-insensitive)."""
    name = name.strip()
    alias = (c.get("aliases") or {}).get("JIRA_FIELD_" + re.sub(r"\W+", "_", name).upper())
    if alias: name = alias
    idx = field_index(c)
    hit = [f for f in idx if f.get("id") == name or f.get("key") == name]
    if not hit: hit = [f for f in idx if (f.get("name") or "").lower() == name.lower()]
    if not hit:
        if re.match(r"^customfield_\d+$", name): return {"id": name, "name": name, "schema": {}}
        die("unknown field '%s'. List with: jira.py fields %s" % (name, name))
    if len(hit) > 1:
        die("field name '%s' is ambiguous: %s. Use the id, or set alias JIRA_FIELD_%s=<id> in the profile." %
            (name, ", ".join("%s(%s)" % (f["id"], f.get("name")) for f in hit), re.sub(r"\W+", "_", name).upper()))
    return hit[0]

def resolve_user(c, who):
    if who.lower() in ("me", "self"): return api(c, "GET", "/rest/api/3/myself")["accountId"]
    if "@" not in who and " " not in who and re.match(r"^[0-9a-zA-Z:\-]{20,}$", who): return who  # looks like an accountId
    r = api(c, "GET", "/rest/api/3/user/search", params={"query": who})
    r = [u for u in r if u.get("accountType", "atlassian") == "atlassian"] or r
    exact = [u for u in r if who.lower() in ((u.get("emailAddress") or "").lower(), (u.get("displayName") or "").lower())]
    r = exact or r
    if len(r) == 1: return r[0]["accountId"]
    die("user '%s' %s: %s" % (who, "not found" if not r else "is ambiguous",
                              ", ".join("%s <%s>" % (u.get("displayName"), u.get("emailAddress") or u["accountId"]) for u in r[:8])))

def coerce(c, f, raw):
    """CLI text -> API value, driven by the field's schema. Empty string clears the field."""
    if raw == "": return None
    s = f.get("schema") or {}
    t, custom, system = s.get("type"), s.get("custom", ""), s.get("system", "")
    if t == "number":
        try: v = float(raw)
        except ValueError: die("field %s expects a number, got '%s'" % (f["id"], raw))
        return int(v) if v == int(v) else v
    if t == "string":
        return md2adf(raw) if (custom.endswith(":textarea") or system == "description") else raw
    if t in ("datetime", "date"): return raw
    if t == "option": return {"value": raw}
    if t == "user": return {"accountId": resolve_user(c, raw)}
    if t == "array":
        items = [x.strip() for x in raw.split(",") if x.strip()]
        it = s.get("items")
        if it == "option": return [{"value": x} for x in items]
        if it == "user": return [{"accountId": resolve_user(c, x)} for x in items]
        if it in ("string", None): return items
        return [{"name": x} for x in items]
    try: return json.loads(raw)
    except ValueError: return raw

def parse_fields(c, pairs, json_pairs):
    """--field NAME=VALUE (schema-coerced) and --field-json NAME=<raw JSON> -> {field_id: value}"""
    res = {}
    for kind, lst in (("text", pairs or []), ("json", json_pairs or [])):
        for p in lst:
            if "=" not in p: die("--field expects NAME=VALUE, got '%s'" % p)
            n, v = p.split("=", 1); f = find_field(c, n)
            if kind == "json":
                try: res[f["id"]] = json.loads(v)
                except ValueError as e: die("--field-json %s: invalid JSON (%s)" % (n, e))
            else: res[f["id"]] = coerce(c, f, v)
    return res

def merge_extra(fields, extra):
    """Apply --field/--field-json results on top of the dedicated flags, but REFUSE overlaps: previously
    `update --file spec.md --field "description="` wrote the spec and then silently overwrote it with an empty value."""
    clash = sorted(k for k in extra if k in fields)
    if clash:
        die("field(s) %s given twice (dedicated flag/--file AND --field/--field-json): use only one of them" % ", ".join(clash))
    fields.update(extra)

def render(v):
    """API value -> compact readable value."""
    if isinstance(v, dict):
        if v.get("type") == "doc": return adf2text(v).strip()
        for k in ("displayName", "value", "name"):
            if k in v: return v[k]
        return v
    if isinstance(v, list): return [render(x) for x in v]
    return v

def extra_fields(c, spec):
    """'a,b' -> ([ids], [(label, id)])"""
    pairs = []
    for n in [x for x in (spec or "").split(",") if x.strip()]:
        pairs.append((n.strip(), find_field(c, n)["id"]))
    return pairs

# ---------- commands ----------
def out(o):
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(o, ensure_ascii=False, indent=2))

def body_text(a, attr="text"):
    v = getattr(a, attr, None)
    if getattr(a, "file", None):
        return open(a.file, encoding="utf-8").read()
    if v == "-":
        # Always UTF-8: on Windows sys.stdin uses the console code page (e.g. cp950), which silently turns piped
        # UTF-8 text (heredocs, pipes) into '?' / mojibake before it ever reaches Jira.
        buf = getattr(sys.stdin, "buffer", None)
        return buf.read().decode("utf-8-sig") if buf is not None else sys.stdin.read()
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

def acct(u):
    """accountId of a user object, or None (unassigned / deleted user)."""
    return (u or {}).get("accountId")

def cmd_search(a, c):
    jql = a.jql
    if a.project and "project" not in jql.lower(): jql = "project=%s AND (%s)" % (a.project, jql)
    extra = extra_fields(c, getattr(a, "fields", None))
    ids = getattr(a, "ids", False)
    fl = "summary,status,issuetype,assignee" + (",reporter" if ids else "") + "".join("," + i for _, i in extra)
    params = {"jql": jql, "maxResults": 100 if getattr(a, "all", False) else a.max, "fields": fl}
    issues = []
    while True:
        r = api(c, "GET", "/rest/api/3/search/jql", params=params)
        issues += r.get("issues", [])
        if not getattr(a, "all", False) or r.get("isLast", True) or not r.get("nextPageToken") or len(issues) >= 5000: break
        params["nextPageToken"] = r["nextPageToken"]
    rows = []
    for i in issues:
        row = {"key": i["key"], "summary": i["fields"]["summary"], "status": i["fields"]["status"]["name"],
               "type": i["fields"]["issuetype"]["name"], "assignee": (i["fields"].get("assignee") or {}).get("displayName")}
        if ids: row["assigneeId"], row["reporterId"] = acct(i["fields"].get("assignee")), acct(i["fields"].get("reporter"))
        if extra: row["fields"] = {lbl: render(i["fields"].get(fid)) for lbl, fid in extra}
        rows.append(row)
    out(rows)

def cmd_get(a, c):
    extra = extra_fields(c, getattr(a, "fields", None))
    times, links = getattr(a, "times", False), getattr(a, "links", False)
    ids = getattr(a, "ids", False)
    fl = "summary,status,issuetype,assignee,description,labels,priority,comment" + (",reporter" if ids else "")
    if times: fl += ",created,updated"
    if links: fl += ",issuelinks"
    fl += "".join("," + i for _, i in extra)
    hist = getattr(a, "history", False)
    r = api(c, "GET", "/rest/api/3/issue/" + a.key, params=dict({"fields": fl}, **({"expand": "changelog"} if hist else {})))
    f = r["fields"]
    res = {"key": r["key"], "summary": f["summary"], "status": f["status"]["name"], "type": f["issuetype"]["name"],
           "assignee": (f.get("assignee") or {}).get("displayName"), "labels": f.get("labels"),
           "description": adf2text(f.get("description")).strip() if f.get("description") else None}
    if a.raw: res["description_adf"] = f.get("description")
    if times: res["created"], res["updated"] = f.get("created"), f.get("updated")
    if ids:
        res["assigneeId"], res["reporterId"] = acct(f.get("assignee")), acct(f.get("reporter"))
        res["reporter"] = (f.get("reporter") or {}).get("displayName")
    if extra: res["fields"] = {lbl: render(f.get(fid)) for lbl, fid in extra}
    if links:
        res["links"] = []
        for l in f.get("issuelinks", []):
            o = l.get("outwardIssue") or l.get("inwardIssue") or {}
            res["links"].append({"id": l["id"], "relation": l["type"]["outward"] if "outwardIssue" in l else l["type"]["inward"],
                                 "key": o.get("key"), "summary": (o.get("fields") or {}).get("summary"),
                                 "status": ((o.get("fields") or {}).get("status") or {}).get("name")})
    if hist:
        res["history"] = []
        for h in (r.get("changelog") or {}).get("histories", []):
            ch = []
            for it in h.get("items", []):
                fr, to = it.get("fromString") or "", it.get("toString") or ""
                ch.append({"field": it.get("field"), "from": fr[:80], "to": to[:80], "from_len": len(fr), "to_len": len(to)})
            res["history"].append({"at": h.get("created"), "by": (h.get("author") or {}).get("accountId"),
                                   "byName": (h.get("author") or {}).get("displayName"), "changes": ch})
    if a.comments:
        res["comments"] = []
        for x in f.get("comment", {}).get("comments", []):
            cm = {"id": x["id"], "author": x["author"]["displayName"], "text": adf2text(x["body"]).strip()}
            if times: cm["created"], cm["updated"] = x.get("created"), x.get("updated")
            if ids: cm["authorId"], cm["authorType"] = acct(x.get("author")), (x.get("author") or {}).get("accountType")
            res["comments"].append(cm)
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
    if getattr(a, "assignee", None): fields["assignee"] = None if a.assignee.lower() in ("none", "unassigned") else {"accountId": resolve_user(c, a.assignee)}
    merge_extra(fields, parse_fields(c, getattr(a, "field", None), getattr(a, "field_json", None)))
    r = api(c, "POST", "/rest/api/3/issue", {"fields": fields})
    out({"key": r["key"], "url": "%s/browse/%s" % (c["url"], r["key"])})

def cmd_update(a, c):
    fields = {}
    if a.summary: fields["summary"] = a.summary
    d = body_text(a, "description")
    if d is not None: fields["description"] = md2adf(d)
    if a.labels: fields["labels"] = a.labels.split(",")
    if getattr(a, "assignee", None): fields["assignee"] = None if a.assignee.lower() in ("none", "unassigned") else {"accountId": resolve_user(c, a.assignee)}
    merge_extra(fields, parse_fields(c, getattr(a, "field", None), getattr(a, "field_json", None)))
    if not fields: die("nothing to update")
    api(c, "PUT", "/rest/api/3/issue/" + a.key, {"fields": fields})
    out({"key": a.key, "updated": list(fields)})

# ---------- new commands (v1.1, additive) ----------
def cmd_fields(a, c):
    flt = (a.filter or "").lower()
    rows = [{"id": f["id"], "name": f.get("name"), "type": (f.get("schema") or {}).get("type"), "custom": bool(f.get("custom"))}
            for f in field_index(c)
            if (not a.custom or f.get("custom")) and (not flt or flt in (f.get("name") or "").lower() or flt in f["id"].lower())]
    out(rows)

def cmd_assign(a, c):
    who = a.assignee
    aid = None if who.lower() in ("none", "unassigned") else resolve_user(c, who)
    api(c, "PUT", "/rest/api/3/issue/%s/assignee" % a.key, {"accountId": aid})
    out({"key": a.key, "assignee": who})

def cmd_link_types(a, c):
    out([{"name": t["name"], "outward": t["outward"], "inward": t["inward"]} for t in api(c, "GET", "/rest/api/3/issueLinkType").get("issueLinkTypes", [])])

def cmd_link(a, c):
    """link A blocks B  /  link A "is blocked by" B  /  link A Blocks B (type name = outward direction)"""
    types = api(c, "GET", "/rest/api/3/issueLinkType").get("issueLinkTypes", [])
    w = a.relation.strip().lower()
    for t in types:
        if w in (t["name"].lower(), t["outward"].lower()): out_k, in_k = a.key, a.other; break
        if w == t["inward"].lower(): in_k, out_k = a.key, a.other; break
    else:
        die("unknown link type '%s'. Available: %s" % (a.relation, "; ".join("%s [%s / %s]" % (t["name"], t["outward"], t["inward"]) for t in types)))
    api(c, "POST", "/rest/api/3/issueLink", {"type": {"name": t["name"]}, "inwardIssue": {"key": out_k}, "outwardIssue": {"key": in_k}})
    out({"linked": "%s %s %s" % (out_k, t["outward"], in_k)})

def cmd_unlink(a, c):
    if not a.yes: die("refusing to remove link %s without --yes (confirm with the user first)" % a.id)
    api(c, "DELETE", "/rest/api/3/issueLink/" + a.id)
    out({"id": a.id, "removed": True})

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
    p.add_argument("--version", action="version", version="jira.py " + __version__)
    s = p.add_subparsers(dest="cmd", required=True)
    def add(name, fn, *args, **kw):
        sp = s.add_parser(name, parents=[g], conflict_handler="resolve"); sp.set_defaults(fn=fn)
        for ar, k in args: sp.add_argument(*ar, **k)
        return sp
    sp = add("config", cmd_config, (["action"], {"choices": ["init", "list", "use", "show"]}), (["name"], {"nargs": "?"}),
             (["--token-stdin"], {"action": "store_true"}), (["--set-default"], {"action": "store_true"}))
    add("whoami", cmd_whoami); add("projects", cmd_projects)
    fld = [(["--field"], {"action": "append", "metavar": "NAME=VALUE", "help": "set any field by name/id/alias; value coerced by field type; empty value clears (repeatable)"}),
           (["--field-json"], {"action": "append", "metavar": "NAME=JSON", "help": "set a field to a raw JSON value (repeatable)"}),
           (["--assignee"], {"help": "email | display name | accountId | me | none"})]
    add("search", cmd_search, (["jql"], {}), (["--max"], {"type": int, "default": 20}),
        (["--fields"], {"help": "extra fields to include, comma-separated names/ids (adds a 'fields' object per row)"}),
        (["--all"], {"action": "store_true", "help": "follow pagination (ignores --max, cap 5000)"}),
        (["--ids"], {"action": "store_true", "help": "add assigneeId / reporterId (accountIds) to each row"}))
    add("get", cmd_get, (["key"], {}), (["--comments"], {"action": "store_true"}), (["--raw"], {"action": "store_true"}),
        (["--fields"], {"help": "extra fields to include, comma-separated names/ids (adds a 'fields' object)"}),
        (["--times"], {"action": "store_true", "help": "add created/updated to the issue and to each comment"}),
        (["--links"], {"action": "store_true", "help": "add issue links (with link ids)"}),
        (["--ids"], {"action": "store_true", "help": "add assigneeId/reporterId/reporter, and authorId/authorType on each comment (accountIds)"}),
        (["--history"], {"action": "store_true", "help": "add the change history (who changed which field when; text fields as short previews + lengths)"}))
    add("create", cmd_create, (["summary"], {}), (["--type"], {"default": "Task"}), (["--description", "-d"], {"help": "Markdown; '-' = stdin"}),
        (["--file"], {"help": "read description from file"}), (["--parent"], {}), (["--labels"], {}), *fld)
    add("update", cmd_update, (["key"], {}), (["--summary"], {}), (["--description", "-d"], {}), (["--file"], {}), (["--labels"], {}), *fld)
    add("fields", cmd_fields, (["filter"], {"nargs": "?", "help": "substring of name/id"}), (["--custom"], {"action": "store_true"}))
    add("assign", cmd_assign, (["key"], {}), (["assignee"], {"help": "email | display name | accountId | me | none"}))
    add("link-types", cmd_link_types)
    add("link", cmd_link, (["key"], {}), (["relation"], {"help": "e.g. blocks | 'is blocked by' | relates to | link type name"}), (["other"], {}))
    add("unlink", cmd_unlink, (["id"], {"help": "link id from: get KEY --links"}), (["--yes"], {"action": "store_true"}))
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
