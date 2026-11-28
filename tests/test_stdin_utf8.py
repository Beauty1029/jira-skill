"""Regression test: UTF-8 text piped on stdin must reach the request body intact, whatever the console code page is."""
import importlib.util, io, os, subprocess, sys

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "jira.py")
spec = importlib.util.spec_from_file_location("jira", SCRIPT)
jira = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jira)

text = "需求描述：健康檢查端點 ✓\n- 第二行\n"


class FakeStdin:
    def __init__(self, data):
        self.buffer = io.BytesIO(data)

    def read(self):                                   # what the buggy path used: decodes with the locale
        return self.buffer.getvalue().decode("cp950", errors="replace")


class A:
    file = None
    text = "-"


sys.stdin = FakeStdin(text.encode("utf-8"))
got = jira.body_text(A())
assert got == text, repr(got)
sys.stdin = FakeStdin(b"\xef\xbb\xbf" + text.encode("utf-8"))     # BOM tolerated
assert jira.body_text(A()) == text
print("PASS stdin utf-8 (and BOM)")

# end to end in a child process with a legacy code page forced
env = dict(os.environ, PYTHONIOENCODING="cp950", PYTHONUTF8="0")
r = subprocess.run([sys.executable, SCRIPT, "md2adf", "-"], input=text.encode("utf-8"), capture_output=True, env=env)
out = r.stdout.decode("utf-8", errors="replace")
assert "健康檢查端點" in out, out[:200]
print("PASS child process with cp950 environment")
