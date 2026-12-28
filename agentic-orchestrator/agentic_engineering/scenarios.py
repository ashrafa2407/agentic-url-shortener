"""Synthetic scenarios and explicit fixture data for deterministic tests only."""
SCENARIOS = {
    "greenfield": "Build a URL shortener with authenticated URL creation, public HTTP 302 redirects, unique eight-character Base62 codes, aggregate successful redirect counts, and health monitoring.",
    "brownfield": "Add optional expiresAt (UTC timestamp) to our existing URL shortener. When now >= expiresAt, redirect returns 410 without incrementing clicks. Preserve behavior of URLs without expiry.",
    "ambiguous": "Make the URL shortener more secure and reliable.",
}

def fixtures(scenario, inventory):
    if scenario == "ambiguous":
        return {"requirements": {"status": "NEEDS_CLARIFICATION", "summary": SCENARIOS[scenario],
            "acceptance_criteria": [], "questions": ["Which endpoints need rate limiting?", "What availability and failure behavior are required?"],
            "assumptions": [], "constraints": ["No production deployment"]}}
    brown = scenario == "brownfield"
    criteria = (["Optional UTC expiration; 410 at or after expiry without click increment", "Non-expiring URLs retain current behavior", "Regression and boundary tests pass"]
                if brown else ["Authenticated creation returns 201 with an 8-character unique code", "Public redirects return 302 and atomically count clicks", "Unknown codes return 404 and invalid URLs return 400"])
    impact_names = ("UrlMapping.java", "UrlService.java", "UrlDtos.java", "UrlApiIntegrationTest.java", "UrlRepository.java")
    impacted = [f["path"] for f in inventory if f["path"].endswith(impact_names)]
    tasks = [
        {"id":"implement","stage":"implementation","description":"Propose scoped application code and tests","depends_on":[],"exit_gate":"Reviewable source change"},
        {"id":"build","stage":"build","description":"Compile Java with Gradle","depends_on":["implement"],"exit_gate":"Actual successful compile exit code"},
        {"id":"test","stage":"testing","description":"Run unit and integration tests","depends_on":["build"],"exit_gate":"Actual passing test report"},
        {"id":"security","stage":"security","description":"Validate security and policy constraints","depends_on":["build"],"exit_gate":"Recorded review and required checks"},
        {"id":"docs","stage":"documentation","description":"Generate API and engineering documentation","depends_on":["build"],"exit_gate":"Docs linked to candidate revision"},
        {"id":"release","stage":"release_review","description":"Review evidence and proposed changes","depends_on":["test","security","docs"],"exit_gate":"All gates pass and human approval recorded"}
    ]
    return {
        "requirements": {"status":"READY","summary":SCENARIOS[scenario],"acceptance_criteria":criteria,
                        "questions":[],"assumptions":["Local prototype only"],"constraints":["No production deployment or unapproved credential access"]},
        "impact": {"summary":"Fixture impact example; actual analysis requires a model", "impacted_files": impacted if brown else [],
                   "data_flow":["Controller -> service -> repository -> PostgreSQL"],"risks":["Preserve existing redirect semantics"]},
        "architecture": {"components":["Spring MVC controller","Transactional service","JPA repository","PostgreSQL"],
                         "api_changes":["Optional expiresAt field and expired 410 response"] if brown else ["Creation and redirect endpoints"],
                         "data_changes":["Nullable expires_at migration"] if brown else ["URL mapping table with unique short_code"],
                         "decisions":["Use controlled, versioned database migrations"],"risks":["Prevent lost updates and validate boundary cases"]},
        "plan": {"tasks":tasks,"rationale":"Fixture graph with parallel validation and synchronization; not executed"},
    }
