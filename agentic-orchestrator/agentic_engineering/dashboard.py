"""Loopback-only dashboard for the existing gated workflow CLI (standard library)."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .features import (GREENFIELD_REQUIREMENT, EXPIRY_REQUIREMENT, AMBIGUOUS_REQUIREMENT,
                       GREENFIELD_CLARIFICATION)
from .operations import MIGRATION_REQUIREMENT
from .reporting import portfolio, run_evidence
from .workflow import Store, TERMINAL, APPROVALS, WorkflowError
from .scenarios import SCENARIOS

ASSETS = Path(__file__).resolve().parent / "dashboard_assets"
PRESETS = {
    "analysis": {"label":"Custom requirement (analysis only)", "mode":"analysis",
                 "description":"Analyze your own requirement. Produces design and plan, never applies code."},
    "greenfield": {"label":"Greenfield · URL validation", "mode":"greenfield_feature","scenario":"greenfield",
                   "requirement":GREENFIELD_REQUIREMENT,"description":"Create an authenticated validation API and regression tests."},
    "expiry": {"label":"Brownfield · URL expiration", "mode":"expiry","scenario":"brownfield",
               "requirement":EXPIRY_REQUIREMENT,"description":"Add optional expiry, schema migration and regression tests."},
    "ambiguous": {"label":"Ambiguous · clarify and replan","mode":"greenfield_feature","scenario":"ambiguous",
                   "requirement":AMBIGUOUS_REQUIREMENT,"description":"Pause for human clarification before the scoped feature."},
    "migration": {"label":"Migration · database only","mode":"migration","scenario":"brownfield",
                  "requirement":MIGRATION_REQUIREMENT,"description":"Add the nullable expiry column only."},
}
WEB_FILES = {"/":("index.html","text/html; charset=utf-8"),
             "/dashboard.css":("dashboard.css","text/css; charset=utf-8"),
             "/dashboard.js":("dashboard.js","application/javascript; charset=utf-8")}
RUN_ID = re.compile(r"^[0-9a-f]{16}$")
MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,119}$")

class DashboardError(ValueError):
    pass

def required_text(value, label, maximum):
    if not isinstance(value,str) or not value.strip() or len(value)>maximum or "\x00" in value:
        raise DashboardError(f"{label} is required (max {maximum} characters)")
    return value.strip()

def valid_run(value):
    if not isinstance(value,str) or not RUN_ID.fullmatch(value):
        raise DashboardError("Invalid run ID")
    return value

def create_args(body, repo):
    """Map form choices onto fixed CLI arguments. Custom execution is forbidden."""
    key=body.get("preset")
    if not isinstance(key,str) or key not in PRESETS:
        raise DashboardError("Select a supported workflow")
    spec=PRESETS[key]
    provider=body.get("provider")
    if not isinstance(provider,str) or provider not in {"fixture","ollama"}:
        raise DashboardError("Select Ollama or fixture")
    model=required_text(body.get("model","qwen2.5-coder:3b"),"Model",120)
    if not MODEL_ID.fullmatch(model):
        raise DashboardError("Invalid local model name")
    scenario=body.get("scenario","greenfield") if key=="analysis" else spec["scenario"]
    if not isinstance(scenario,str) or scenario not in SCENARIOS:
        raise DashboardError("Invalid scenario")
    args=["new","--mode",spec["mode"],"--scenario",scenario,"--provider",provider,
          "--model",model,"--repo",str(repo)]
    custom=body.get("requirement","")
    if not isinstance(custom,str):
        raise DashboardError("Requirement must be text")
    if custom.strip():
        if key!="analysis" or provider!="ollama":
            raise DashboardError("Free-text requirements require Ollama analysis-only mode")
        args.append("--requirement="+required_text(custom,"Requirement",8000))
    return args

class JobManager:
    """One background CLI command; global CLI file lock remains authoritative."""
    def __init__(self, cwd, state, runner=None):
        self.cwd=Path(cwd)
        self.state=Path(state)
        self.runner=runner or self._execute
        self.lock=threading.Lock()
        self.job=None

    def snapshot(self):
        with self.lock:
            return json.loads(json.dumps(self.job)) if self.job else None

    def start(self,args,action,run_id=None):
        with self.lock:
            if self.job and self.job["status"]=="RUNNING":
                raise DashboardError("Another workflow command is running. Wait for it to finish.")
            ident=uuid.uuid4().hex[:16]
            self.job={"id":ident,"action":action,"run_id":run_id,"status":"RUNNING",
                      "result":None,"error":None,"progress":[]}
        threading.Thread(target=self._run,args=(ident,list(args)),daemon=True).start()
        return self.snapshot()

    def _execute(self,args,progress):
        cmd=[sys.executable,"-m","agentic_engineering.workflow_cli",
             "--state-dir",str(self.state),*args]
        # No shell, no client-controlled executable, and fixed working directory.
        process=subprocess.Popen(cmd,cwd=self.cwd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                 text=True,encoding="utf-8",errors="replace",stdin=subprocess.DEVNULL)
        errors=[]
        def read_errors():
            for line in process.stderr:
                line=line.rstrip()
                if line:
                    errors.append(line[:1000])
                    del errors[:-50]
                    progress(line[:1000])
        thread=threading.Thread(target=read_errors,daemon=True)
        thread.start()
        stdout=process.stdout.read()
        code=process.wait()
        thread.join()
        process.stdout.close()
        process.stderr.close()
        try:
            result=json.loads(stdout)
        except (ValueError,TypeError):
            result=None
        if not isinstance(result,dict):
            raise DashboardError(("\n".join(errors[-8:]) or "Workflow command returned no valid result")[:4000])
        if code not in (0,1) or (code==1 and result.get("status")!="FAILED"):
            raise DashboardError(("\n".join(errors[-8:]) or "Workflow command failed")[:4000])
        return result

    def _run(self,ident,args):
        def progress(line):
            with self.lock:
                if self.job and self.job["id"]==ident:
                    self.job["progress"]=(self.job["progress"]+[line])[-40:]
        try:
            result=self.runner(args,progress)
            with self.lock:
                if self.job["id"]==ident:
                    self.job.update(result=result,status="DONE",run_id=result.get("id",self.job["run_id"]))
        except Exception as exc:
            with self.lock:
                if self.job["id"]==ident:
                    self.job.update(status="ERROR",error=str(exc)[:4000])

class Dashboard:
    def __init__(self,project,state,runner=None):
        self.project=Path(project).resolve()
        self.repo=self.project.parent
        self.state=Path(state).resolve()
        self.token=secrets.token_urlsafe(32)
        self.jobs=JobManager(self.project,self.state,runner)

    @contextmanager
    def reader(self):
        # Never gain the write lock just to display a live run.
        path=self.state/"workflows.sqlite3"
        if not path.is_file():
            yield None
            return
        db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=3)
        db.row_factory=sqlite3.Row
        store=Store.__new__(Store)
        store.path=path
        store.db=db
        try:
            yield store
        finally:
            db.close()

    def runs(self):
        with self.reader() as store:
            if store is None:
                return []
            rows=store.db.execute("SELECT id,revision,status,created,updated FROM runs ORDER BY created DESC").fetchall()
            result=[]
            for row in rows:
                run=store.get(row["id"])
                ctx=run["context"]
                result.append({**dict(row),"mode":ctx["mode"],"scenario":ctx.get("scenario",""),
                               "provider":ctx["provider"],"model":ctx.get("model")})
            return result

    def detail(self,run_id):
        valid_run(run_id)
        with self.reader() as store:
            if store is None:
                raise DashboardError("No local workflow state yet")
            run=store.get(run_id)
            ctx=run["context"]
            overview=store.overview(run_id)
            tasks=store.tasks(run_id,run["revision"])
            requirement=tasks.get("requirements",{}).get("output")
            revisions=[r["revision"] for r in store.db.execute(
                "SELECT revision FROM revisions WHERE run_id=? ORDER BY revision",(run_id,))]
            history=store.history(run_id)
            eligible=(run["status"]=="FAILED" and ctx["provider"]=="ollama"
                      and ctx["mode"]!="analysis" and not tasks.get("apply",{}).get("attempts")
                      and any(e["event"]=="FALLBACK_REQUIRED" and e["revision"]==run["revision"] for e in history))
            return {**overview,"scenario":ctx.get("scenario"),"model":ctx.get("model"),
                    "requirement_text":ctx.get("requirement",""),"requirements":requirement,
                    "metrics":store.metrics(run_id),"evidence":run_evidence(store,run_id),
                    "revisions":revisions,"events":history[-100:],"fallback_eligible":eligible,
                    "clarification_fixed":ctx["mode"]=="greenfield_feature" and ctx.get("scenario")=="ambiguous",
                    "base_commit":ctx.get("base_commit")}

    def artifact(self,run_id,node,revision):
        valid_run(run_id)
        with self.reader() as store:
            if store is None: raise DashboardError("No local workflow state yet")
            run=store.get(run_id)
            rev=revision or run["revision"]
            if not isinstance(rev,int) or rev<1 or rev>run["revision"]:
                raise DashboardError("Unknown revision")
            tasks=store.tasks(run_id,rev)
            if node not in tasks:
                raise DashboardError("Unknown task")
            return tasks[node]

    def evidence(self,run_id):
        with self.reader() as store:
            if store is None: raise DashboardError("No local workflow state yet")
            return run_evidence(store,valid_run(run_id))

    def portfolio(self):
        with self.reader() as store:
            return portfolio(store) if store else {"groups":[],"definitions":{}}

    def action(self,body):
        if not isinstance(body,dict):
            raise DashboardError("Expected JSON object")
        action=body.get("action")
        if not isinstance(action,str):
            raise DashboardError("Invalid action")
        if action=="create":
            return self.jobs.start(create_args(body,self.repo),action)
        run_id=valid_run(body.get("run_id"))
        detail=self.detail(run_id)
        if body.get("revision")!=detail["revision"]:
            raise DashboardError("Workflow revision changed. Review the latest state.")
        status=detail["status"]
        if action=="advance":
            if status not in {"CREATED","READY","RUNNING"}:
                raise DashboardError("Resolve the current gate before advancing")
            args=["advance",run_id]
        elif action=="decision":
            gate=body.get("gate")
            if not isinstance(gate,str) or gate not in APPROVALS or status!="WAITING_APPROVAL":
                raise DashboardError("No pending approval at this gate")
            task=next((t for t in detail["tasks"] if t["node"]==gate),{})
            if task.get("status")!="WAITING_APPROVAL" or task.get("approval_digest")!=body.get("digest"):
                raise DashboardError("Approval artifact changed. Review the current gate.")
            if body.get("reviewed") is not True:
                raise DashboardError("Confirm that you reviewed the current artifact")
            actor=required_text(body.get("actor"),"Reviewer",100)
            choice=body.get("decision")
            if not isinstance(choice,str) or choice not in {"approve","reject"}:
                raise DashboardError("Select an explicit approval or rejection")
            args=["approve",run_id,gate,"--digest",task["approval_digest"],"--actor="+actor]
            if choice=="reject": args.append("--reject")
        elif action=="revise":
            if status not in {"WAITING_CLARIFICATION","WAITING_APPROVAL","FAILED","REJECTED","ANALYSIS_COMPLETE"}:
                raise DashboardError("Workflow is not eligible for clarification")
            actor=required_text(body.get("actor"),"Reviewer",100)
            clarification=required_text(body.get("clarification"),"Clarification",8000)
            args=["revise",run_id,"--actor="+actor,"--clarification="+clarification]
        elif action=="fallback":
            if not detail["fallback_eligible"]:
                raise DashboardError("Fallback is not available for this run")
            args=["fallback",run_id,"--actor="+required_text(body.get("actor"),"Reviewer",100)]
        else:
            raise DashboardError("Unsupported action")
        return self.jobs.start(args,action,run_id)

def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        server_version="AgenticDashboard/1.0"
        def _valid_host(self):
            port=self.server.server_address[1]
            return self.headers.get("Host") in {f"127.0.0.1:{port}",f"localhost:{port}"}

        def _send(self,code,body,content_type="application/json; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; font-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self,value,code=200):
            self._send(code,json.dumps(value,ensure_ascii=False).encode())

        def do_GET(self):
            if not self._valid_host():
                self._json({"error":"Invalid local host"},403)
                return
            url=urlsplit(self.path)
            params=parse_qs(url.query)
            def q(name,default=None): return params.get(name,[default])[0]
            try:
                if url.path in WEB_FILES:
                    filename,kind=WEB_FILES[url.path]
                    self._send(200,(ASSETS/filename).read_bytes(),kind)
                elif url.path=="/api/bootstrap":
                    self._json({"csrf":app.token,"presets":PRESETS,"scenarios":SCENARIOS,
                                "fixed_clarification":GREENFIELD_CLARIFICATION})
                elif url.path=="/api/runs":
                    self._json(app.runs())
                elif url.path=="/api/run":
                    self._json(app.detail(q("id")))
                elif url.path=="/api/artifact":
                    self._json(app.artifact(q("id"),q("node"),int(q("revision","0"))))
                elif url.path=="/api/portfolio":
                    self._json(app.portfolio())
                elif url.path=="/api/evidence":
                    self._json(app.evidence(q("id")))
                elif url.path=="/api/job":
                    self._json(app.jobs.snapshot())
                else:
                    self._json({"error":"Not found"},404)
            except (DashboardError,WorkflowError,ValueError,sqlite3.Error) as exc:
                self._json({"error":str(exc)[:1000]},400)
            except (BrokenPipeError,ConnectionResetError):
                pass

        def do_POST(self):
            port=self.server.server_address[1]
            if (not self._valid_host() or self.headers.get("Origin") not in
                    {f"http://localhost:{port}",f"http://127.0.0.1:{port}"} or
                    not secrets.compare_digest(self.headers.get("X-Dashboard-Token",""),app.token)):
                self._json({"error":"Local origin or session check failed"},403)
                return
            if self.path!="/api/action":
                self._json({"error":"Not found"},404)
                return
            try:
                if self.headers.get_content_type()!="application/json":
                    raise DashboardError("Expected JSON")
                length=int(self.headers.get("Content-Length","0"))
                if not 0<length<=40000:
                    raise DashboardError("Invalid request length")
                body=json.loads(self.rfile.read(length))
                self._json(app.action(body),202)
            except (DashboardError,WorkflowError,ValueError,sqlite3.Error) as exc:
                self._json({"error":str(exc)[:1000]},400)

        def log_message(self,format,*args):
            # No request payload or artifacts in the server console.
            if args and len(args)>1 and str(args[1]).startswith(("4","5")):
                super().log_message(format,*args)
    return Handler

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8501)
    parser.add_argument("--state-dir",default=".agentic-state")
    args=parser.parse_args(argv)
    project=Path(__file__).resolve().parent.parent
    if not (project.parent/"url-shortener-service"/"build.gradle").is_file():
        parser.error("Dashboard must be installed in the existing agentic-orchestrator project")
    if not 1024<=args.port<=65535:
        parser.error("Port must be between 1024 and 65535")
    app=Dashboard(project,project/args.state_dir)
    server=ThreadingHTTPServer(("127.0.0.1",args.port),make_handler(app))
    print(f"Dashboard: http://127.0.0.1:{args.port}",flush=True)
    print("Local only. Keep this terminal running; do not stop it during an active workflow command.",flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        job=app.jobs.snapshot()
        if job and job["status"]=="RUNNING":
            print("A CLI job is active; allowing it to complete before exit.",flush=True)
            # The bounded CLI operations own their locks and safe-stop behavior.
            import time
            while (app.jobs.snapshot() or {}).get("status")=="RUNNING":
                time.sleep(0.5)
    finally:
        server.server_close()

if __name__=="__main__":
    main()
