"""Bounded final assessment scenarios. Model output cannot select paths or commands.

A pinned, reviewed reference change set accompanies one actual model-proposed file.
Only that one file is attributable to the runtime LLM. No unrestricted Java executes.
"""
from __future__ import annotations
import difflib
import hashlib
import json
import re
from pathlib import Path
from xml.etree import ElementTree
from . import contracts as c
from .model import FixtureModel, OllamaModel
from .operations import Operations, SERVICE, MIGRATION, V1, checked, git, validate_migration
from .workflow import WorkflowError, digest

FEATURE_MODES = {"expiry", "greenfield_feature"}
ASSETS = Path(__file__).resolve().parent / "feature_assets"
JAVA = "src/main/java/com/example/shortener/"
VALIDATOR = JAVA + "service/UrlValidator.java"
DTO = JAVA + "api/UrlDtos.java"
CONTROLLER = JAVA + "api/UrlValidationController.java"
GREENFIELD_REQUIREMENT = (
    "Build a new independent authenticated POST /api/v1/urls/validate feature. "
    "Accept JSON originalUrl using existing CreateRequest validation; return HTTP 200 with normalizedUrl "
    "using UrlValidator.normalize. Reject invalid URLs with HTTP 400 and requests without bearer token "
    "with HTTP 401. Never create a mapping or change database, authentication, or existing API behavior. "
    "Java 25 Spring Boot 4 Gradle. Create UrlValidationController and add integration regression coverage."
)
EXPIRY_REQUIREMENT = (
    "Enhance existing URL shortening with optional expiresAt UTC instant. Add nullable PostgreSQL "
    "TIMESTAMPTZ expires_at to url_mapping using new V2 Flyway ALTER TABLE; preserve V1. "
    "Omitted expiry keeps existing behavior. Accept past timestamps (immediately expired), store microseconds; UTC years 1 through 9999. "
    "At or after expiry return 410 EXPIRED_URL without incrementing clicks; inactive retains INACTIVE_URL; "
    "management get/analytics/delete remain accessible. Use row lock and UTC clock. Preserve auth and routes. "
    "Add deterministic boundary, invalid timestamp, past/future expiry and regression tests. "
    "Java 25 Spring Boot 4 Gradle PostgreSQL 16; no deployment."
)
AMBIGUOUS_REQUIREMENT = "Make URL creation safer. The required validation, API and failure behavior are unspecified."
# A human must explicitly select the supported scope before this ambiguous workflow can execute.
GREENFIELD_CLARIFICATION = "Use authenticated POST /api/v1/urls/validate; return normalizedUrl with 200, invalid URL with 400, missing token with 401; no persistence or authentication changes."
BASE_TESTS = {
    "com.example.shortener.UrlApiIntegrationTest": {"fullLifecycle","protectsManagementAndRejectsInvalidUrls","concurrentRedirectsDoNotLoseClicks"},
    "com.example.shortener.UrlServiceUnitTest": {"returns503WhenAllAllocationsCollide","rejectsInvalidUrlBeforeDatabaseAccess","unknownCodeReturns404"},
    "com.example.shortener.UrlValidationUnitTest": {"allowsHttpAndHttps","rejectsMalformedAndUnsafeSchemes","generatesEightBase62Characters"},
}

def sha_bytes(value):
    return hashlib.sha256(value).hexdigest()

def tokens(java):
    # Compare complete lexical tokens, including string literal contents. Whitespace
    # between tokens is harmless; comments, alternate code, extra imports are rejected.
    return re.findall(r'"(?:\\.|[^"\\])*"|[A-Za-z_$][A-Za-z0-9_$]*|[0-9]+|\S', java)

def load_policy(mode):
    if mode not in FEATURE_MODES:
        raise WorkflowError("Unknown feature policy")
    folder = ASSETS / mode
    policy = json.loads((folder/"manifest.json").read_text(encoding="utf-8"))
    if policy["mode"] != mode:
        raise WorkflowError("Feature policy mode mismatch")
    seen=set()
    for item in policy["changes"]:
        path=item["path"]
        if not c.allowed_path(path) or path in seen:
            raise WorkflowError("Invalid feature policy path")
        seen.add(path)
        if sha_bytes((folder/path).read_bytes()) != item["reference_sha256"]:
            raise WorkflowError("Reference asset digest mismatch")
    if sum(item["origin"]=="model" for item in policy["changes"]) != 1:
        raise WorkflowError("Expected one model-scoped file")
    return policy

def policy_digest(mode):
    return digest(load_policy(mode))

def planned_paths(path, policy):
    for item in policy["changes"]:
        yield item, path / SERVICE / item["path"]

def check_path(path, root):
    if path.is_symlink() or any(p.is_symlink() for p in path.parents if root in p.parents):
        raise WorkflowError("Refusing symlinked candidate path")
    if not path.resolve().is_relative_to(root.resolve()):
        raise WorkflowError("Candidate path escaped scope")

def check_base(root, policy):
    for item,path in planned_paths(root,policy):
        check_path(path,root)
        if item["operation"]=="create":
            if path.exists():
                raise WorkflowError("New feature file already exists: "+item["path"])
        elif not path.is_file() or sha_bytes(path.read_bytes())!=item["base_sha256"]:
            raise WorkflowError("Baseline differs from pinned reference: "+item["path"])

def _status(root):
    # Do not strip the leading space from the first ' M' Git status entry.
    result=checked(["git","status","--porcelain=v1","--untracked-files=all"],root,60)
    if result["log_truncated"]:
        raise WorkflowError("Git status exceeded evidence limit")
    return set(result["output_tail"].splitlines())

def validate_model(mode, proposal):
    c.draft(proposal)
    policy=load_policy(mode)
    model_item=next(item for item in policy["changes"] if item["origin"]=="model")
    if len(proposal["changes"])!=1:
        raise WorkflowError("Runtime developer may propose exactly one scoped file")
    change=proposal["changes"][0]
    if change["path"]!=model_item["path"] or change["operation"]!="create":
        raise WorkflowError("Runtime developer proposed unapproved path or operation")
    if mode=="expiry":
        validate_migration(proposal)
    else:
        reference=(ASSETS/mode/model_item["path"]).read_text(encoding="utf-8")
        if tokens(change["content"])!=tokens(reference):
            raise WorkflowError("Controller must match the approved template tokens; only whitespace may differ")
    return change

def compose_candidate(mode, proposal, provider):
    model_change=validate_model(mode,proposal)
    policy=load_policy(mode)
    changes=[]
    origins={}
    for item in policy["changes"]:
        path=item["path"]
        if item["origin"]=="model":
            changes.append(model_change)
            origins[path]="live_model" if provider=="ollama" else "fixture_simulation"
        else:
            changes.append({"path":path,"operation":item["operation"],
                "rationale":"Pinned AI-assisted reference implementation; human review required",
                "content":(ASSETS/mode/path).read_text(encoding="utf-8")})
            origins[path]="reviewed_reference"
    return {"summary":proposal["summary"],"changes":changes,"risks":proposal["risks"],
            "suggested_tests":proposal["suggested_tests"],"origins":origins,
            "policy_digest":digest(policy),
            "note":"Only the runtime developer file is generated by the selected model; the other files are pinned reference code and tests."}

def validate_candidate(mode, output, required_policy, provider=None):
    policy=load_policy(mode)
    if digest(policy)!=required_policy or output.get("policy_digest")!=required_policy:
        raise WorkflowError("Feature policy changed since run creation")
    draft={k:output[k] for k in ("summary","changes","risks","suggested_tests")}
    c.draft(draft)
    changes={change["path"]:change for change in output["changes"]}
    if set(changes)!={item["path"] for item in policy["changes"]}:
        raise WorkflowError("Candidate file set differs from policy")
    origins=output.get("origins",{})
    expected={}
    for item in policy["changes"]:
        path=item["path"]
        change=changes[path]
        if change["operation"]!=item["operation"]:
            raise WorkflowError("Candidate operation differs from policy")
        if item["origin"]=="model":
            validate_model(mode,{**draft,"changes":[change]})
            allowed={"live_model","fixture_simulation"} if provider is None else {
                "live_model" if provider=="ollama" else "fixture_simulation"}
            if origins.get(path) not in allowed:
                raise WorkflowError("Missing or inconsistent model provenance")
        elif (origins.get(path)!="reviewed_reference" or
              sha_bytes(change["content"].encode())!=item["reference_sha256"]):
            raise WorkflowError("Reference candidate was changed")
        expected[path]={**item,"content":change["content"],"sha256":sha_bytes(change["content"].encode())}
    return expected

def report_evidence(candidate, policy):
    actual={}
    suites=[]
    for file in sorted((candidate/SERVICE/"build/test-results/test").glob("TEST-*.xml")):
        suite=ElementTree.parse(file).getroot()
        name=suite.attrib.get("name","")
        suites.append({"name":name,**{k:int(suite.attrib.get(k,0)) for k in ("tests","failures","errors","skipped")}})
        actual.setdefault(name,set()).update(case.attrib.get("name","").split("(")[0] for case in suite.findall("testcase"))
    totals={k:sum(s[k] for s in suites) for k in ("tests","failures","errors","skipped")}
    required={k:set(v) for k,v in BASE_TESTS.items()}
    for name,methods in policy["required_tests"].items():
        required.setdefault(name,set()).update(methods)
    if (not totals["tests"] or any(totals[k] for k in ("failures","errors","skipped"))
            or any(not methods.issubset(actual.get(name,set())) for name,methods in required.items())):
        raise WorkflowError("Missing required passing regression and feature test evidence")
    return {"test_totals":totals,"suites":suites,"required_test_methods_verified":sum(map(len,required.values()))}

class FeatureOperations(Operations):
    def _policy(self,run):
        ctx=run["context"]
        policy=load_policy(ctx["mode"])
        if digest(policy)!=ctx.get("policy_digest"):
            raise WorkflowError("Feature policy changed; start a new run")
        return policy

    def _scoped_inventory(self,run):
        inventory=self._baseline_inventory(run,scope=False)
        policy=self._policy(run)
        check_base(self._root(run),policy)
        # Keep prompts small on an 8 GB Mac. Existing path list is grounded, with
        # content only for the small developer target references.
        snippets={V1} if run["context"]["mode"]=="expiry" else {VALIDATOR,DTO}
        return [{k:v for k,v in item.items() if k!="content" or item["path"] in snippets}
                for item in inventory]

    def _feature_agents(self,run,inventory):
        from .agents import Agents
        from .scenarios import fixtures
        ctx=run["context"]; mode=ctx["mode"]
        if ctx["provider"]=="ollama":
            return Agents(OllamaModel(ctx["model"]))
        requirement=EXPIRY_REQUIREMENT if mode=="expiry" else GREENFIELD_REQUIREMENT
        responses=fixtures("brownfield" if mode=="expiry" else "greenfield",inventory)
        responses["requirements"]={"status":"READY","summary":requirement,
            "acceptance_criteria":[requirement,"Required regression and feature tests pass"],
            "questions":[],"assumptions":[],"constraints":["Exact approved file set only"]}
        refs={item["path"] for item in self._policy(run)["changes"] if item["operation"]=="update"}
        responses["impact"]={"summary":"Fixture impact over actual existing paths",
            "impacted_files":[item["path"] for item in inventory if item["path"] in refs],
            "data_flow":["Authenticated API -> validation/service -> repository when applicable"],
            "risks":["Preserve existing endpoints and data semantics"]}
        responses["architecture"]={"components":["Spring MVC","URL service","PostgreSQL"],
            "api_changes":[requirement],"data_changes":["New nullable expires_at"] if mode=="expiry" else [],
            "decisions":["Preserve authentication","Bound executable changes to reviewed feature policy"],"risks":[]}
        responses["plan"]["tasks"][0]["description"]=requirement
        responses["plan"]["tasks"][0]["exit_gate"]="Approved feature file set matching policy"
        item=next(item for item in self._policy(run)["changes"] if item["origin"]=="model")
        responses["developer"]={"summary":"Fixture simulated developer proposal",
            "changes":[{"path":item["path"],"operation":"create","rationale":"Scoped feature file",
                        "content":(ASSETS/mode/item["path"]).read_text(encoding="utf-8")}],
            "risks":[],"suggested_tests":["Run feature and baseline regression integration tests"]}
        return Agents(FixtureModel(responses))

    def _developer(self,run,agents,outputs,inventory,last_error):
        mode=run["context"]["mode"]
        item=next(item for item in self._policy(run)["changes"] if item["origin"]=="model")
        path=item["path"]
        reference=(ASSETS/mode/path).read_text(encoding="utf-8")
        if mode=="expiry":
            task="Return exactly one create change at "+path+". Its content must be the single statement ALTER TABLE url_mapping ADD COLUMN expires_at TIMESTAMPTZ; ."
            context=[f for f in inventory if f["path"]==V1]
            extra={}
        else:
            # The code completion is genuinely model-produced, but must be
            # semantically and lexically equivalent to the approved reference.
            skeleton=reference.replace("return new ValidationResponse(UrlValidator.normalize(request.originalUrl()));",
                                       "/* COMPLETE THIS RETURN STATEMENT */")
            task=("Complete the supplied exact Java controller skeleton; replace ONLY the comment with "
                  "return new ValidationResponse(UrlValidator.normalize(request.originalUrl()));. "
                  "Do not change any other token, imports, annotation, method or add comments. "
                  "Return the entire file as one create change at "+path+".")
            context=[f for f in inventory if f["path"] in {VALIDATOR,DTO}]
            extra={"controller_skeleton":skeleton}
        proposal=agents.model.generate("developer",task+" Return standard developer JSON. No other files.",
            {"requirement":outputs["requirements"]["summary"],"inventory":context,"allowed_paths":[path],
             "retry_feedback":last_error or "",**extra})
        return compose_candidate(mode,proposal,run["context"]["provider"])

    def _expected(self,run,outputs):
        ctx=run["context"]
        return validate_candidate(ctx["mode"],outputs["developer"],ctx["policy_digest"],ctx["provider"])

    def _owned_candidate(self,run):
        candidate=self._candidate(run)
        if not candidate.is_dir() or candidate.is_symlink():
            raise WorkflowError("Owned worktree missing")
        if Path(git(candidate,"rev-parse","--show-toplevel")).resolve()!=candidate.resolve():
            raise WorkflowError("Candidate is not its own Git worktree")
        if git(candidate,"rev-parse","HEAD")!=run["context"]["base_commit"]:
            raise WorkflowError("Candidate baseline changed")
        return candidate

    def _expected_status(self,expected):
        return {("?? " if item["operation"]=="create" else " M ")+SERVICE+"/"+path
                for path,item in expected.items()}

    def _verify_feature(self,run,outputs):
        candidate=self._owned_candidate(run)
        expected=self._expected(run,outputs)
        if _status(candidate)!=self._expected_status(expected):
            raise WorkflowError("Unexpected candidate changes")
        for path,item in expected.items():
            file=candidate/SERVICE/path
            check_path(file,candidate)
            if not file.is_file() or sha_bytes(file.read_bytes())!=item["sha256"]:
                raise WorkflowError("Candidate hash differs from approved file: "+path)
        return candidate,expected,digest({path:item["sha256"] for path,item in expected.items()})

    def perform(self,node,run,outputs,attempt,last_error):
        ctx=run["context"]; mode=ctx["mode"]
        if mode not in FEATURE_MODES:
            return super().perform(node,run,outputs,attempt,last_error)
        if node in {"requirements","impact","architecture","plan","developer"}:
            inventory=self._scoped_inventory(run)
            agents=self._feature_agents(run,inventory)
            req=dict(outputs.get("requirements",{}))
            feedback=(" Correct previously rejected artifact: "+last_error) if last_error else ""
            if feedback:
                req["retry_feedback"]=feedback
            if node=="requirements":
                # Explicit policy for ambiguous scope; no execution before the human
                # has chosen the supported feature. The live LLM still analyzes intent.
                if ctx["scenario"]=="ambiguous" and "\nHuman clarification: " not in ctx["requirement"]:
                    if ctx["provider"]=="ollama":
                        result=agents.requirements(ctx["requirement"]+feedback)
                        if result["status"]=="NEEDS_CLARIFICATION":
                            return result
                    override={"policy_override":"Explicit human scope selection is required.",
                              "model_output_sha256":digest(result),"model_status":result["status"]} if ctx["provider"]=="ollama" else {}
                    return {**override,"status":"NEEDS_CLARIFICATION","summary":AMBIGUOUS_REQUIREMENT,
                            "acceptance_criteria":[],"questions":["Should we add an authenticated validation-only API with no persistence, or change creation/security behavior? Specify HTTP results."],
                            "assumptions":[],"constraints":["No execution before explicit scope selection"]}
                prompt=ctx["requirement"]
                if mode=="greenfield_feature" and ctx["scenario"]=="ambiguous":
                    if not prompt.endswith("\nHuman clarification: "+GREENFIELD_CLARIFICATION):
                        raise WorkflowError("Clarification must explicitly select supported feature scope")
                    prompt=GREENFIELD_REQUIREMENT+" Human clarified: "+GREENFIELD_CLARIFICATION
                return agents.requirements(prompt+feedback)
            if node=="impact": return agents.impact(req,inventory)
            if node=="architecture": return agents.architecture(req,outputs["impact"])
            if node=="plan": return agents.plan(req,outputs["impact"],outputs["architecture"])
            return self._developer(run,agents,outputs,inventory,last_error)
        if node=="apply":
            expected=self._expected(run,outputs)
            candidate=self._candidate(run)
            if candidate.exists():
                raise WorkflowError("Candidate already exists")
            candidate.parent.mkdir(parents=True,exist_ok=True)
            checked(["git","worktree","add","--detach",str(candidate),ctx["base_commit"]],self._root(run),60)
            check_base(candidate,self._policy(run))
            diffs=[]
            for path,item in expected.items():
                file=candidate/SERVICE/path
                check_path(file,candidate)
                previous=file.read_text(encoding="utf-8") if item["operation"]=="update" else ""
                # Direct fixed-path writes inside isolated candidate only.
                file.write_bytes(item["content"].encode())
                diffs.extend(difflib.unified_diff(previous.splitlines(keepends=True),
                    item["content"].splitlines(keepends=True),fromfile="a/"+SERVICE+"/"+path,tofile="b/"+SERVICE+"/"+path))
            _,_,candidate_hash=self._verify_feature(run,outputs)
            return {"worktree":str(candidate),"base_commit":ctx["base_commit"],"candidate_sha256":candidate_hash,
                    "diff":"".join(diffs)}
        candidate,expected,candidate_hash=self._verify_feature(run,outputs)
        if node in {"build","test"}:
            task="compileJava" if node=="build" else "test"
            result=checked(["./gradlew","--no-daemon","--console=plain","--no-build-cache","--rerun-tasks",task],candidate/SERVICE)
            self._verify_feature(run,outputs)
            evidence=report_evidence(candidate,self._policy(run)) if node=="test" else {}
            return {**result,**evidence,"candidate_sha256":candidate_hash}
        if node=="security":
            return {"candidate_sha256":candidate_hash,"passed":True,"checks":["Pinned file set, exact base and content hashes",
                    "One tightly constrained model-generated file","No V1, auth, build or deployment changes",
                    "Unmodified trusted Gradle wrapper"],"limitation":"Change-scope policy, not a comprehensive vulnerability scan or sandbox"}
        if node=="documentation":
            return {"candidate_sha256":candidate_hash,"change":EXPIRY_REQUIREMENT if mode=="expiry" else GREENFIELD_REQUIREMENT,
                    "provenance":outputs["developer"]["origins"],
                    "rollback":"Source worktree only; disposable Testcontainers data; no deployment"}
        if node=="join":
            for name in ("build","test","security","documentation"):
                if outputs[name].get("candidate_sha256")!=candidate_hash:
                    raise WorkflowError("Validation evidence does not match candidate")
            if outputs["build"]["exit_code"] or outputs["test"]["exit_code"] or not outputs["security"]["passed"]:
                raise WorkflowError("Validation gate failed")
            return {"candidate_sha256":candidate_hash,"evidence_digests":{n:digest(outputs[n]) for n in ("build","test","security","documentation")}}
        if node=="finalize":
            return {"status":"REVIEWABLE_FEATURE_CANDIDATE","provider":ctx["provider"],"mode":mode,
                    "worktree":str(candidate),"base_commit":ctx["base_commit"],"candidate_sha256":candidate_hash,
                    "provenance":outputs["developer"]["origins"],"note":"Local candidate not merged or deployed"}
        raise WorkflowError("Unknown feature operation")

    def rollback(self,run,tasks):
        if run["context"]["mode"] not in FEATURE_MODES:
            return super().rollback(run,tasks)
        candidate=self._candidate(run)
        if not candidate.exists():
            return {"restored":False,"note":"No candidate worktree exists"}
        candidate=self._owned_candidate(run)
        expected=self._expected(run,{"developer":tasks["developer"]["output"]})
        actual=_status(candidate)
        if not actual.issubset(self._expected_status(expected)):
            raise WorkflowError("Unexpected changes; rollback blocked")
        changed=[]
        for path,item in expected.items():
            status=("?? " if item["operation"]=="create" else " M ")+SERVICE+"/"+path
            if status not in actual:
                continue
            file=candidate/SERVICE/path
            check_path(file,candidate)
            if not file.is_file() or sha_bytes(file.read_bytes())!=item["sha256"]:
                raise WorkflowError("Unapproved file content; rollback blocked")
            changed.append((path,item))
        # All touched files were verified before deleting or restoring any.
        for path,item in changed:
            if item["operation"]=="create":
                (candidate/SERVICE/path).unlink()
            else:
                git(candidate,"restore","--source=HEAD","--worktree","--",SERVICE+"/"+path)
        if _status(candidate):
            raise WorkflowError("Candidate did not return to clean baseline")
        return {"restored":True,"removed_or_restored":[p for p,_ in changed],
                "note":"Original repository untouched; only approved source changes rolled back"}
