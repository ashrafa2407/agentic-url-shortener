"""Phase 4 durable graph engine. No model output can grant approvals."""
from __future__ import annotations
import hashlib
import json
import sqlite3
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

def now():
    return time.time()

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()

class WorkflowError(RuntimeError):
    pass

# Control-plane dependencies are deterministic. The model's proposed plan remains
# a separately validated/reviewable artifact. Validation nodes share one candidate.
BASE_GRAPH = {
    "requirements": (),
    "impact": ("requirements",),
    "architecture": ("impact",),
    "plan": ("requirements", "impact", "architecture"),
    "approve_plan": ("plan",),
}
MIGRATION_GRAPH = {
    **BASE_GRAPH,
    "developer": ("approve_plan",),
    "approve_change": ("developer",),
    "apply": ("approve_change",),
    "build": ("apply",),
    "test": ("build",),
    "security": ("build",),
    "documentation": ("build",),
    "join": ("test", "security", "documentation"),
    "approve_release": ("join",),
    "finalize": ("approve_release",),
}
ANALYSIS_GRAPH = {**BASE_GRAPH, "report": ("approve_plan",)}
APPROVALS = {"approve_plan", "approve_change", "approve_release"}
MODEL_NODES = {"requirements", "impact", "architecture", "plan", "developer"}
TERMINAL = {"SUCCEEDED", "ANALYSIS_COMPLETE", "FAILED", "REJECTED"}

def graph_for(mode):
    if mode in {"migration","expiry","greenfield_feature"}:
        return MIGRATION_GRAPH
    if mode == "analysis":
        return ANALYSIS_GRAPH
    raise WorkflowError("Unknown workflow mode")

class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY, revision INTEGER NOT NULL,
            status TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS revisions (
            run_id TEXT NOT NULL, revision INTEGER NOT NULL,
            context TEXT NOT NULL, created REAL NOT NULL,
            PRIMARY KEY(run_id,revision), FOREIGN KEY(run_id) REFERENCES runs(id)
        );
        CREATE TABLE IF NOT EXISTS tasks (
            run_id TEXT NOT NULL, revision INTEGER NOT NULL, node TEXT NOT NULL,
            status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
            output TEXT, error TEXT, started REAL, finished REAL,
            PRIMARY KEY(run_id,revision,node),
            FOREIGN KEY(run_id,revision) REFERENCES revisions(run_id,revision)
        );
        CREATE TABLE IF NOT EXISTS events (
            seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,
            revision INTEGER NOT NULL, ts REAL NOT NULL, node TEXT,
            event TEXT NOT NULL, detail TEXT NOT NULL,
            FOREIGN KEY(run_id,revision) REFERENCES revisions(run_id,revision)
        );
        """)
        self.db.commit()

    def close(self):
        self.db.close()

    def create(self, context):
        run_id = uuid.uuid4().hex[:16]
        with self.db:
            self.db.execute("INSERT INTO runs VALUES (?,?,?,?,?)",
                            (run_id, 1, "CREATED", now(), now()))
            self._insert_revision(run_id, 1, context)
            self._event(run_id, 1, None, "RUN_CREATED", {"mode":context["mode"], "provider":context["provider"]})
        return run_id

    def _insert_revision(self, run_id, rev, context):
        self.db.execute("INSERT INTO revisions VALUES (?,?,?,?)",
                        (run_id, rev, canonical(context), now()))
        self.db.executemany("INSERT INTO tasks(run_id,revision,node,status) VALUES (?,?,?,?)",
                            [(run_id, rev, n, "PENDING") for n in graph_for(context["mode"])])

    def _event(self, run_id, rev, node, event, detail):
        self.db.execute("INSERT INTO events(run_id,revision,ts,node,event,detail) VALUES (?,?,?,?,?,?)",
                        (run_id, rev, now(), node, event, canonical(detail)))

    def event(self, run_id, rev, node, event, detail):
        with self.db:
            self._event(run_id, rev, node, event, detail)

    def get(self, run_id):
        row = self.db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise WorkflowError("Unknown run ID")
        run = dict(row)
        context = self.db.execute("SELECT context FROM revisions WHERE run_id=? AND revision=?",
                                  (run_id, run["revision"])).fetchone()
        run["context"] = json.loads(context[0])
        return run

    def tasks(self, run_id, rev):
        rows = self.db.execute("SELECT * FROM tasks WHERE run_id=? AND revision=? ORDER BY rowid",
                               (run_id, rev)).fetchall()
        result = {}
        for row in rows:
            item = dict(row)
            item["output"] = json.loads(item["output"]) if item["output"] else None
            result[item["node"]] = item
        return result

    def set_status(self, run_id, status, detail=None):
        run = self.get(run_id)
        with self.db:
            self.db.execute("UPDATE runs SET status=?, updated=? WHERE id=?", (status, now(), run_id))
            if run["status"] != status:
                self._event(run_id, run["revision"], None, "RUN_STATUS", {"status":status, **(detail or {})})

    def start(self, run_id, rev, node):
        with self.db:
            self.db.execute("""UPDATE tasks SET status='RUNNING', attempts=attempts+1,
                started=COALESCE(started,?), finished=NULL,error=NULL
                WHERE run_id=? AND revision=? AND node=?""", (now(), run_id, rev, node))
            self._event(run_id, rev, node, "TASK_STARTED", {})

    def passed(self, run_id, rev, node, output):
        with self.db:
            self.db.execute("""UPDATE tasks SET status='PASSED',output=?,error=NULL,finished=?
                WHERE run_id=? AND revision=? AND node=?""", (canonical(output), now(), run_id, rev, node))
            self._event(run_id, rev, node, "TASK_PASSED", {"output_sha256":digest(output)})

    def failed(self, run_id, rev, node, error, retry=False):
        with self.db:
            self.db.execute("""UPDATE tasks SET status=?,error=?,finished=?
                WHERE run_id=? AND revision=? AND node=?""", ("PENDING" if retry else "FAILED", error, now(), run_id, rev, node))
            self._event(run_id, rev, node, "RETRY_SCHEDULED" if retry else "TASK_FAILED", {"error":error})

    def wait_approval(self, run_id, rev, node, approval_digest):
        with self.db:
            self.db.execute("""UPDATE tasks SET status='WAITING_APPROVAL',output=?
                WHERE run_id=? AND revision=? AND node=?""", (canonical({"digest":approval_digest}), run_id, rev, node))
            self._event(run_id, rev, node, "APPROVAL_REQUESTED", {"digest":approval_digest})
        self.set_status(run_id, "WAITING_APPROVAL")

    def revise(self, run_id, new_requirements, actor):
        if not isinstance(actor,str) or not actor.strip() or not new_requirements.strip():
            raise WorkflowError("Clarification and reviewer required")
        run = self.get(run_id)
        old = self.tasks(run_id, run["revision"])
        if run["status"] not in {"WAITING_CLARIFICATION", "WAITING_APPROVAL", "FAILED", "REJECTED", "ANALYSIS_COMPLETE"}:
            raise WorkflowError("Run must be paused or terminal before revision")
        # Never change the intent of an already-applied candidate.
        if "apply" in old and old["apply"]["attempts"]:
            raise WorkflowError("Candidate already attempted; start a new run for revised requirements")
        context = dict(run["context"])
        context["requirement"] = new_requirements
        rev = run["revision"] + 1
        with self.db:
            self.db.execute("UPDATE runs SET revision=?,status='CREATED',updated=? WHERE id=?", (rev, now(), run_id))
            self._insert_revision(run_id, rev, context)
            self._event(run_id, rev, None, "REPLANNED",
                        {"previous_revision":rev-1,"actor":actor,"invalidated_nodes":list(old),
                         "previous_context_sha256":digest(run["context"]), "new_context_sha256":digest(context),
                         "previous_output_digests":{n:digest(t["output"]) for n,t in old.items() if t["output"] is not None}})
        return rev

    def history(self, run_id):
        self.get(run_id)
        result = []
        for row in self.db.execute("SELECT * FROM events WHERE run_id=? ORDER BY seq", (run_id,)):
            item = dict(row)
            item["detail"] = json.loads(item["detail"])
            result.append(item)
        return result

    def overview(self, run_id):
        run = self.get(run_id)
        tasks = self.tasks(run_id, run["revision"])
        graph = graph_for(run["context"]["mode"])
        # Do not include candidate code in a routine status view.
        return {"id":run_id,"revision":run["revision"],"status":run["status"],
                "provider":run["context"]["provider"],"mode":run["context"]["mode"],
                "tasks":[{"node":n,"depends_on":list(graph[n]),"status":t["status"],
                          "attempts":t["attempts"],"error":t["error"],
                          **({"approval_digest":t["output"]["digest"]} if t["status"]=="WAITING_APPROVAL" else {})}
                         for n,t in tasks.items()]}

    def metrics(self, run_id):
        run = self.get(run_id)
        events = self.history(run_id)
        tasks = self.tasks(run_id, run["revision"])
        return {"elapsed_seconds":round((run["updated"] if run["status"] in TERMINAL else now())-run["created"], 3),
                "attempts_current_revision":sum(t["attempts"] for t in tasks.values()),
                "retry_count":sum(e["event"]=="RETRY_SCHEDULED" for e in events),
                "rollback_count":sum(e["event"]=="ROLLBACK_COMPLETED" and e["detail"].get("restored",False) for e in events),
                "revisions":run["revision"],"status":run["status"],
                "task_durations_seconds":{n:round(t["finished"]-t["started"],3)
                    for n,t in tasks.items() if t["started"] is not None and t["finished"] is not None}}

class Engine:
    def __init__(self, store, operations, workers=3, max_attempts=3):
        self.store, self.operations = store, operations
        self.workers, self.max_attempts = workers, max_attempts

    def _approval_digest(self, run, tasks, node):
        return digest({"run":run["id"],"revision":run["revision"],"node":node,
                       "context":run["context"],
                       "prior_outputs":{n:t["output"] for n,t in tasks.items() if t["status"]=="PASSED"}})

    def approve(self, run_id, node, code, actor, reject=False):
        run = self.store.get(run_id)
        tasks = self.store.tasks(run_id, run["revision"])
        if node not in APPROVALS or run["status"] != "WAITING_APPROVAL" or tasks.get(node,{}).get("status") != "WAITING_APPROVAL":
            raise WorkflowError("No pending approval for that gate")
        required = self._approval_digest(run, tasks, node)
        if code != required or tasks[node]["output"]["digest"] != required:
            raise WorkflowError("Approval digest mismatch; review the current artifact")
        if not actor.strip():
            raise WorkflowError("Approver name required")
        rev = run["revision"]
        self.store.event(run_id, rev, node, "APPROVAL_DECISION", {"actor":actor,"digest":code,"approved":not reject})
        if reject:
            self.store.failed(run_id, rev, node, "Human reviewer rejected")
            self._safe_stop(run, "REJECTED")
        else:
            self.store.passed(run_id, rev, node, {"actor":actor,"digest":code,"decision":"approved"})
            self.store.set_status(run_id, "READY")

    def _safe_stop(self, run, status="FAILED"):
        tasks = self.store.tasks(run["id"], run["revision"])
        if tasks.get("apply",{}).get("attempts",0):
            try:
                evidence = self.operations.rollback(run, tasks)
                self.store.event(run["id"],run["revision"],"apply","ROLLBACK_COMPLETED" if evidence.get("restored") else "ROLLBACK_NOT_NEEDED",evidence)
            except Exception as exc:
                self.store.event(run["id"],run["revision"],"apply","ROLLBACK_BLOCKED",{"error":str(exc)[:1500]})
        self.store.set_status(run["id"], status)

    def advance(self, run_id):
        run = self.store.get(run_id)
        rev = run["revision"]
        if run["status"] in TERMINAL or run["status"] in {"WAITING_CLARIFICATION","WAITING_APPROVAL"}:
            return self.store.overview(run_id)
        graph = graph_for(run["context"]["mode"])
        self.store.set_status(run_id,"RUNNING")
        while True:
            tasks = self.store.tasks(run_id, rev)
            # Abruptly interrupted work is never assumed successful or repeated blindly.
            interrupted = [n for n,t in tasks.items() if t["status"]=="RUNNING"]
            if interrupted:
                for n in interrupted:
                    self.store.failed(run_id,rev,n,"Interrupted execution; reconcile before a new run")
                self._safe_stop(run)
                break
            if any(t["status"]=="FAILED" for t in tasks.values()):
                self._safe_stop(run)
                break
            if all(t["status"]=="PASSED" for t in tasks.values()):
                self.store.set_status(run_id,"ANALYSIS_COMPLETE" if run["context"]["mode"]=="analysis" else "SUCCEEDED")
                break
            ready = [n for n,deps in graph.items() if tasks[n]["status"]=="PENDING" and all(tasks[d]["status"]=="PASSED" for d in deps)]
            if not ready:
                self.store.set_status(run_id,"FAILED",{"reason":"no executable node"})
                break
            approval = next((n for n in ready if n in APPROVALS), None)
            if approval:
                self.store.wait_approval(run_id,rev,approval,self._approval_digest(run,tasks,approval))
                break
            # Only ready nodes are scheduled. Independent validation stages can overlap.
            outputs = {n:t["output"] for n,t in tasks.items() if t["status"]=="PASSED"}
            with ThreadPoolExecutor(max_workers=self.workers) as pool:
                futures = {}
                for n in ready:
                    self.store.start(run_id,rev,n)
                    print(f"[Workflow: {n}] Starting attempt {tasks[n]['attempts']+1}", file=sys.stderr, flush=True)
                    futures[pool.submit(self.operations.perform,n,run,outputs,tasks[n]["attempts"]+1,tasks[n]["error"])]=n
                for future in as_completed(futures):
                    n = futures[future]
                    try:
                        result = future.result()
                        if not isinstance(result,dict):
                            raise WorkflowError("Operation returned no verified output")
                        self.store.passed(run_id,rev,n,result)
                        print(f"[Workflow: {n}] Passed",file=sys.stderr,flush=True)
                        if n=="requirements" and result.get("status")=="NEEDS_CLARIFICATION":
                            self.store.set_status(run_id,"WAITING_CLARIFICATION")
                    except Exception as exc:
                        retry = n in MODEL_NODES and tasks[n]["attempts"]+1 < self.max_attempts
                        self.store.failed(run_id,rev,n,str(exc)[:1500],retry)
                        if n in MODEL_NODES and not retry and run["context"]["provider"]=="ollama":
                            self.store.event(run_id,rev,n,"FALLBACK_REQUIRED",
                                {"note":"No model output accepted. A human may start an explicitly labelled fixture fallback, never automatic."})
                        print(f"[Workflow: {n}] Rejected; {'retry scheduled' if retry else 'safe stop'}",file=sys.stderr,flush=True)
            if self.store.get(run_id)["status"]=="WAITING_CLARIFICATION":
                break
        return self.store.overview(run_id)
