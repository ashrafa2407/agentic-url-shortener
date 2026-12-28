"""Dashboard tests. HTTP tests drive the real fixture CLI through the approval boundary."""
import json
import shutil
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

from agentic_engineering.dashboard import (Dashboard, DashboardError, JobManager,
    create_args, make_handler, ASSETS)
from agentic_engineering.features import GREENFIELD_CLARIFICATION
from agentic_engineering.operations import SERVICE, checked

PROJECT=Path(__file__).resolve().parents[2]

class DashboardInputTests(unittest.TestCase):
    def test_custom_requirement_only_ollama_analysis(self):
        body={"preset":"analysis","scenario":"brownfield","provider":"ollama","model":"qwen2.5-coder:3b","requirement":"Improve logging"}
        args=create_args(body,"/repo")
        self.assertIn("--requirement=Improve logging",args)
        with self.assertRaises(DashboardError):
            create_args({**body,"provider":"fixture"},"/repo")
        with self.assertRaises(DashboardError):
            create_args({**body,"preset":"expiry"},"/repo")
        with self.assertRaises(DashboardError):
            create_args({**body,"model":"--help"},"/repo")
        with self.assertRaises(DashboardError):
            create_args({**body,"preset":[]},"/repo")

    def test_fixed_executable_scope(self):
        args=create_args({"preset":"expiry","provider":"fixture","scenario":"greenfield","model":"qwen2.5-coder:3b"},"/repo")
        self.assertEqual(args[args.index("--scenario")+1],"brownfield")
        self.assertNotIn("--requirement",args)

    def test_one_background_job(self):
        entered=threading.Event(); release=threading.Event()
        def fake(args,progress):
            entered.set();release.wait(5)
            return {"status":"CREATED","id":"1234567890abcdef"}
        m=JobManager(".",".",runner=fake)
        try:
            m.start(["new"],"create")
            self.assertTrue(entered.wait(1))
            with self.assertRaises(DashboardError): m.start(["new"],"create")
        finally: release.set()
        deadline=time.monotonic()+5
        while m.snapshot()["status"]=="RUNNING" and time.monotonic()<deadline: time.sleep(.01)
        self.assertEqual(m.snapshot()["status"],"DONE")

class DashboardHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.root=Path(cls.tmp.name)/"repo"
        cls.project=cls.root/"agentic-orchestrator"
        (cls.project).mkdir(parents=True)
        shutil.copytree(PROJECT/SERVICE,cls.root/SERVICE,ignore=shutil.ignore_patterns(".gradle","build"))
        shutil.copytree(PROJECT/"agentic-orchestrator"/"agentic_engineering",cls.project/"agentic_engineering",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (cls.root/".gitignore").write_text(".agentic-state/\n__pycache__/\n.gradle/\nbuild/\n")
        for args in (["git","init","-q"],["git","config","user.email","test@example.invalid"],["git","config","user.name","test"],
                     ["git","add","."],["git","commit","-qm","baseline"]):
            checked(args,cls.root)
        cls.app=Dashboard(cls.project,cls.project/".agentic-state")
        cls.server=ThreadingHTTPServer(("127.0.0.1",0),make_handler(cls.app))
        cls.port=cls.server.server_address[1]
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.tmp.cleanup()

    def request(self,path,body=None,headers=None):
        conn=HTTPConnection("127.0.0.1",self.port,timeout=10)
        try:
            if body is None:
                conn.request("GET",path,headers=headers or {})
            else:
                h={"Origin":f"http://127.0.0.1:{self.port}","Content-Type":"application/json",
                   "X-Dashboard-Token":self.app.token}
                h.update(headers or {})
                conn.request("POST",path,json.dumps(body),h)
            r=conn.getresponse();raw=r.read()
            return r.status,dict(r.getheaders()),raw
        finally: conn.close()

    def api(self,path,body=None):
        code,headers,raw=self.request(path,body)
        self.assertIn(code,(200,202),raw)
        return json.loads(raw)

    def wait_job(self,body):
        job=self.api("/api/action",body)
        self.assertIn(job["status"],("RUNNING","DONE"))
        deadline=time.monotonic()+25
        while time.monotonic()<deadline:
            job=self.api("/api/job")
            if job["status"]!="RUNNING": break
            time.sleep(.05)
        self.assertEqual(job["status"],"DONE",job)
        return job["result"]

    def test_http_pages_and_local_guards(self):
        for path in ("/","/dashboard.css","/dashboard.js"):
            code,headers,raw=self.request(path)
            self.assertEqual(code,200)
            self.assertTrue(raw)
            self.assertIn("frame-ancestors 'none'",headers["Content-Security-Policy"])
        self.assertEqual(self.request("/api/bootstrap",headers={"Host":"evil.example"})[0],403)
        body={"action":"create","preset":"analysis","provider":"fixture"}
        self.assertEqual(self.request("/api/action",body,{"Origin":"https://evil.example"})[0],403)
        self.assertEqual(self.request("/api/action",body,{"X-Dashboard-Token":"wrong"})[0],403)
        self.assertEqual(self.api("/api/bootstrap")["csrf"],self.app.token)
        self.assertEqual(self.request("/api/action",{"action":"create","preset":[],"provider":"fixture"})[0],400)

    def test_real_fixture_cli_replan_approve_reject_and_export(self):
        created=self.wait_job({"action":"create","preset":"ambiguous","provider":"fixture"})
        run_id=created["id"];base={"run_id":run_id,"revision":1}
        paused=self.wait_job({"action":"advance",**base})
        self.assertEqual(paused["status"],"WAITING_CLARIFICATION")
        details=self.api("/api/run?id="+run_id)
        self.assertTrue(details["requirements"]["questions"])
        revised=self.wait_job({"action":"revise",**base,"actor":"reviewer","clarification":GREENFIELD_CLARIFICATION})
        self.assertEqual(revised["revision"],2)
        self.assertEqual(self.request("/api/action",{"action":"advance",**base})[0],400)
        base["revision"]=2
        plan=self.wait_job({"action":"advance",**base})
        self.assertEqual(plan["status"],"WAITING_APPROVAL")
        gate=next(t for t in plan["tasks"] if t["node"]=="approve_plan")
        approval={"action":"decision",**base,"gate":"approve_plan","digest":gate["approval_digest"],
                  "actor":"reviewer","decision":"approve","reviewed":False}
        self.assertEqual(self.request("/api/action",approval)[0],400)
        self.assertEqual(self.request("/api/action",{**approval,"reviewed":True,"digest":"incorrect"})[0],400)
        self.wait_job({**approval,"reviewed":True})
        proposal=self.wait_job({"action":"advance",**base})
        self.assertEqual(proposal["status"],"WAITING_APPROVAL")
        old=self.api("/api/artifact?id="+run_id+"&node=requirements&revision=1")
        self.assertEqual(old["output"]["status"],"NEEDS_CLARIFICATION")
        developer=self.api("/api/artifact?id="+run_id+"&node=developer&revision=2")
        self.assertEqual(len(developer["output"]["changes"]),2)
        gate=next(t for t in proposal["tasks"] if t["node"]=="approve_change")
        rejected=self.wait_job({"action":"decision",**base,"gate":"approve_change","digest":gate["approval_digest"],
                         "actor":"reviewer","decision":"reject","reviewed":True})
        self.assertEqual(rejected["status"],"REJECTED")
        self.assertFalse((self.app.state/"worktrees"/run_id).exists())
        evidence=self.api("/api/evidence?id="+run_id)
        self.assertEqual(evidence["metrics"]["revisions"],2)
        self.assertEqual(evidence["metrics"]["status"],"REJECTED")
        self.assertTrue(evidence["replanning_events"])
        self.assertEqual(self.api("/api/portfolio")["groups"][0]["terminal_runs"],1)
        self.assertTrue(any(v["id"]==run_id for v in self.api("/api/runs")))

if __name__=="__main__":
    unittest.main()
