"""CLI to persist, inspect and advance controlled engineering workflows."""
import argparse
import fcntl
import json
import sys
from pathlib import Path
from .workflow import Store, Engine, WorkflowError
from .operations import repository_context, MIGRATION_REQUIREMENT
from .features import (FeatureOperations, FEATURE_MODES, GREENFIELD_REQUIREMENT,
    EXPIRY_REQUIREMENT, AMBIGUOUS_REQUIREMENT, GREENFIELD_CLARIFICATION, load_policy,
    policy_digest, check_base)
from .reporting import portfolio, run_evidence

def output(value):
    print(json.dumps(value,indent=2,ensure_ascii=False))

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--state-dir",default=".agentic-state",help="Local state folder; never commit")
    commands=p.add_subparsers(dest="command",required=True)
    new=commands.add_parser("new")
    new.add_argument("--mode",choices=("analysis","migration","expiry","greenfield_feature"),default="analysis")
    new.add_argument("--scenario",choices=("greenfield","brownfield","ambiguous"),default="greenfield")
    new.add_argument("--provider",choices=("fixture","ollama"),default="fixture")
    new.add_argument("--model",default="qwen2.5-coder:3b")
    new.add_argument("--repo",default="..")
    new.add_argument("--requirement",help="Custom engineering request for live model analysis")
    for command in ("advance","status","events","metrics","evidence"):
        commands.add_parser(command).add_argument("run_id")
    commands.add_parser("portfolio")
    fallback=commands.add_parser("fallback")
    fallback.add_argument("run_id")
    fallback.add_argument("--actor",required=True)
    show=commands.add_parser("show")
    show.add_argument("run_id")
    show.add_argument("node")
    show.add_argument("--revision",type=int)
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
            engine=Engine(store,FeatureOperations(state))
            if args.command=="new":
                from .scenarios import SCENARIOS
                if args.mode=="migration" and (args.scenario!="brownfield" or args.requirement):
                    raise WorkflowError("Migration execution is restricted to the predefined brownfield migration slice")
                if args.provider=="fixture" and args.requirement:
                    raise WorkflowError("Fixture mode does not reason about custom requirements")
                context={**repository_context(args.repo),"mode":args.mode,"scenario":args.scenario,
                         "provider":args.provider,"model":args.model,
                         "requirement":MIGRATION_REQUIREMENT if args.mode=="migration" else args.requirement or SCENARIOS[args.scenario]}
                if args.mode in FEATURE_MODES:
                    if args.requirement:
                        raise WorkflowError("Executable feature modes have predefined reviewed scopes")
                    if args.mode=="expiry" and args.scenario!="brownfield":
                        raise WorkflowError("Expiry requires brownfield scenario")
                    if args.mode=="greenfield_feature" and args.scenario not in {"greenfield","ambiguous"}:
                        raise WorkflowError("Greenfield feature requires greenfield or ambiguous scenario")
                    policy=load_policy(args.mode)
                    check_base(Path(context["repo"]),policy)
                    context["policy_digest"]=policy_digest(args.mode)
                    context["requirement"]=(EXPIRY_REQUIREMENT if args.mode=="expiry" else
                        AMBIGUOUS_REQUIREMENT if args.scenario=="ambiguous" else GREENFIELD_REQUIREMENT)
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
            elif args.command=="portfolio":
                output(portfolio(store))
            elif args.command=="evidence":
                output(run_evidence(store,args.run_id))
            elif args.command=="fallback":
                source=store.get(args.run_id)
                ctx=source["context"]
                tasks=store.tasks(args.run_id,source["revision"])
                if (source["status"]!="FAILED" or ctx["provider"]!="ollama"
                    or tasks.get("apply",{}).get("attempts")
                    or not any(e["event"]=="FALLBACK_REQUIRED" and e["revision"]==source["revision"] for e in store.history(args.run_id))
                    or not args.actor.strip()):
                    raise WorkflowError("Fallback requires a failed model run before application and explicit reviewer")
                if ctx["mode"]=="analysis":
                    raise WorkflowError("Fixture fallback is only supported for predefined executable scenarios")
                if repository_context(ctx["repo"])["base_commit"]!=ctx["base_commit"]:
                    raise WorkflowError("Baseline changed; start a new run")
                # No old approvals are inherited. Fallback is explicitly fixture-only.
                new_id=store.create({**ctx,"provider":"fixture","fallback_of":args.run_id})
                store.event(args.run_id,source["revision"],None,"FALLBACK_SELECTED",{"new_run_id":new_id,"actor":args.actor})
                store.event(new_id,1,None,"FALLBACK_FROM",{"source_run_id":args.run_id,"actor":args.actor})
                output(store.overview(new_id))
            elif args.command=="show":
                run=store.get(args.run_id)
                tasks=store.tasks(args.run_id,args.revision or run["revision"])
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
                ctx=run["context"]
                if ctx["mode"]=="greenfield_feature" and ctx["scenario"]=="ambiguous":
                    if run["status"]!="WAITING_CLARIFICATION" or args.clarification.strip()!=GREENFIELD_CLARIFICATION:
                        raise WorkflowError("Explicitly select the supported scope using the documented clarification")
                elif ctx["mode"] in FEATURE_MODES:
                    raise WorkflowError("Start a new feature run rather than changing its approved executable scope")
                elif ctx["provider"]=="fixture":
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
