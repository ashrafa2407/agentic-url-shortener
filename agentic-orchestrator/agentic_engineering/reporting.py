"""Local aggregate reliability and portable sanitized evidence."""
from collections import Counter, defaultdict
from statistics import mean
from .workflow import TERMINAL, digest

def run_evidence(store,run_id):
    run=store.get(run_id)
    tasks=store.tasks(run_id,run["revision"])
    events=store.history(run_id)
    test=tasks.get("test",{}).get("output") or {}
    final=tasks.get("finalize",{}).get("output") or {}
    developer=tasks.get("developer",{}).get("output") or {}
    first_failure={}
    retry_recovery=[]
    rollback_recovery=[]
    for event in events:
        rev=event["revision"]; node=event["node"]; key=(rev,node)
        if event["event"]=="RETRY_SCHEDULED":
            first_failure.setdefault(key,event["ts"])
        elif event["event"]=="TASK_PASSED" and key in first_failure:
            retry_recovery.append(event["ts"]-first_failure.pop(key))
        elif event["event"]=="TASK_FAILED":
            first_failure.setdefault((rev,"__rollback__"),event["ts"])
        elif event["event"]=="ROLLBACK_COMPLETED" and event["detail"].get("restored"):
            first=first_failure.pop((rev,"__rollback__"),None)
            if first is not None: rollback_recovery.append(event["ts"]-first)
    return {
        "run_id":run_id,"mode":run["context"]["mode"],"scenario":run["context"]["scenario"],
        "provider":run["context"]["provider"],"model":run["context"].get("model"),
        "base_commit":run["context"].get("base_commit"),
        "fallback_of":run["context"].get("fallback_of"),
        "metrics":store.metrics(run_id),
        "candidate_sha256":final.get("candidate_sha256") or test.get("candidate_sha256"),
        "artifact_digests":{n:digest(t["output"]) for n,t in tasks.items() if t["status"]=="PASSED"},
        "provenance":developer.get("origins") or (
            {"developer":"live_model" if run["context"]["provider"]=="ollama" else "fixture_simulation"} if developer else {}),
        "test_totals":test.get("test_totals"),"test_suites":test.get("suites",[]),
        "required_test_methods_verified":test.get("required_test_methods_verified"),
        "approvals":[{"revision":e["revision"],"gate":e["node"],"approved":e["detail"]["approved"],
                      "digest":e["detail"]["digest"],"timestamp":e["ts"]}
                      for e in events if e["event"]=="APPROVAL_DECISION"],
        "replanning_events":[{"revision":e["revision"],"previous_revision":e["detail"]["previous_revision"],
                              "invalidated_nodes":e["detail"]["invalidated_nodes"],
                              "previous_output_digests":e["detail"].get("previous_output_digests",{})}
                              for e in events if e["event"]=="REPLANNED"],
        "rollback_events":[{"revision":e["revision"],"event":e["event"],"restored":e["detail"].get("restored",False)}
                            for e in events if e["event"] in {"ROLLBACK_COMPLETED","ROLLBACK_BLOCKED","ROLLBACK_NOT_NEEDED"}],
        "retry_recovery_seconds":[round(v,3) for v in retry_recovery],
        "source_restore_seconds":[round(v,3) for v in rollback_recovery],
        "limitations":"Local measured evidence; no raw logs, credentials, source code, absolute paths or service availability MTTR."
    }

def portfolio(store):
    groups=defaultdict(list)
    for row in store.db.execute("SELECT id FROM runs ORDER BY created").fetchall():
        value=run_evidence(store,row["id"])
        groups[(value["provider"],value["mode"])].append(value)
    result=[]
    for (provider,mode),values in sorted(groups.items()):
        terminal=[e for e in values if e["metrics"]["status"] in TERMINAL]
        counts=Counter(e["metrics"]["status"] for e in values)
        denominator=len(terminal)
        successful=counts["SUCCEEDED"]+counts["ANALYSIS_COMPLETE"]
        retries=sum(e["metrics"]["retry_count"] for e in values)
        rollbacks=sum(e["metrics"]["rollback_count"] for e in values)
        recovered=[d for e in values for d in e["retry_recovery_seconds"]]
        restored=[d for e in values for d in e["source_restore_seconds"]]
        result.append({"provider":provider,"mode":mode,"runs":len(values),"terminal_runs":denominator,
            "status_counts":dict(counts),"success_rate":round(successful/denominator,4) if denominator else None,
            "retry_count":retries,"runs_with_retries":sum(e["metrics"]["retry_count"]>0 for e in values),
            "rollback_count":rollbacks,"runs_with_rollback":sum(e["metrics"]["rollback_count"]>0 for e in values),
            "mean_terminal_elapsed_seconds":round(mean(e["metrics"]["elapsed_seconds"] for e in terminal),3) if terminal else None,
            "mean_recovered_retry_seconds":round(mean(recovered),3) if recovered else None,
            "mttr_source_restore_seconds":round(mean(restored),3) if restored else None,
            "source_restore_samples":len(restored)})
    return {"groups":result,"definitions":{"success_rate":"successful terminal runs / all terminal runs including intentional rejection; split by provider and mode",
        "elapsed":"end-to-end wall time includes human wait",
        "mttr_source_restore":"mean time from recorded task failure/rejection to successful candidate source restore; not production outage MTTR; null when no sample",
        "retry_recovery":"first scheduled retry to subsequent task pass; unresolved retries excluded"}}
