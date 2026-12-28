"""CLI to persist, inspect and advance controlled engineering workflows."""
import argparse
import fcntl
import json
import sys
from pathlib import Path
from .workflow import Store, Engine, WorkflowError
from .operations import Operations, repository_context, MIGRATION_REQUIREMENT

def output(value):
    print(json.dumps(value,indent=2,ensure_ascii=False))

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--state-dir",default=".agentic-state",help="Local state folder; never commit")
    commands=p.add_subparsers(dest="command",required=True)
    new=commands.add_parser("new")
    new.add_argument("--mode",choices=("analysis","migration"),default="analysis")
    new.add_argument("--scenario",choices=("greenfield","brownfield","ambiguous"),default="greenfield")
    new.add_argument("--provider",choices=("fixture","ollama"),default="fixture")
    new.add_argument("--model",default="qwen2.5-coder:3b")
    new.add_argument("--repo",default="..")
    new.add_argument("--requirement",help="Custom engineering request for live model analysis")
    for command in ("advance","status","events","metrics"):
        commands.add_parser(command).add_argument("run_id")
    show=commands.add_parser("show")
    show.add_argument("run_id")
    show.add_argument("node")
    decision=commands.add_parser("approve")
    decision.add_argument("run_id")
    decision.add_argument("gate",choices=("approve_plan","approve_change","approve_release"))
    decision.add_argument("--digest",required=True)
    decision.add_argument("--actor",required=True)
    decision.add_argument("--reject",action="store_true")
    revise=commands.add_parser("revise")
    revise.add_argument("run_id")
    revise.add_argument("--clarification",required=True)
    revise.add_argument("--actor",required=True)
    args=p.parse_args(argv)
    state=Path(args.state_dir).resolve()
    state.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (state/".lock").open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print("SAFE STOP: Another workflow command is running",file=sys.stderr)
            return 1
        store=Store(state/"workflows.sqlite3")
        try:
            engine=Engine(store,Operations(state))
            if args.command=="new":
                from .scenarios import SCENARIOS
                if args.mode=="migration" and (args.scenario!="brownfield" or args.requirement):
                    raise WorkflowError("Migration execution is restricted to the predefined brownfield migration slice")
                if args.provider=="fixture" and args.requirement:
                    raise WorkflowError("Fixture mode does not reason about custom requirements")
                context={**repository_context(args.repo),"mode":args.mode,"scenario":args.scenario,
                         "provider":args.provider,"model":args.model,
                         "requirement":MIGRATION_REQUIREMENT if args.mode=="migration" else args.requirement or SCENARIOS[args.scenario]}
                run_id=store.create(context)
                output(store.overview(run_id))
            elif args.command=="advance":
                result=engine.advance(args.run_id)
                output(result)
                if result["status"]=="FAILED":
                    return 1
            elif args.command=="status":
                output(store.overview(args.run_id))
            elif args.command=="events":
                output(store.history(args.run_id))
            elif args.command=="metrics":
                output(store.metrics(args.run_id))
            elif args.command=="show":
                run=store.get(args.run_id)
                tasks=store.tasks(args.run_id,run["revision"])
                if args.node not in tasks:
                    raise WorkflowError("Unknown node")
                output(tasks[args.node])
            elif args.command=="approve":
                engine.approve(args.run_id,args.gate,args.digest,args.actor,args.reject)
                output(store.overview(args.run_id))
            elif args.command=="revise":
                run=store.get(args.run_id)
                if run["context"]["mode"]=="migration" and not args.clarification.strip():
                    raise WorkflowError("Clarification cannot be blank")
                if run["context"]["provider"]=="fixture":
                    raise WorkflowError("Live clarification requires a real model; fixture responses are static")
                text=run["context"]["requirement"]+"\nHuman clarification: "+args.clarification
                store.revise(args.run_id,text,args.actor)
                output(store.overview(args.run_id))
            return 0
        except (WorkflowError,ValueError,OSError) as exc:
            print(f"SAFE STOP: {exc}",file=sys.stderr)
            return 1
        finally:
            store.close()

if __name__=="__main__":
    raise SystemExit(main())
