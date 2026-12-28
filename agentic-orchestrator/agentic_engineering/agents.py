"""Individual agent responsibilities and typed output gates."""
from . import contracts as c

class Agents:
    def __init__(self, model):
        self.model = model

    def requirements(self, requirement_text):
        return c.requirement(self.model.generate("requirements",
            'Return status ("READY" or "NEEDS_CLARIFICATION"), summary, acceptance_criteria, questions, assumptions, constraints. '
            'All except status and summary are arrays of strings. Ask questions for security, availability or behavioral ambiguity; '
            'never invent approval. READY requires measurable criteria and no unresolved questions.',
            {"requirement": requirement_text}))

    def impact(self, requirement, inventory):
        if not inventory:
            return c.impact({
                "summary": "Greenfield project. No existing source files.",
                "impacted_files": [],
                "data_flow": ["Architecture agent will design the flow."],
                "risks": ["New components require validation."]
            }, set())

        return c.impact(self.model.generate(
            "impact",
            "Return summary, impacted_files, data_flow and risks. "
            "Use only exact existing paths from the inventory. "
            "Never invent file paths.",
            {"requirement": requirement, "inventory": inventory}
        ), {f["path"] for f in inventory})

    def architecture(self, requirement, impact):
        return c.architecture(self.model.generate("architecture",
            'Return components, api_changes, data_changes, decisions, risks (all arrays of strings). '
            'Use Java 25 / Spring Boot 4 / Gradle / PostgreSQL. Be explicit about security and rollback tradeoffs.',
            {"requirement": requirement, "impact": impact}))

    def plan(self, requirement, impact, architecture):
        proposed = self.model.generate(
            "plan",
            "Return rationale and tasks with id, stage, description, "
            "depends_on and exit_gate. Include implementation, build, "
            "testing, security, documentation and release_review. "
            "Release review must depend on every required task.",
            {
                "requirement": requirement,
                "impact": impact,
                "architecture": architecture
            }
        )

        try:
            return c.plan(proposed)

        except c.ContractError as exc:
            if str(exc) not in (
                "Release review must depend transitively on all tasks",
                "Build must follow implementation; validation must follow build"
            ):
                raise

            tasks = proposed["tasks"]
            additions = []

            implementation = [
                t["id"] for t in tasks
                if t["stage"] == "implementation"
            ]

            builds = [
                t["id"] for t in tasks
                if t["stage"] == "build"
            ]

            for task in tasks:
                required = []

                if task["stage"] == "build":
                    required = implementation

                elif task["stage"] in (
                    "testing", "security", "documentation"
                ):
                    required = builds

                elif task["stage"] == "release_review":
                    required = [
                        t["id"] for t in tasks
                        if t["id"] != task["id"]
                    ]

                for dependency in required:
                    if dependency not in task["depends_on"]:
                        task["depends_on"].append(dependency)
                        additions.append(
                            f"{dependency} -> {task['id']}"
                        )

            proposed["rationale"] += (
                "\\nMandatory governance dependencies added: "
                + ", ".join(additions)
            )

            return c.plan(proposed)

    def developer(self, requirement, plan, architecture, inventory):
        proposed = c.draft(self.model.generate("developer",
            'Return summary, changes array, risks array, suggested_tests array. Each change has path, operation ("create" or "update"), '
            'rationale, and content (complete replacement file text, not a patch fragment). Scope paths to Java main/test source '
            'or Flyway SQL migrations. Preserve Java 25 and Spring Boot 4 compatibility. Do not propose changes to secrets, '
            'build tools, agent governance, Git, or deployment. Do not claim that code compiles.',
            {"requirement": requirement, "plan": plan, "architecture": architecture, "inventory": inventory}))
        known = {file["path"] for file in inventory}
        for change in proposed["changes"]:
            exists = change["path"] in known
            if (change["operation"] == "create" and exists) or (change["operation"] == "update" and not exists):
                raise c.ContractError("Proposed operation conflicts with source inventory")
        return proposed
