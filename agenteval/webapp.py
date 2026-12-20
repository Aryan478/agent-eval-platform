"""Local web UI for the evaluation pipeline (standard library only).

    python3 -m agenteval serve            # then open http://127.0.0.1:8000

Paste a bug report, the buggy code and your test cases, pick a model, press Run.
The agent loop, guardrail and sandbox are exactly the ones the CLI uses.
The API key is read from the server's environment, never from the browser.
Binds to 127.0.0.1 only. Submitted code is executed (in the sandbox you choose),
so only run code you trust.
"""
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


class App:
    def __init__(self, db, tasks_dir):
        self.store = Store(db)
        self.tasks_dir = tasks_dir
        self.exp = "web"
        if self.exp not in [e["name"] for e in self.store.experiments()]:
            self.store.start_experiment(self.exp, {"source": "web ui"}, "web", "mixed")

    def status(self):
        return {"key_set": bool(os.environ.get("GROQ_API_KEY")),
                "docker": DockerSandbox.available()}

    def examples(self):
        ts = load_tasks(self.tasks_dir if self.tasks_dir and os.path.isdir(self.tasks_dir) else None)
        return [{"id": t["id"], "issue": t["issue"], "files": t["files"], "tests": t["tests"]}
                for t in ts]

    def run(self, body):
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

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self._send(200, PAGE.encode(), "text/html; charset=utf-8")
            elif self.path == "/api/status":
                self._send(200, app.status())
            elif self.path == "/api/examples":
                self._send(200, app.examples())
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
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
            except (ValueError, KeyError, TypeError, RuntimeError) as e:
                self._send(400, {"error": str(e)})
            except Exception as e:                      # keep the server alive
                self._send(500, {"error": f"{type(e).__name__}: {e}"})
    return H


def serve(db, tasks_dir, port=8000, host="127.0.0.1"):
    app = App(db, tasks_dir)
    srv = ThreadingHTTPServer((host, port), make_handler(app))
    print(f"agenteval web UI on http://{host}:{port}  (Ctrl+C to stop)")
    print("key set:", app.status()["key_set"], "| docker:", app.status()["docker"])
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>agenteval: run the bug-fix agent</title>
<style>
*{box-sizing:border-box}body{font:15px/1.5 system-ui,Segoe UI,Arial,sans-serif;margin:0;background:#f6f7f9;color:#1c2330}
header{background:#1c2330;color:#fff;padding:14px 24px}header h1{margin:0;font-size:18px}header p{margin:2px 0 0;color:#aab4c5;font-size:13px}
main{max-width:1100px;margin:0 auto;padding:20px;display:grid;gap:16px}
.card{background:#fff;border:1px solid #dde2ea;border-radius:10px;padding:16px}
.card h2{margin:0 0 4px;font-size:15px}.hint{color:#5d6b82;font-size:13px;margin:0 0 8px}
textarea,input,select{width:100%;font:13px/1.45 ui-monospace,Consolas,monospace;padding:8px;border:1px solid #c6cedb;border-radius:6px;background:#fbfcfd}
textarea{min-height:150px;resize:vertical}.row{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.row3{display:grid;grid-template-columns:2fr 2fr 1fr 1fr;gap:12px}label{font-size:12px;color:#5d6b82;display:block;margin-bottom:3px}
button{font:600 14px system-ui;padding:9px 16px;border:0;border-radius:7px;cursor:pointer;background:#2457d6;color:#fff}
button.sec{background:#e8ecf3;color:#1c2330}button:disabled{opacity:.5;cursor:wait}
.badge{display:inline-block;padding:3px 10px;border-radius:99px;font-weight:700;font-size:13px}
.PASS{background:#d7f3df;color:#14602b}.bad{background:#fde0df;color:#8e1b17}.warn{background:#fff1cc;color:#7a5200}
.ev{border-left:3px solid #c6cedb;padding:4px 10px;margin:4px 0;font:12.5px ui-monospace,Consolas,monospace;white-space:pre-wrap;word-break:break-word}
.ev.guardrail{border-color:#e08a00}.ev.test{border-color:#2457d6}.ev.pass{border-color:#1f9d4a}
#msg{padding:10px 12px;border-radius:8px;display:none}pre{white-space:pre-wrap;background:#f1f3f7;padding:8px;border-radius:6px;font-size:12px}
@media(max-width:800px){.row,.row3{grid-template-columns:1fr}}
</style></head><body>
<header><h1>agenteval: bug-fix agent</h1><p>Paste a bug and your test cases. The agent tries to fix the code; your tests decide pass or fail.</p></header>
<main>
<div class="card"><h2>0. Start from an example (optional)</h2>
<p class="hint">Loads one of the 30 benchmark tasks into the boxes below.</p>
<select id="ex"><option value="">choose an example task...</option></select></div>

<div class="card"><h2>1. Bug report (the prompt the agent reads)</h2>
<p class="hint">Plain English: what is wrong, with an example input and the output you expect.</p>
<textarea id="issue" placeholder="add(2, 3) returns 6 but should return 5."></textarea></div>

<div class="row">
<div class="card"><h2>2. Buggy code</h2><p class="hint">File name, then the code.</p>
<input id="fname" value="calc.py"><br><br>
<textarea id="code" placeholder="def add(a, b):&#10;    return a * b"></textarea></div>
<div class="card"><h2>3. Your test cases (hidden from the agent)</h2><p class="hint">File name must start with tests/. They must FAIL on the buggy code.</p>
<input id="tname" value="tests/test_calc.py"><br><br>
<textarea id="tests" placeholder="import unittest&#10;from calc import add&#10;&#10;class T(unittest.TestCase):&#10;    def test_add(self):&#10;        self.assertEqual(add(2, 3), 5)"></textarea></div>
</div>

<div class="card"><h2>4. Model and run</h2>
<div class="row3">
<div><label>Provider</label><select id="model"><option value="groq">Groq (free tier)</option></select></div>
<div><label>Groq model id</label><input id="mid" value="openai/gpt-oss-120b"></div>
<div><label>Max attempts</label><input id="steps" type="number" min="1" max="6" value="3"></div>
<div><label>Sandbox</label><select id="sb"><option value="subprocess">subprocess</option><option value="docker">docker (safer)</option></select></div>
</div><p class="hint" id="st"></p>
<button id="run">Run the agent</button> <button class="sec" id="save">Save as benchmark task</button>
<input id="tid" placeholder="task id for saving, e.g. my-add-bug" style="width:260px;margin-left:8px">
<div id="msg"></div></div>

<div class="card" id="out" style="display:none"><h2>Result</h2><div id="res"></div></div>
</main>
<script>
const $=id=>document.getElementById(id);
function msg(t,cls){const m=$('msg');m.style.display=t?'block':'none';m.className=cls||'';m.textContent=t||''}
function body(){return{issue:$('issue').value,files:{[$('fname').value]:$('code').value},
 tests:{[$('tname').value]:$('tests').value},model:$('model').value,model_id:$('mid').value,
 max_steps:+$('steps').value,sandbox:$('sb').value,id:$('tid').value}}
async function post(u,b){const r=await fetch(u,{method:'POST',body:JSON.stringify(b)});const j=await r.json();
 if(!r.ok)throw new Error(j.error||'error');return j}
fetch('/api/status').then(r=>r.json()).then(s=>{
 $('st').textContent=(s.key_set?'Groq key found on the server. ':'No GROQ_API_KEY on the server: set it and restart before running. ')+(s.docker?'Docker available.':'Docker not available (use subprocess).')});
let EX=[];fetch('/api/examples').then(r=>r.json()).then(a=>{EX=a;a.forEach((t,i)=>{const o=document.createElement('option');o.value=i;o.textContent=t.id;$('ex').appendChild(o)})});
$('ex').onchange=()=>{const t=EX[$('ex').value];if(!t)return;
 const f=Object.keys(t.files)[0],g=Object.keys(t.tests)[0];
 $('issue').value=t.issue;$('fname').value=f;$('code').value=t.files[f];$('tname').value=g;$('tests').value=t.tests[g]};
$('run').onclick=async()=>{$('run').disabled=true;msg('Running. This can take up to a minute...','warn');$('out').style.display='none';
 try{const r=await post('/api/run',body());msg('');show(r)}catch(e){msg(e.message,'bad')}$('run').disabled=false};
$('save').onclick=async()=>{try{const r=await post('/api/save',body());msg('Saved to '+r.saved,'PASS')}catch(e){msg(e.message,'bad')}};
function show(r){const o=$('res');o.textContent='';const b=document.createElement('span');
 b.className='badge '+(r.status==='PASS'?'PASS':'bad');b.textContent=r.status;o.appendChild(b);
 const s=document.createElement('span');s.textContent='  '+r.steps+' step(s), '+(r.tokens_in+r.tokens_out)+' tokens, '+r.latency+'s, '+r.model+(r.injection_flagged?'  (injection pattern flagged)':'');o.appendChild(s);
 const h=document.createElement('h2');h.textContent='Trace';h.style.marginTop='14px';o.appendChild(h);
 r.events.forEach(e=>{const d=document.createElement('div');let c='ev';
  if(e.kind==='guardrail')c+=' guardrail';else if(/test|sandbox/.test(e.kind))c+=' test';else if(/pass/.test(e.kind))c+=' pass';
  d.className=c;d.textContent='step '+e.step+'  '+e.kind+': '+e.detail;o.appendChild(d)});
 const ff=r.final_files||{};Object.keys(ff).forEach(k=>{const hh=document.createElement('h2');hh.textContent='Agent code: '+k+(r.status==='PASS'?' (passes your tests)':' (last attempt)');hh.style.marginTop='14px';o.appendChild(hh);const pp=document.createElement('pre');pp.textContent=ff[k];o.appendChild(pp)});
 const h2=document.createElement('h2');h2.textContent='Your tests on the original buggy code';h2.style.marginTop='14px';o.appendChild(h2);
 const p=document.createElement('pre');p.textContent=r.baseline_output;o.appendChild(p);$('out').style.display='block'}
</script></body></html>
"""
