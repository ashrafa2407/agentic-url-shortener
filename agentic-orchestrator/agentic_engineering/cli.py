"""Phase 3 diagnostic pipeline; Phase 4 will execute the DAG with governance."""
import argparse
import json
import sys
from .agents import Agents
from .model import OllamaModel, FixtureModel, ModelError
from .contracts import ContractError
from .codebase import snapshot
from .scenarios import SCENARIOS, fixtures

def analyze(model, requirement_text, inventory, draft_requested=False):
    agents = Agents(model)
    output = {"provider": model.name, "status": "ANALYZING", "executed_tasks": False,
              "note": "Proposed engineering artifacts only; no code applied, built, tested or released."}
    req = agents.requirements(requirement_text)
    output["requirement"] = req
    if req["status"] != "READY":
        output["status"] = "WAITING_CLARIFICATION"
        return output
    impact = agents.impact(req, inventory)
    arch = agents.architecture(req, impact)
    plan = agents.plan(req, impact, arch)
    output.update(status="PLAN_PROPOSED", impact=impact, architecture=arch, plan=plan)
    if draft_requested:
        if model.name == "fixture-test-only":
            raise ModelError("Fixture mode cannot generate implementation code")
        output["implementation_proposal"] = agents.developer(req, plan, arch, inventory)
        output["status"] = "DRAFT_PROPOSED_NOT_APPLIED"
    return output

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("fixture", "ollama"), default="fixture")
    parser.add_argument("--scenario", choices=SCENARIOS, default="greenfield")
    parser.add_argument("--service-dir", help="Path to synthetic Java service directory; omitted for empty greenfield inventory")
    parser.add_argument("--clarification", help="Explicit human clarification; use real model")
    parser.add_argument("--model", default="qwen2.5-coder:7b", help="Locally installed Ollama model")
    parser.add_argument("--draft", action="store_true", help="Generate unexecuted code proposals (real model only)")
    args = parser.parse_args(argv)
    try:
        if args.provider == "fixture" and (args.clarification or args.draft):
            raise ValueError("Fixture mode supports predefined test scenarios, not live clarification or code generation")
        if args.scenario == "brownfield" and not args.service_dir:
            raise ValueError("Brownfield requires --service-dir")
        inventory = snapshot(args.service_dir, include_content=args.provider == "ollama") if args.service_dir else []
        requirement_text = SCENARIOS[args.scenario]
        if args.clarification:
            requirement_text += "\nHuman clarification: " + args.clarification
        model = FixtureModel(fixtures(args.scenario, inventory)) if args.provider == "fixture" else OllamaModel(args.model)
        print(json.dumps(analyze(model, requirement_text, inventory, args.draft), indent=2, ensure_ascii=False))
        return 0
    except (ContractError, ModelError, ValueError, OSError) as exc:
        print(f"SAFE STOP: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
