"""v1.2.2: a field given twice is refused (no request sent); get --history reports who changed what."""
import contextlib, importlib.util, io, json, os, sys

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "jira.py")
spec = importlib.util.spec_from_file_location("jira", SCRIPT)
jira = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jira)

CALLS = []
FIELDS = [{"id": "description", "name": "Description", "schema": {"type": "string", "system": "description"}},
          {"id": "summary", "name": "Summary", "schema": {"type": "string", "system": "summary"}},
          {"id": "customfield_1", "name": "Agent Lock", "custom": True, "schema": {"type": "string"}}]
ISSUE = {"key": "T-1", "changelog": {"histories": [
    {"created": "2026-12-01T18:28:40.000+0800", "author": {"accountId": "acc-m2", "displayName": "AI team2"},
     "items": [{"field": "description", "fromString": "x" * 200, "toString": None}]}]},
    "fields": {"summary": "S", "status": {"name": "Ready"}, "issuetype": {"name": "Story"}, "description": None, "labels": [],
               "comment": {"comments": []}}}


def fake_api(c, method, path, body=None, params=None, ok_empty=True):
    CALLS.append((method, path, body, params))
    if path == "/rest/api/3/field":
        return FIELDS
    if path == "/rest/api/3/issue/createmeta/P/issuetypes":
        return {"issueTypes": [{"id": "1", "name": "Task"}]}
    if path.startswith("/rest/api/3/issue/") and method == "GET":
        return ISSUE
    return {}


def run(argv):
    CALLS.clear()
    jira.api = fake_api
    out, err = io.StringIO(), io.StringIO()
    old = sys.argv
    sys.argv = ["jira.py", "--site", "https://x.atlassian.net", "--email", "e@x.com", "--token", "t", "--project", "P"] + argv
    code = 0
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            jira.main()
    except SystemExit as e:
        code = e.code
    finally:
        sys.argv = old
    return out.getvalue(), err.getvalue(), code


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " :: %s" % (extra,)))
    return cond


ok = True
spec_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_spec.md")
with open(spec_file, "w", encoding="utf-8") as f:
    f.write("# spec\n")
try:
    o, e, code = run(["update", "T-1", "--file", spec_file, "--field", "description="])
    ok &= check("--file + --field description= refused", code == 1 and "given twice" in e and not [c for c in CALLS if c[0] == "PUT"], (code, e, CALLS))
    o, e, code = run(["update", "T-1", "-d", "text", "--field-json", 'description={"type":"doc"}'])
    ok &= check("-d + --field-json description refused", code == 1 and "given twice" in e)
    o, e, code = run(["update", "T-1", "--summary", "New", "--field", "Summary=Other"])
    ok &= check("--summary + --field Summary refused", code == 1 and "given twice" in e)
    o, e, code = run(["update", "T-1", "--file", spec_file])
    ok &= check("--file alone still works", code == 0 and [c for c in CALLS if c[0] == "PUT"][0][2]["fields"]["description"]["type"] == "doc", (code, e))
    o, e, code = run(["update", "T-1", "--file", spec_file, "--field", "Agent Lock=m1/x"])
    ok &= check("--file + a DIFFERENT field still works", code == 0 and "customfield_1" in [c for c in CALLS if c[0] == "PUT"][0][2]["fields"], (code, e))
    o, e, code = run(["create", "S", "--type", "Task", "-d", "t", "--field", "description=x"])
    ok &= check("create: -d + --field description refused", code == 1 and "given twice" in e)
    o, e, code = run(["get", "T-1", "--history"])
    h = json.loads(o)["history"]
    ok &= check("get --history", h[0]["by"] == "acc-m2" and h[0]["changes"][0] == {"field": "description", "from": "x" * 80, "to": "", "from_len": 200, "to_len": 0}, h)
    ok &= check("history requests the changelog", CALLS[-1][3].get("expand") == "changelog", CALLS[-1])
    o, e, code = run(["get", "T-1"])
    ok &= check("get without --history: no history, no expand", "history" not in json.loads(o) and "expand" not in CALLS[-1][3], CALLS[-1])
    o, e, code = run(["--version"])
finally:
    os.remove(spec_file)
print("FAILED" if not ok else "ALL PASSED")
sys.exit(0 if ok else 1)
