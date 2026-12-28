import tempfile
import unittest
import threading
from pathlib import Path
from agentic_engineering.workflow import Store, Engine, WorkflowError
from agentic_engineering.operations import Operations, repository_context, checked, validate_migration, MIGRATION, SERVICE, V1, SQL


class FakeOperations:
    """Deterministic scheduler test double; no model, builds or tests are run here."""
    def __init__(self, fail=None, clarify=False, barrier=None):
        self.fail, self.clarify, self.barrier = fail, clarify, barrier
        self.calls = []
        self.rolled_back = False

    def perform(self, node, run, outputs, attempt, error):
        self.calls.append((node, attempt))
        if node == self.fail:
            raise WorkflowError("Injected failure")
        if node == "requirements":
            return {"status":"NEEDS_CLARIFICATION" if self.clarify else "READY"}
        if node in {"test","security","documentation"} and self.barrier:
            self.barrier.wait(timeout=5)
        return {"node":node,"attempt":attempt}

    def rollback(self, run, tasks):
        self.rolled_back = True
        return {"restored":True}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)/"db.sqlite3"
        self.store = Store(self.path)
        self.ops = FakeOperations()
        self.engine = Engine(self.store,self.ops)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def run_id(self, mode="migration"):
        return self.store.create({"mode":mode,"provider":"fixture","requirement":"test request"})

    def approve(self, run, gate):
        status = self.store.overview(run)
        task = next(t for t in status["tasks"] if t["node"] == gate)
        self.engine.approve(run,gate,task["approval_digest"],"reviewer")

    def test_durable_approval_and_parallel_join(self):
        run=self.run_id()
        self.ops.barrier=threading.Barrier(3)
        first=self.engine.advance(run)
        self.assertEqual(first["status"],"WAITING_APPROVAL")
        self.assertNotIn(("developer",1),self.ops.calls)
        self.store.close()
        self.store=Store(self.path)
        self.engine=Engine(self.store,self.ops)
        with self.assertRaises(WorkflowError):
            self.engine.approve(run,"approve_plan","incorrect","reviewer")
        self.approve(run,"approve_plan")
        self.assertEqual(self.engine.advance(run)["status"],"WAITING_APPROVAL")
        self.assertNotIn(("apply",1),self.ops.calls)
        self.approve(run,"approve_change")
        self.assertEqual(self.engine.advance(run)["status"],"WAITING_APPROVAL")
        self.assertNotIn(("finalize",1),self.ops.calls)
        self.approve(run,"approve_release")
        self.assertEqual(self.engine.advance(run)["status"],"SUCCEEDED")
        self.assertEqual(len([x for x in self.ops.calls if x[0]=="requirements"]),1)

    def test_clarification_revision_keeps_history(self):
        run=self.run_id("analysis")
        self.ops.clarify=True
        self.assertEqual(self.engine.advance(run)["status"],"WAITING_CLARIFICATION")
        self.assertEqual(self.store.revise(run,"Updated requirement","reviewer"),2)
        self.assertEqual(self.store.tasks(run,1)["requirements"]["output"]["status"],"NEEDS_CLARIFICATION")
        self.ops.clarify=False
        self.engine.advance(run)
        self.approve(run,"approve_plan")
        self.assertEqual(self.engine.advance(run)["status"],"ANALYSIS_COMPLETE")

    def test_bounded_retries(self):
        run=self.run_id()
        self.ops.fail="impact"
        self.assertEqual(self.engine.advance(run)["status"],"FAILED")
        self.assertEqual(self.store.metrics(run)["retry_count"],2)
        self.assertEqual(self.store.tasks(run,1)["impact"]["attempts"],3)
        self.assertNotIn(("apply",1),self.ops.calls)

    def test_failed_validation_rolls_back(self):
        run=self.run_id()
        self.engine.advance(run)
        self.approve(run,"approve_plan")
        self.engine.advance(run)
        self.approve(run,"approve_change")
        self.ops.fail="test"
        self.assertEqual(self.engine.advance(run)["status"],"FAILED")
        self.assertTrue(self.ops.rolled_back)
        self.assertEqual(self.store.metrics(run)["rollback_count"],1)
        self.assertNotIn(("finalize",1),self.ops.calls)

    def test_reject_change_never_applies(self):
        run=self.run_id()
        self.engine.advance(run)
        self.approve(run,"approve_plan")
        self.engine.advance(run)
        code=self.store.tasks(run,1)["approve_change"]["output"]["digest"]
        self.engine.approve(run,"approve_change",code,"reviewer",reject=True)
        self.assertEqual(self.store.get(run)["status"],"REJECTED")
        self.assertNotIn(("apply",1),self.ops.calls)

    def test_interrupted_task_not_reexecuted(self):
        run=self.run_id()
        self.store.start(run,1,"requirements")
        self.assertEqual(self.engine.advance(run)["status"],"FAILED")
        self.assertEqual(self.ops.calls,[])

    def test_release_rejection_rolls_back(self):
        run=self.run_id()
        self.engine.advance(run)
        self.approve(run,"approve_plan")
        self.engine.advance(run)
        self.approve(run,"approve_change")
        self.engine.advance(run)
        code=self.store.tasks(run,1)["approve_release"]["output"]["digest"]
        self.engine.approve(run,"approve_release",code,"reviewer",reject=True)
        self.assertTrue(self.ops.rolled_back)
        self.assertEqual(self.store.get(run)["status"],"REJECTED")


def proposal(content=SQL+"\n",path=MIGRATION,operation="create"):
    return {"changes":[{"path":path,"operation":operation,"content":content}]}


class MigrationPolicyTests(unittest.TestCase):
    def test_allow_only_additive_sql(self):
        self.assertEqual(validate_migration(proposal())["path"],MIGRATION)
        for change in (
            proposal("CREATE TABLE url_mapping (expires_at TIMESTAMPTZ);"),
            proposal(SQL+" DROP TABLE url_mapping;"),
            proposal(SQL,path=V1),
            proposal(SQL,operation="update"),
            proposal("ALTER TABLE url_mapping ADD COLUMN expires_at TIMESTAMPTZ NOT NULL;"),
        ):
            with self.subTest(change=change), self.assertRaises(WorkflowError):
                validate_migration(change)

    def test_real_git_worktree_apply_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"repo"
            service=root/SERVICE
            (service/V1).parent.mkdir(parents=True)
            (service/V1).write_text("CREATE TABLE url_mapping (id BIGINT);\n")
            (service/"build.gradle").write_text("// dummy test fixture\n")
            (service/"gradlew").write_text("#!/bin/sh\nexit 1\n")
            (root/".gitignore").write_text(".agentic-state/\n")
            checked(["git","init","-q"],root)
            checked(["git","config","user.email","test@example.invalid"],root)
            checked(["git","config","user.name","test"],root)
            checked(["git","add","."],root)
            checked(["git","commit","-qm","baseline"],root)
            run={"id":"sample","revision":1,"context":{**repository_context(root),"mode":"migration"}}
            ops=Operations(root/".agentic-state")
            outputs={"developer":proposal()}
            result=ops.perform("apply",run,outputs,1,None)
            candidate=Path(result["worktree"])
            self.assertEqual((candidate/SERVICE/MIGRATION).read_text(),SQL+"\n")
            self.assertFalse((service/MIGRATION).exists())
            self.assertEqual((candidate/SERVICE/V1).read_text(),(service/V1).read_text())
            self.assertTrue(ops.rollback(run,{"developer":{"output":proposal()}})["restored"])
            self.assertFalse((candidate/SERVICE/MIGRATION).exists())
            self.assertFalse((service/MIGRATION).exists())

if __name__ == "__main__":
    unittest.main()
