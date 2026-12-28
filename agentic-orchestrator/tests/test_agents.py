import unittest
import tempfile
from pathlib import Path
from copy import deepcopy
from agentic_engineering import contracts
from agentic_engineering.cli import analyze
from agentic_engineering.codebase import snapshot
from agentic_engineering.model import FixtureModel, ModelError
from agentic_engineering.scenarios import SCENARIOS, fixtures

class AgentTests(unittest.TestCase):
    def test_greenfield_plan_has_parallel_validation(self):
        model = FixtureModel(fixtures("greenfield", []))
        outcome = analyze(model, SCENARIOS["greenfield"], [])
        self.assertEqual(outcome["status"], "PLAN_PROPOSED")
        self.assertFalse(outcome["executed_tasks"])
        self.assertEqual(model.calls, ["requirements", "architecture", "plan"])
        tasks = outcome["plan"]["tasks"]
        self.assertEqual({t["id"] for t in tasks if t["depends_on"] == ["build"]}, {"test", "security", "docs"})

    def test_ambiguity_halts_before_planning(self):
        model = FixtureModel(fixtures("ambiguous", []))
        outcome = analyze(model, SCENARIOS["ambiguous"], [])
        self.assertEqual(outcome["status"], "WAITING_CLARIFICATION")
        self.assertEqual(model.calls, ["requirements"])

    def test_brownfield_paths_grounded_in_inventory(self):
        inventory = [{"path":"src/main/java/example/UrlService.java"}]
        model = FixtureModel(fixtures("brownfield", inventory))
        outcome = analyze(model, SCENARIOS["brownfield"], inventory)
        self.assertEqual(outcome["impact"]["impacted_files"], [inventory[0]["path"]])

    def test_fixture_cannot_claim_generated_code(self):
        with self.assertRaises(ModelError):
            analyze(FixtureModel(fixtures("greenfield", [])), SCENARIOS["greenfield"], [], True)

    def test_invalid_ready_with_questions(self):
        req = deepcopy(fixtures("greenfield", [])["requirements"])
        req["questions"] = ["Unknown"]
        with self.assertRaises(contracts.ContractError):
            contracts.requirement(req)

    def test_cycle_rejected(self):
        plan = deepcopy(fixtures("greenfield", [])["plan"])
        plan["tasks"][0]["depends_on"] = ["release"]
        with self.assertRaises(contracts.ContractError):
            contracts.plan(plan)

    def test_unknown_dependency_rejected(self):
        plan = deepcopy(fixtures("greenfield", [])["plan"])
        plan["tasks"][1]["depends_on"] = ["not_real"]
        with self.assertRaises(contracts.ContractError):
            contracts.plan(plan)

    def test_release_must_join_all_paths(self):
        plan = deepcopy(fixtures("greenfield", [])["plan"])
        plan["tasks"][-1]["depends_on"] = ["test"]
        with self.assertRaises(contracts.ContractError):
            contracts.plan(plan)

    def test_invented_file_rejected(self):
        data = fixtures("brownfield", [])["impact"]
        data["impacted_files"] = ["nonexistent.java"]
        with self.assertRaises(contracts.ContractError):
            contracts.impact(data, set())

    def test_unsafe_proposal_paths_rejected(self):
        for p in ("../secret.txt", "/tmp/Unsafe.java", "src/main/java/../X.java", ".env", "build.gradle", ".git/hooks/unsafe.java"):
            self.assertFalse(contracts.allowed_path(p))
        self.assertTrue(contracts.allowed_path("src/main/java/example/Safe.java"))

    def test_draft_proposal_validated(self):
        data = {"summary":"A draft","changes":[{"path":"src/main/java/example/Safe.java","operation":"create",
                "rationale":"Example","content":"class Safe {}"}],"risks":[],"suggested_tests":["Compile Java"]}
        self.assertEqual(contracts.draft(data), data)
        data["changes"][0]["operation"] = "delete"
        with self.assertRaises(contracts.ContractError):
            contracts.draft(data)

    def test_inventory_ignores_env_and_symlink_and_omits_obvious_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "build.gradle").write_text("")
            (root / ".env").write_text("SECRET=ignored")
            src = root / "src/main/java"
            src.mkdir(parents=True)
            (src / "Safe.java").write_text("class Safe {}")
            (src / "Unsafe.java").write_text('class Unsafe { String password = "not-a-real-secret-test"; }')
            (src / "Link.java").symlink_to(root / ".env")
            inventory = {item["path"]:item for item in snapshot(root)}
            self.assertEqual(set(inventory), {"src/main/java/Safe.java", "src/main/java/Unsafe.java"})
            self.assertIn("content", inventory["src/main/java/Safe.java"])
            self.assertNotIn("content", inventory["src/main/java/Unsafe.java"])

if __name__ == "__main__":
    unittest.main()
