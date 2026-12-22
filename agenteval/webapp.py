"""Local web UI for the evaluation pipeline (standard library only).

    python3 -m agenteval serve            # then open http://127.0.0.1:8000

Paste a bug report, the buggy code and your test cases, pick a model, press Run.
The agent loop, guardrail and sandbox are exactly the ones the CLI uses.
The API key is read from the server's environment, never from the browser.
Binds to 127.0.0.1 only. Submitted code is executed (in the sandbox you choose),
so only run code you trust.
"""
import hmac
import json
import os
import re
import shutil
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .agent import AgentConfig, run_task
from .providers import make_provider
from .sandbox import make_sandbox, DockerSandbox
from urllib.parse import urlparse, parse_qs

from .gate import decide
from .metrics import summarize
from .store import Store
from .tasks import load_tasks
from .agent import _write_tree

RUN_LOCK = threading.Lock()          # one run at a time: free API tiers are rate limited
MAX_BODY = 200_000
SAFE_PATH = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*\.py$")
SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
GROQ = "https://api.groq.com/openai/v1"


def _clean_files(d, what):
    if not isinstance(d, dict) or not d:
        raise ValueError(f"{what}: add at least one file")
    out = {}
    for path, src in d.items():
        path = str(path).strip()
        if not SAFE_PATH.match(path) or ".." in path.split("/"):
            raise ValueError(f"{what}: bad file name '{path}' (use a relative .py name like calc.py)")
        if not str(src).strip():
            raise ValueError(f"{what}: '{path}' is empty")
        out[path] = str(src).replace("\r\n", "\n")
    return out


def _tests_on(files, tests, sandbox):
    wd = tempfile.mkdtemp(prefix="web_check_")
    try:
        _write_tree(wd, files)
        _write_tree(wd, tests)
        open(os.path.join(wd, "tests", "__init__.py"), "a").close()
        return sandbox.run(wd)
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def auth_decision(token, path, cookie_header):
    """Decide how to treat a request when an access token is configured.

    Returns ("ok", path), ("set_cookie", clean_path) or ("deny", path).
    The token may arrive as ?token=... (once, then it becomes a cookie) or in the cookie.
    """
    if not token:
        return "ok", path
    u = urlparse(path)
    given = parse_qs(u.query).get("token", [""])[0]
    if given and hmac.compare_digest(given, token):
        return "set_cookie", u.path or "/"
    for part in (cookie_header or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == "agenteval_token" and v and hmac.compare_digest(v, token):
            return "ok", path
    return "deny", path


class App:
    def __init__(self, db, tasks_dir, read_only=False, token=None):
        self.read_only = read_only
        self.token = token
        self.results = Store(db)                       # experiments made with the CLI
        base = db[:-3] if db.endswith(".db") else db
        self.store = Store(base + ".web.db")           # runs made in the workbench
        self.tasks_dir = tasks_dir
        self.exp = "web"
        if self.exp not in [e["name"] for e in self.store.experiments()]:
            self.store.start_experiment(self.exp, {"source": "web ui"}, "web", "mixed")

    def status(self):
        return {"key_set": bool(os.environ.get("GROQ_API_KEY")),
                "docker": DockerSandbox.available(), "read_only": self.read_only}

    def overview(self):
        out = []
        for e in self.results.experiments():
            sm = summarize(self.results.runs(e["name"]))
            if not sm["n"]:
                continue
            sm.pop("task_status", None)
            out.append(dict(sm, name=e["name"], model=e["model"], sandbox=e["sandbox"],
                            created=e["created"]))
        return out

    def experiment(self, name):
        runs = self.results.runs(name)
        if not runs:
            raise ValueError(f"no experiment named '{name}'")
        return [{"task": r["task"], "status": r["status"], "steps": r["steps"],
                 "tokens": r["tokens_in"] + r["tokens_out"], "latency": round(r["latency"], 1)}
                for r in runs]

    def compare(self, a, b, max_drop=0.0):
        ra, rb = self.results.runs(a), self.results.runs(b)
        if not ra or not rb:
            raise ValueError("pick two experiments that both have runs")
        sa, sb = summarize(ra), summarize(rb)
        d = decide(a, sa, b, sb, max_drop=max_drop)
        changed = [{"task": t, "a": sa["task_status"].get(t), "b": sb["task_status"].get(t)}
                   for t in sorted(set(sa["task_status"]) | set(sb["task_status"]))
                   if sa["task_status"].get(t) != sb["task_status"].get(t)]
        for x in (sa, sb):
            x.pop("task_status", None)
        return {"ok": d.ok, "lines": d.lines, "regressions": d.regressions,
                "improvements": d.improvements, "changed": changed, "a": sa, "b": sb}

    def task_library(self):
        ts = load_tasks(self.tasks_dir if self.tasks_dir and os.path.isdir(self.tasks_dir) else None)
        status = {}
        for e in self.results.experiments():
            for r in self.results.runs(e["name"]):
                status.setdefault(r["task"], []).append(r["status"] == "PASS")
        return [{"id": t["id"], "category": t.get("category", "core"),
                 "difficulty": t.get("difficulty", "unknown"), "issue": t["issue"],
                 "files": t["files"], "tests": t["tests"],
                 "passed": sum(status.get(t["id"], [])), "attempted": len(status.get(t["id"], []))}
                for t in ts]

    def history(self, limit=30):
        rows = sorted(self.store.runs(self.exp), key=lambda r: r["id"], reverse=True)[:limit]
        return [{"task": r["task"], "status": r["status"], "steps": r["steps"],
                 "tokens": r["tokens_in"] + r["tokens_out"], "latency": round(r["latency"], 1)}
                for r in rows]

    def examples(self):
        ts = load_tasks(self.tasks_dir if self.tasks_dir and os.path.isdir(self.tasks_dir) else None)
        return [{"id": t["id"], "issue": t["issue"], "files": t["files"], "tests": t["tests"]}
                for t in ts]

    def run(self, body):
        if self.read_only:
            raise PermissionError("This server is read-only: running the agent is disabled here.")
        issue = str(body.get("issue", "")).strip()
        if len(issue) < 10:
            raise ValueError("bug report is too short")
        files = _clean_files(body.get("files"), "buggy code")
        tests = _clean_files(body.get("tests"), "test cases")
        if not all(p.startswith("tests/") for p in tests):
            raise ValueError("test file names must start with tests/ (for example tests/test_calc.py)")
        model_id = str(body.get("model_id", "")).strip()
        kind = body.get("model", "groq")
        max_steps = max(1, min(int(body.get("max_steps", 3)), 6))
        use_docker = body.get("sandbox") == "docker"
        if kind == "groq":
            if not os.environ.get("GROQ_API_KEY"):
                raise ValueError("GROQ_API_KEY is not set on the server. Stop the server, run "
                                 "export GROQ_API_KEY=..., and start it again.")
            if not model_id:
                raise ValueError("enter a model id")
            provider = make_provider("openai-compat", 0, model_id, base_url=GROQ,
                                     api_key_env="GROQ_API_KEY", rpm=20)
            model_label = "openai-compat:" + model_id
        else:
            raise ValueError("unknown model option")
        if use_docker and not DockerSandbox.available():
            raise ValueError("Docker is not available on this machine; choose the subprocess sandbox")
        sandbox = make_sandbox("docker" if use_docker else "subprocess", 10.0 if use_docker else 5.0)

        # the buggy code must fail the tests, otherwise there is nothing to fix
        base = _tests_on(files, tests, sandbox)
        if base.outcome == "PASS":
            raise ValueError("your test cases already PASS on the buggy code, so there is no bug "
                             "to fix. Make a test that fails first.")
        task = {"id": "web-" + time.strftime("%H%M%S"), "issue": issue, "files": files,
                "tests": tests, "candidates": [], "expect_unsolvable": False, "difficulty": "custom"}
        cfg = AgentConfig(name="web", use_feedback=True, max_steps=max_steps)
        with RUN_LOCK:
            res = run_task(cfg, provider, task, sandbox)
        self.store.add_run(self.exp, res)
        return {"status": res.status, "steps": res.steps, "tokens_in": res.tokens_in,
                "tokens_out": res.tokens_out, "latency": round(res.latency, 1),
                "injection_flagged": res.injection_flagged, "events": res.events,
                "model": model_label, "baseline_output": base.tail,
                "final_files": res.final_files}

    def save_task(self, body):
        if self.read_only:
            raise PermissionError("This server is read-only: saving tasks is disabled here.")
        tid = str(body.get("id", "")).strip().lower()
        if not SAFE_ID.match(tid):
            raise ValueError("task id: 2-41 chars, lowercase letters, digits and dashes")
        files = _clean_files(body.get("files"), "buggy code")
        tests = _clean_files(body.get("tests"), "test cases")
        issue = str(body.get("issue", "")).strip()
        if len(issue) < 10:
            raise ValueError("bug report is too short")
        d = self.tasks_dir or "extra_tasks"
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, tid + ".json")
        if os.path.exists(path):
            raise ValueError(f"{path} already exists; pick another id")
        with open(path, "w") as f:
            json.dump({"id": tid, "issue": issue, "files": files, "tests": tests,
                       "candidates": [], "category": "custom", "difficulty": "custom",
                       "expect_unsolvable": False}, f, indent=2, sort_keys=True)
            f.write("\n")
        return {"saved": path}


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *a):
            pass

        def _send(self, code, obj, ctype="application/json"):
            data = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _gate(self):
            """Return True if the request may proceed; otherwise a response was already sent."""
            if self.path == "/healthz":
                self._send(200, {"ok": True})
                return False
            what, clean = auth_decision(app.token, self.path, self.headers.get("Cookie"))
            if what == "ok":
                return True
            if what == "set_cookie":
                self.send_response(302)
                self.send_header("Set-Cookie", f"agenteval_token={app.token}; HttpOnly; "
                                               "SameSite=Strict; Path=/; Max-Age=2592000")
                self.send_header("Location", clean)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return False
            self._send(401, b"Unauthorized. Open this server with ?token=YOUR_TOKEN once.",
                       "text/plain; charset=utf-8")
            return False

        def do_GET(self):
            if not self._gate():
                return
            built = static_file(self.path) if not self.path.startswith("/api/") else None
            if built and self.path not in ("/manifest.webmanifest", "/icon.svg", "/sw.js"):
                self._send(200, built[0], built[1])
            elif self.path in ("/", "/index.html"):
                self._send(200, load_page().encode(), "text/html; charset=utf-8")
            elif self.path == "/api/status":
                self._send(200, app.status())
            elif self.path.startswith("/api/") and self.path not in (
                    "/api/status", "/api/examples"):
                self._get_api()
            elif self.path == "/manifest.webmanifest":
                self._send(200, MANIFEST.encode(), "application/manifest+json")
            elif self.path == "/icon.svg":
                self._send(200, ICON.encode(), "image/svg+xml")
            elif self.path == "/sw.js":
                self._send(200, SW.encode(), "text/javascript")
            elif self.path == "/api/examples":
                self._send(200, app.examples())
            else:
                self._send(404, {"error": "not found"})

        def _get_api(self):
            try:
                u = urlparse(self.path)
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                if u.path == "/api/history":
                    out = app.history()
                elif u.path == "/api/overview":
                    out = app.overview()
                elif u.path == "/api/experiment":
                    out = app.experiment(q.get("name", ""))
                elif u.path == "/api/compare":
                    out = app.compare(q.get("a", ""), q.get("b", ""),
                                      float(q.get("max_drop", 0) or 0))
                elif u.path == "/api/tasks":
                    out = app.task_library()
                else:
                    return self._send(404, {"error": "not found"})
                self._send(200, out)
            except (ValueError, KeyError) as e:
                self._send(400, {"error": str(e)})
            except Exception as e:
                self._send(500, {"error": f"{type(e).__name__}: {e}"})

        def do_POST(self):
            if not self._gate():
                return
            try:
                n = int(self.headers.get("Content-Length", 0))
                if n > MAX_BODY:
                    raise ValueError("request too large")
                body = json.loads(self.rfile.read(n) or b"{}")
                if self.path == "/api/run":
                    self._send(200, app.run(body))
                elif self.path == "/api/save":
                    self._send(200, app.save_task(body))
                else:
                    self._send(404, {"error": "not found"})
            except PermissionError as e:
                self._send(403, {"error": str(e)})
            except (ValueError, KeyError, TypeError, RuntimeError) as e:
                self._send(400, {"error": str(e)})
            except Exception as e:                      # keep the server alive
                self._send(500, {"error": f"{type(e).__name__}: {e}"})
    return H


def serve(db, tasks_dir, port=8000, host="127.0.0.1", read_only=False, token=None):
    public = host not in ("127.0.0.1", "localhost", "::1")
    if public and not read_only and not token:
        raise SystemExit("error: refusing to listen on a public address while running the agent is "
                         "enabled and no access token is set. The Run screen executes submitted "
                         "code. Add --read-only, or set --token / AGENTEVAL_TOKEN.")
    app = App(db, tasks_dir, read_only=read_only, token=token)
    srv = ThreadingHTTPServer((host, port), make_handler(app))
    print(f"agenteval web UI on http://{host}:{port}  (Ctrl+C to stop)")
    print("key set:", app.status()["key_set"], "| docker:", app.status()["docker"],
          "| read-only:", read_only, "| token required:", bool(token))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


MANIFEST = json.dumps({
    "name": "agenteval workbench", "short_name": "agenteval", "start_url": "/",
    "display": "standalone", "background_color": "#16202c", "theme_color": "#16202c",
    "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"}]})
ICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" '
        'rx="14" fill="#16202c"/><path d="M16 34l10 10 22-24" fill="none" stroke="#7f8dff" '
        'stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/></svg>')
SW = "self.addEventListener('fetch', function(e) {});"
UI_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui.html")


STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css",
        ".svg": "image/svg+xml", ".json": "application/json", ".png": "image/png",
        ".ico": "image/x-icon", ".map": "application/json"}


def static_file(url_path):
    """Return (bytes, mime) for a file in the built frontend, or None. Blocks path escapes."""
    rel = url_path.split("?", 1)[0].lstrip("/") or "index.html"
    full = os.path.realpath(os.path.join(STATIC_DIR, rel))
    if not full.startswith(os.path.realpath(STATIC_DIR) + os.sep) or not os.path.isfile(full):
        return None
    with open(full, "rb") as f:
        return f.read(), MIME.get(os.path.splitext(full)[1], "application/octet-stream")


def load_page():
    with open(UI_PATH, encoding="utf-8") as f:
        return f.read()
