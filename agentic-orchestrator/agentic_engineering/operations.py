"""Controlled operation adapters. Phase 4 execution scope: one additive SQL migration."""
from __future__ import annotations
import difflib
import hashlib
import os
import subprocess
import tempfile
from pathlib import Path
from xml.etree import ElementTree
from .workflow import WorkflowError, digest

MIGRATION = "src/main/resources/db/migration/V2__add_url_expiration.sql"
V1 = "src/main/resources/db/migration/V1__create_url_mapping.sql"
SERVICE = "url-shortener-service"
SQL = "ALTER TABLE url_mapping ADD COLUMN expires_at TIMESTAMPTZ;"
MIGRATION_REQUIREMENT = (
    "Implement only the migration slice of optional URL expiration. "
    "Create src/main/resources/db/migration/V2__add_url_expiration.sql. "
    "The existing PostgreSQL table is url_mapping; add nullable expires_at TIMESTAMPTZ using ALTER TABLE. "
    "Never CREATE TABLE or change V1, Java files, authentication, deployment or existing records. "
    "The full expired redirect (410) behavior is deferred to subsequent Java implementation. "
    "Build the existing Java project and run its existing integration tests using Flyway."
)

def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()

def tool(args, cwd, timeout=600):
    # Fixed arguments are selected by the application, not model output.
    allowed_env = ("PATH","HOME","USER","LOGNAME","TMPDIR","TMP","TEMP","LANG","LC_ALL","JAVA_HOME","GRADLE_USER_HOME")
    env = {k:os.environ[k] for k in allowed_env if k in os.environ}
    with tempfile.TemporaryFile() as log:
        try:
            process = subprocess.run(args,cwd=cwd,env=env,stdin=subprocess.DEVNULL,
                                     stdout=log,stderr=subprocess.STDOUT,timeout=timeout,check=False)
        except subprocess.TimeoutExpired as exc:
            raise WorkflowError(f"Tool timed out: {args[0]}") from exc
        except OSError as exc:
            raise WorkflowError(f"Tool could not start: {args[0]} ({type(exc).__name__})") from exc
        size = log.tell()
        log.seek(max(0, size-30000))
        output = log.read().decode("utf-8",errors="replace")
    return {"command":args,"exit_code":process.returncode,"output_tail":output,"log_truncated":size>30000}

def checked(args,cwd,timeout=600):
    result=tool(args,cwd,timeout)
    if result["exit_code"]:
        raise WorkflowError(f"Tool failed: {' '.join(args)} [exit={result['exit_code']}]\n{result['output_tail'][-1000:]}")
    return result

def git(root,*args):
    return checked(["git",*args],root,timeout=60)["output_tail"].strip()

def validate_migration(proposal):
    if not isinstance(proposal,dict) or not isinstance(proposal.get("changes"),list) or len(proposal["changes"])!=1:
        raise WorkflowError("Migration policy requires exactly one proposed file")
    change = proposal["changes"][0]
    if change.get("path")!=MIGRATION or change.get("operation")!="create":
        raise WorkflowError("Migration policy permits creation of V2 only")
    content=change.get("content")
    if not isinstance(content,str) or " ".join(content.strip().split()).upper()!=SQL.upper():
        raise WorkflowError("Only the approved additive nullable ALTER TABLE statement is permitted; no other SQL")
    return {"path":MIGRATION,"content":content,"sha256":sha(content)}

def repository_context(repo):
    root=Path(repo).resolve(strict=True)
    actual=Path(git(root,"rev-parse","--show-toplevel")).resolve()
    if root!=actual:
        raise WorkflowError("Specify the repository root (parent of url-shortener-service)")
    if not (root/SERVICE/"build.gradle").is_file() or not (root/SERVICE/"gradlew").is_file():
        raise WorkflowError("Java service or committed Gradle wrapper missing")
    if git(root,"status","--porcelain","--untracked-files=all","--",SERVICE):
        raise WorkflowError("Java working tree has uncommitted changes; review and commit baseline first")
    base=git(root,"rev-parse","HEAD")
    git(root,"ls-files","--error-unmatch",f"{SERVICE}/gradlew",f"{SERVICE}/{V1}")
    return {"repo":str(root),"base_commit":base}

class Operations:
    def __init__(self,state_root):
        self.state_root=Path(state_root).resolve()

    def _root(self,run):
        return Path(run["context"]["repo"])

    def _candidate(self,run):
        return self.state_root/"worktrees"/run["id"]/str(run["revision"])

    def _baseline_inventory(self,run,scope=False):
        from .codebase import snapshot
        root=self._root(run)
        if git(root,"rev-parse","HEAD")!=run["context"]["base_commit"]:
            raise WorkflowError("Baseline changed since run creation; create a new run")
        if git(root,"status","--porcelain","--untracked-files=all","--",SERVICE):
            raise WorkflowError("Java working tree changed since run creation")
        files=snapshot(root/SERVICE,include_content=run["context"]["provider"]=="ollama")
        if scope:
            files=[f for f in files if f["path"]==V1]
            if len(files)!=1:
                raise WorkflowError("Existing Flyway V1 migration not found")
        return files

    def _agents(self,run,inventory):
        from .agents import Agents
        from .model import OllamaModel, FixtureModel
        from .scenarios import fixtures
        ctx=run["context"]
        if ctx["provider"]=="ollama":
            return Agents(OllamaModel(ctx["model"]))
        responses=fixtures(ctx["scenario"],inventory)
        if ctx["mode"]=="migration":
            # Explicitly simulated model outputs, real execution checks still run.
            responses["requirements"]={"status":"READY","summary":MIGRATION_REQUIREMENT,
                "acceptance_criteria":["Create nullable V2 migration only","Existing integration tests pass"],
                "questions":[],"assumptions":[],"constraints":["No Java changes","No V1 changes"]}
            responses["impact"]={"summary":"Fixture migration impact","impacted_files":[V1],
                "data_flow":["Flyway applies new migration to url_mapping"],"risks":["Verify additive schema change"]}
            responses["architecture"]={"components":["Flyway","PostgreSQL"],"api_changes":[],
                "data_changes":["Nullable expires_at TIMESTAMPTZ"],"decisions":["Preserve V1 and Java behavior"],"risks":["Migration validation required"]}
            responses["plan"]["tasks"][0]["description"]="Propose the additive V2 migration only"
            responses["plan"]["tasks"][0]["exit_gate"]="Exactly one reviewable new SQL file"
            responses["developer"]={"summary":"Fixture proposal, not actual LLM output",
                "changes":[{"path":MIGRATION,"operation":"create","rationale":"Add nullable column","content":SQL+"\n"}],
                "risks":[],"suggested_tests":["Run existing PostgreSQL integration tests"]}
        return Agents(FixtureModel(responses))

    def _verify_candidate(self,run,outputs):
        candidate=self._candidate(run)
        if not candidate.is_dir() or candidate.is_symlink():
            raise WorkflowError("Owned worktree missing")
        if Path(git(candidate,"rev-parse","--show-toplevel")).resolve()!=candidate.resolve():
            raise WorkflowError("Candidate is not its own Git worktree")
        if git(candidate,"rev-parse","HEAD")!=run["context"]["base_commit"]:
            raise WorkflowError("Candidate baseline changed")
        expected=validate_migration(outputs["developer"])
        path=candidate/SERVICE/MIGRATION
        if path.is_symlink() or any(p.is_symlink() for p in path.parents if p!=candidate and candidate in p.parents):
            raise WorkflowError("Candidate path is a symlink")
        if not path.is_file() or sha(path.read_text())!=expected["sha256"]:
            raise WorkflowError("Candidate differs from approved proposal")
        actual=git(candidate,"status","--porcelain","--untracked-files=all")
        if actual!=f"?? {SERVICE}/{MIGRATION}":
            raise WorkflowError("Unexpected worktree changes; review manually")
        return candidate,expected

    def perform(self,node,run,outputs,attempt,last_error):
        ctx=run["context"]
        scoped=ctx["mode"]=="migration"
        if node in {"requirements","impact","architecture","plan","developer"}:
            inventory=[] if ctx["scenario"]=="greenfield" and not scoped else self._baseline_inventory(run,scope=scoped)
            agents=self._agents(run,inventory)
            feedback=f" Previous attempt rejected: {last_error}. Correct this issue." if last_error else ""
            req=dict(outputs.get("requirements",{}))
            if feedback:
                req["retry_feedback"]=feedback
            if node=="requirements":
                return agents.requirements(ctx["requirement"]+feedback)
            if node=="impact":
                return agents.impact(req,inventory)
            if node=="architecture":
                return agents.architecture(req,outputs["impact"])
            if node=="plan":
                return agents.plan(req,outputs["impact"],outputs["architecture"])
            if node=="developer":
                # Targeted migration slice only. No broad unreviewed Java generation.
                req["constraints"]=list(req.get("constraints",[]))+[
                    "Create only "+MIGRATION,
                    "Use ALTER TABLE url_mapping ADD COLUMN expires_at TIMESTAMPTZ;",
                    "Do not modify any existing files",
                ]
                result=agents.developer(req,outputs["plan"],outputs["architecture"],inventory)
                validate_migration(result)
                return result

        if node=="report":
            return {"result":"Analysis approved; no candidate generated or executed",
                    "plan_sha256":digest(outputs["plan"])}
        if node=="apply":
            expected=validate_migration(outputs["developer"])
            candidate=self._candidate(run)
            if candidate.exists():
                raise WorkflowError("Candidate path already exists; do not overwrite")
            candidate.parent.mkdir(parents=True,exist_ok=True)
            checked(["git","worktree","add","--detach",str(candidate),ctx["base_commit"]],self._root(run),timeout=60)
            path=candidate/SERVICE/MIGRATION
            if not path.parent.is_dir() or path.exists() or path.is_symlink():
                raise WorkflowError("Migration directory missing or V2 already exists")
            if any(p.is_symlink() for p in path.parents if p!=candidate and candidate in p.parents):
                raise WorkflowError("Refusing symlinked migration directory")
            with path.open("x",encoding="utf-8") as handle:
                handle.write(expected["content"])
            self._verify_candidate(run,outputs)
            return {"worktree":str(candidate),"base_commit":ctx["base_commit"],"candidate_sha256":expected["sha256"],
                    "diff":"".join(difflib.unified_diff([],expected["content"].splitlines(keepends=True),
                                     fromfile="/dev/null",tofile=f"b/{SERVICE}/{MIGRATION}"))}
        if node in {"build","test","security","documentation","join","finalize"}:
            candidate,expected=self._verify_candidate(run,outputs)
            if node in {"build","test"}:
                # Existing committed Java project, only safe additive SQL changed.
                gradle_task="compileJava" if node=="build" else "test"
                result=checked(["./gradlew","--no-daemon","--console=plain","--no-build-cache","--rerun-tasks",gradle_task],candidate/SERVICE)
                self._verify_candidate(run,outputs)
                evidence = {}
                if node == "test":
                    suites = []
                    for report in sorted((candidate/SERVICE/"build/test-results/test").glob("TEST-*.xml")):
                        suite = ElementTree.parse(report).getroot()
                        suites.append({"name":suite.attrib.get("name",""),
                            **{k:int(suite.attrib.get(k,0)) for k in ("tests","failures","errors","skipped")}})
                    totals={k:sum(s[k] for s in suites) for k in ("tests","failures","errors","skipped")}
                    if not totals["tests"] or any(totals[k] for k in ("failures","errors","skipped")) or not any(
                        s["name"].endswith("UrlApiIntegrationTest") and s["tests"]>0 for s in suites):
                        raise WorkflowError("Required passing integration test XML evidence missing")
                    evidence={"test_totals":totals,"suites":suites}
                return {**result,**evidence,"candidate_sha256":expected["sha256"],
                        "note":"Actual Gradle exit status; test report files remain in worktree"}
            if node=="security":
                return {"candidate_sha256":expected["sha256"],"passed":True,
                        "checks":["Exact additive SQL allowlist","One approved new file only","Baseline commit unchanged",
                                  "No existing migration, Java, deployment or credential changes"],
                        "limitation":"Scoped change control only; not a comprehensive vulnerability scan"}
            if node=="documentation":
                return {"candidate_sha256":expected["sha256"],"change":"Add nullable expires_at field to url_mapping",
                        "rollback":"Restore approved source worktree only; test database is disposable",
                        "limitation":"Full expiry behavior is not implemented in this migration slice."}
            if node=="join":
                for name in ("build","test","security","documentation"):
                    if outputs[name].get("candidate_sha256")!=expected["sha256"]:
                        raise WorkflowError("Evidence belongs to different candidate")
                if outputs["build"]["exit_code"]!=0 or outputs["test"]["exit_code"]!=0 or not outputs["security"]["passed"]:
                    raise WorkflowError("Validation gate failed")
                return {"candidate_sha256":expected["sha256"],"evidence_digests":{n:digest(outputs[n]) for n in
                        ("build","test","security","documentation")}}
            return {"status":"REVIEWABLE_MIGRATION_CANDIDATE","candidate_sha256":expected["sha256"],
                    "worktree":str(candidate),"base_commit":ctx["base_commit"],
                    "provider":ctx["provider"],"note":"Local review candidate only, no push, merge or production deployment. Full expiration behavior is not implemented."}
        raise WorkflowError(f"Unknown operation: {node}")

    def rollback(self,run,tasks):
        candidate=self._candidate(run)
        if not candidate.exists():
            return {"restored":False,"note":"No candidate worktree exists"}
        proposal=tasks.get("developer",{}).get("output")
        expected=validate_migration(proposal)
        if candidate.is_symlink() or Path(git(candidate,"rev-parse","--show-toplevel")).resolve()!=candidate.resolve():
            raise WorkflowError("Refusing rollback outside owned worktree")
        if git(candidate,"rev-parse","HEAD")!=run["context"]["base_commit"]:
            raise WorkflowError("Candidate baseline changed; manual review required")
        path=candidate/SERVICE/MIGRATION
        status=git(candidate,"status","--porcelain","--untracked-files=all")
        if not path.exists() and not path.is_symlink() and not status:
            return {"restored":True,"worktree":str(candidate),"note":"Candidate already clean"}
        if path.is_symlink() or not path.is_file() or any(p.is_symlink() for p in path.parents if p!=candidate and candidate in p.parents) or sha(path.read_text())!=expected["sha256"] or status!=f"?? {SERVICE}/{MIGRATION}":
            raise WorkflowError("Candidate contains unexpected changes; no automatic deletion")
        path.unlink()
        if git(candidate,"status","--porcelain","--untracked-files=all"):
            raise WorkflowError("Rollback did not restore clean candidate")
        return {"restored":True,"worktree":str(candidate),"removed":MIGRATION,
                "note":"Only the approved new migration was removed; original repository untouched"}
