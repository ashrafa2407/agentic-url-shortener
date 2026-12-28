"""Final extension: policy and actual Git isolation; no Gradle/model simulated as real."""
import json
import io
from contextlib import redirect_stdout
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from agentic_engineering.features import (ASSETS, BASE_TESTS, FEATURE_MODES, FeatureOperations,
    GREENFIELD_CLARIFICATION, AMBIGUOUS_REQUIREMENT, GREENFIELD_REQUIREMENT, compose_candidate,
    check_base, load_policy, policy_digest, report_evidence, validate_candidate, validate_model)
from agentic_engineering.operations import SERVICE, checked, git, repository_context
from agentic_engineering.reporting import portfolio, run_evidence
from agentic_engineering.workflow import Engine, Store, WorkflowError

PROJECT=Path(__file__).resolve().parents[2]

def model_proposal(mode):
    item=next(p for p in load_policy(mode)["changes"] if p["origin"]=="model")
    return {"summary":"Fixture code","changes":[{"path":item["path"],"operation":"create",
        "rationale":"Test scope","content":(ASSETS/mode/item["path"]).read_text()}],
        "risks":[],"suggested_tests":["Run tests"]}

class FeatureTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)/"repo"
        self.root.mkdir()
        shutil.copytree(PROJECT/SERVICE,self.root/SERVICE,ignore=shutil.ignore_patterns("build",".gradle"))
        (self.root/".gitignore").write_text(".agentic-state/\nbuild/\n.gradle/\n")
        checked(["git","init","-q"],self.root)
        checked(["git","config","user.email","test@example.invalid"],self.root)
        checked(["git","config","user.name","fixture"],self.root)
        checked(["git","add","."],self.root)
        checked(["git","commit","-qm","baseline"],self.root)
        self.state=self.root/".agentic-state"
        self.ops=FeatureOperations(self.state)

    def tearDown(self): self.tmp.cleanup()

    def context(self,mode,scenario=None,provider="fixture"):
        return {**repository_context(self.root),"mode":mode,
                "scenario":scenario or ("brownfield" if mode=="expiry" else "greenfield"),
                "provider":provider,"model":"test","requirement":AMBIGUOUS_REQUIREMENT if scenario=="ambiguous" else GREENFIELD_REQUIREMENT,
                "policy_digest":policy_digest(mode)}

    def test_reviewed_features_apply_and_restore_real_git(self):
        for mode in FEATURE_MODES:
            with self.subTest(mode=mode):
                run={"id":mode,"revision":1,"context":self.context(mode)}
                proposal=compose_candidate(mode,model_proposal(mode),"fixture")
                outputs={"developer":proposal}
                result=self.ops.perform("apply",run,outputs,1,None)
                candidate=Path(result["worktree"])
                for item in load_policy(mode)["changes"]:
                    file=candidate/SERVICE/item["path"]
                    self.assertTrue(file.is_file())
                    if item["operation"]=="create":
                        self.assertFalse((self.root/SERVICE/item["path"]).exists())
                self.assertEqual(git(self.root,"status","--porcelain"),"")
                self.assertTrue(self.ops.rollback(run,{"developer":{"output":proposal}})["restored"])
                self.assertEqual(git(candidate,"status","--porcelain"),"")
                self.assertEqual(git(self.root,"status","--porcelain"),"")

    def test_reject_unapproved_java_and_sql(self):
        for mode in FEATURE_MODES:
            proposal=model_proposal(mode)
            proposal["changes"][0]["content"]+="\n// other code\n"
            with self.assertRaises(WorkflowError):
                validate_model(mode,proposal)

    def test_no_silent_model_provenance_change(self):
        mode="expiry"
        candidate=compose_candidate(mode,model_proposal(mode),"fixture")
        with self.assertRaises(WorkflowError):
            validate_candidate(mode,candidate,policy_digest(mode),"ollama")

    def test_reject_tampered_reference_and_baseline(self):
        mode="expiry"
        candidate=compose_candidate(mode,model_proposal(mode),"fixture")
        candidate["changes"][1]["content"]+="// modified"
        with self.assertRaises(WorkflowError):
            validate_candidate(mode,candidate,policy_digest(mode),"fixture")
        item=next(p for p in load_policy(mode)["changes"] if p["operation"]=="update")
        with (self.root/SERVICE/item["path"]).open("a") as file:
            file.write("// changed")
        with self.assertRaises(WorkflowError):
            check_base(self.root,load_policy(mode))

    def test_reject_unexpected_worktree_changes(self):
        mode="greenfield_feature"
        run={"id":"tamper","revision":1,"context":self.context(mode)}
        proposal=compose_candidate(mode,model_proposal(mode),"fixture")
        outputs={"developer":proposal}
        candidate=Path(self.ops.perform("apply",run,outputs,1,None)["worktree"])
        (candidate/"unexpected.txt").write_text("user change")
        with self.assertRaises(WorkflowError):
            self.ops.perform("security",run,outputs,1,None)
        with self.assertRaises(WorkflowError):
            self.ops.rollback(run,{"developer":{"output":proposal}})
        self.assertTrue((candidate/"unexpected.txt").exists())

    def test_ambiguous_fixture_replans_no_old_approval(self):
        store=Store(self.state/"workflow.sqlite")
        try:
            engine=Engine(store,self.ops)
            run=store.create(self.context("greenfield_feature","ambiguous"))
            self.assertEqual(engine.advance(run)["status"],"WAITING_CLARIFICATION")
            self.assertEqual(store.revise(run,AMBIGUOUS_REQUIREMENT+"\nHuman clarification: "+GREENFIELD_CLARIFICATION,"reviewer"),2)
            self.assertEqual(engine.advance(run)["status"],"WAITING_APPROVAL")
            self.assertEqual(store.tasks(run,1)["requirements"]["output"]["status"],"NEEDS_CLARIFICATION")
            self.assertEqual(store.tasks(run,2)["requirements"]["output"]["status"],"READY")
            evidence=run_evidence(store,run)
            self.assertTrue(evidence["replanning_events"][0]["previous_output_digests"])
            self.assertEqual(evidence["scenario"],"ambiguous")
            self.assertEqual(portfolio(store)["groups"][0]["terminal_runs"],0)
        finally: store.close()

    def test_report_requires_named_features_and_all_base_checks(self):
        mode="greenfield_feature"
        policy=load_policy(mode)
        folder=self.root/SERVICE/"build/test-results/test"
        folder.mkdir(parents=True)
        # Synthetic XML inputs test the parser. They do NOT demonstrate real tests.
        from xml.etree.ElementTree import Element, SubElement, ElementTree
        expected={k:set(v) for k,v in BASE_TESTS.items()}
        for k,v in policy["required_tests"].items(): expected.setdefault(k,set()).update(v)
        for i,(suite,methods) in enumerate(expected.items()):
            root=Element("testsuite",name=suite,tests=str(len(methods)),failures="0",errors="0",skipped="0")
            for name in methods: SubElement(root,"testcase",name=name+"()")
            ElementTree(root).write(folder/f"TEST-{i}.xml")
        self.assertEqual(report_evidence(self.root,policy)["test_totals"]["tests"],10)
        (folder/"TEST-0.xml").unlink()
        with self.assertRaises(WorkflowError):
            report_evidence(self.root,policy)

    def test_explicit_fallback_creates_fresh_fixture_run(self):
        from agentic_engineering.workflow_cli import main
        store=Store(self.state/"workflows.sqlite3")
        run=store.create(self.context("expiry",provider="ollama"))
        store.start(run,1,"requirements")
        store.failed(run,1,"requirements","model rejected")
        store.event(run,1,"requirements","FALLBACK_REQUIRED",{"note":"Test injected failure"})
        store.set_status(run,"FAILED")
        store.close()
        captured=io.StringIO()
        with redirect_stdout(captured):
            code=main(["--state-dir",str(self.state),"fallback",run,"--actor","reviewer"])
        self.assertEqual(code,0)
        result=json.loads(captured.getvalue())
        self.assertNotEqual(result["id"],run)
        self.assertEqual(result["provider"],"fixture")
        self.assertEqual(result["status"],"CREATED")
        self.assertTrue(all(t["status"]=="PENDING" for t in result["tasks"]))
        store=Store(self.state/"workflows.sqlite3")
        try:
            self.assertEqual(store.get(result["id"])["context"]["fallback_of"],run)
            self.assertEqual(store.get(run)["status"],"FAILED")
        finally: store.close()

    def test_aggregate_recovery_is_observed_not_invented(self):
        store=Store(self.state/"workflow.sqlite")
        try:
            run=store.create(self.context("expiry"))
            store.start(run,1,"requirements")
            store.failed(run,1,"requirements","injected failure",True)
            store.start(run,1,"requirements")
            store.passed(run,1,"requirements",{"status":"READY"})
            store.start(run,1,"apply")
            store.failed(run,1,"apply","injected application failure")
            store.event(run,1,"apply","ROLLBACK_COMPLETED",{"restored":True})
            store.set_status(run,"FAILED")
            group=portfolio(store)["groups"][0]
            self.assertEqual(group["retry_count"],1)
            self.assertEqual(group["source_restore_samples"],1)
            self.assertEqual(group["success_rate"],0.0)
            self.assertIsNotNone(group["mttr_source_restore_seconds"])
        finally: store.close()

if __name__=="__main__": unittest.main()
