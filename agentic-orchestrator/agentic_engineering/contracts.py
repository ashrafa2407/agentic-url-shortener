"""Validate untrusted model responses before passing them to other agents."""
from pathlib import PurePosixPath
from functools import lru_cache
import re

class ContractError(ValueError):
    pass

def obj(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ContractError(f"Expected object fields: {', '.join(keys)}")
    return value

def text(value, label, max_length=12000):
    if not isinstance(value, str) or not value.strip() or len(value) > max_length:
        raise ContractError(f"Invalid {label}")
    return value

def texts(value, label, minimum=0):
    if not isinstance(value, list) or not minimum <= len(value) <= 30:
        raise ContractError(f"Invalid {label}")
    for item in value:
        text(item, label, 2000)
    return value

def requirement(value):
    value = obj(value, ("status", "summary", "acceptance_criteria", "questions", "assumptions", "constraints"))
    if value["status"] not in ("READY", "NEEDS_CLARIFICATION"):
        raise ContractError("Unknown requirement status")
    text(value["summary"], "summary")
    for key in ("acceptance_criteria", "questions", "assumptions", "constraints"):
        texts(value[key], key)
    if value["status"] == "READY" and (not value["acceptance_criteria"] or value["questions"]):
        raise ContractError("Ready requirement needs criteria and no unresolved questions")
    if value["status"] == "NEEDS_CLARIFICATION" and not value["questions"]:
        raise ContractError("Clarification must have questions")
    return value

def impact(value, known_paths):
    value = obj(value, ("summary", "impacted_files", "data_flow", "risks"))
    text(value["summary"], "summary")
    texts(value["impacted_files"], "impacted_files")
    if not set(value["impacted_files"]).issubset(known_paths):
        raise ContractError("Impact report invented an existing file")
    texts(value["data_flow"], "data_flow", 1)
    texts(value["risks"], "risks")
    return value

def architecture(value):
    value = obj(value, ("components", "api_changes", "data_changes", "decisions", "risks"))
    for key in value:
        texts(value[key], key, 1 if key in ("components", "decisions") else 0)
    return value

STAGES = {"implementation", "build", "testing", "security", "documentation", "release_review"}
def plan(value):
    value = obj(value, ("tasks", "rationale"))
    text(value["rationale"], "rationale")
    tasks = value["tasks"]
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 30:
        raise ContractError("Expected 1 to 30 tasks")
    ids = set()
    by_id = {}
    for task in tasks:
        obj(task, ("id", "stage", "description", "depends_on", "exit_gate"))
        ident = text(task["id"], "id", 64)
        if not re.fullmatch(r"[A-Za-z0-9_-]+", ident) or ident in ids:
            raise ContractError("Task IDs must be unique and alphanumeric")
        ids.add(ident)
        by_id[ident] = task
        if task["stage"] not in STAGES:
            raise ContractError("Unknown stage")
        text(task["description"], "description")
        text(task["exit_gate"], "exit_gate")
        dependencies = texts(task["depends_on"], "depends_on")
        if len(set(dependencies)) != len(dependencies):
            raise ContractError("Duplicate dependency")
    for task in tasks:
        if not set(task["depends_on"]).issubset(ids):
            raise ContractError("Unknown task dependency")
    visiting, finished = set(), set()
    def visit(ident):
        if ident in visiting:
            raise ContractError("Dependency cycle")
        if ident in finished:
            return
        visiting.add(ident)
        for dep in by_id[ident]["depends_on"]:
            visit(dep)
        visiting.remove(ident)
        finished.add(ident)
    for ident in ids:
        visit(ident)
    if {t["stage"] for t in tasks} != STAGES:
        raise ContractError("Plan must include implementation, build, testing, security, documentation and release review")
    @lru_cache(maxsize=None)
    def ancestors(ident):
        result = set()
        for dep in by_id[ident]["depends_on"]:
            result.add(dep)
            result.update(ancestors(dep))
        return frozenset(result)
    # Require implementation -> build -> validation and a release join over every task.
    by_stage = {stage: {t["id"] for t in tasks if t["stage"] == stage} for stage in STAGES}
    releases = by_stage["release_review"]
    if len(releases) != 1:
        raise ContractError("Exactly one final release review required")
    release_id = next(iter(releases))
    if ancestors(release_id) != ids - {release_id}:
        raise ContractError("Release review must depend transitively on all tasks")
    for stage in ("build", "testing", "security", "documentation"):
        required = by_stage["implementation"] if stage == "build" else by_stage["build"]
        for ident in by_stage[stage]:
            if not required.issubset(ancestors(ident)):
                raise ContractError("Build must follow implementation; validation must follow build")
    return value

def allowed_path(path):
    if not isinstance(path, str) or len(path) > 240 or "\\" in path:
        return False
    p = PurePosixPath(path)
    if p.is_absolute() or ".." in p.parts or p.as_posix() != path:
        return False
    allowed = (
        ("src/main/java/", ".java"), ("src/test/java/", ".java"),
        ("src/main/resources/db/migration/", ".sql"),
    )
    return any(path.startswith(prefix) and p.suffix == suffix for prefix, suffix in allowed)

def draft(value):
    value = obj(value, ("summary", "changes", "risks", "suggested_tests"))
    text(value["summary"], "summary")
    texts(value["risks"], "risks")
    texts(value["suggested_tests"], "suggested_tests", 1)
    changes = value["changes"]
    if not isinstance(changes, list) or not 1 <= len(changes) <= 12:
        raise ContractError("Expected 1 to 12 proposed changes")
    seen = set()
    for change in changes:
        obj(change, ("path", "operation", "rationale", "content"))
        if not allowed_path(change["path"]) or change["path"] in seen:
            raise ContractError("Unsafe or duplicate proposed path")
        seen.add(change["path"])
        if change["operation"] not in ("create", "update"):
            raise ContractError("Only create/update proposals are allowed")
        text(change["rationale"], "rationale")
        text(change["content"], "content", 24000)
    return value
