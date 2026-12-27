# Agentic URL Shortener — Phase 2 (Java baseline)

This is the reference greenfield application for the interview prototype. It is a human-reviewed AI-assisted starter, not evidence of an autonomous agentic execution. The orchestrator will be implemented in later phases.

## Prerequisites (Mac / IntelliJ)
- IntelliJ IDEA, Java 21 JDK, Gradle 8.14.3 (or a compatible 8.x version), Docker Desktop, Git.
- Use Gradle with Groovy DSL. The Phase 1 document originally proposed Maven; this baseline supersedes that build-tool decision.
- Gradle is not installed in the authoring environment; a wrapper JAR is not bundled. Install Gradle 8.14.3 locally (e.g., SDKMAN: `sdk install gradle 8.14.3`, if SDKMAN is already installed), or use an official Gradle distribution, then generate the wrapper. Do not commit unknown downloaded wrapper binaries.

## 1. Open in IntelliJ
Extract the ZIP, open the `url-shortener-service` directory as a Gradle project (settings.gradle/build.gradle). Select JDK 21 as Project SDK and Gradle JVM. On first import Gradle resolves dependencies from Maven Central/Gradle Plugin Portal. From the service directory run:
```sh
gradle wrapper --gradle-version 8.14.3
./gradlew --version
./gradlew test --tests '*UnitTest'
```
The integration tests require running Docker Desktop. Run `./gradlew clean test` when Docker is ready; they provision an independent PostgreSQL container. Review build/reports/tests/test/index.html. A dependency-download error is an environment failure, not a passing validation.

## 2. Start the local database and API
In a shell at the repository root, generate private local credentials:
```sh
export DB_PASSWORD="$(openssl rand -hex 24)"
export ADMIN_TOKEN="$(openssl rand -hex 32)"
docker compose up -d --wait postgres
cd url-shortener-service
./gradlew bootRun
```
Keep these environment variables in the current shell. For IntelliJ Run/Debug instead, copy the values privately into the local run configuration environment (do not share or commit them); launch ShortenerApplication. The database uses localhost:5432 and the API binds to loopback on port 8080 by default. If reusing an existing PostgreSQL volume, use its existing password; changing the environment variable does not rotate the database password.

In a second terminal use the same ADMIN_TOKEN value (set it privately):
```sh
curl -i http://localhost:8080/actuator/health
curl -i -X POST http://localhost:8080/api/v1/urls \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"originalUrl":"https://example.com/article"}'
# Replace CODE with the generated code:
curl -i http://localhost:8080/CODE
curl -i -H "Authorization: Bearer $ADMIN_TOKEN" http://localhost:8080/api/v1/urls/CODE/analytics
curl -i -X DELETE -H "Authorization: Bearer $ADMIN_TOKEN" http://localhost:8080/api/v1/urls/CODE
curl -i http://localhost:8080/CODE
```
Expected: 200 health; 201 create; 302 redirect; analytics count 1; 204 deactivate; 410 subsequent redirect. No credential on the public redirect. A valid code that does not exist returns 404. A management request without token returns 401. Invalid URL returns 400.

## 3. Architecture and trade-offs
- Controller -> service -> Spring Data repository -> PostgreSQL; Flyway owns schema changes.
- PostgreSQL unique constraint with INSERT ON CONFLICT prevents duplicates without leaving a failed transaction; initial attempt + 3 retries.
- Pessimistic row lock serializes redirects and deactivation for a given URL and preserves click counts. Click counts represent successful server-side redirect decisions, not confirmed visits. This is a pragmatic local design; high-volume deployments need a different analytics strategy.
- Validate URI, restrict HTTP/HTTPS, reject userinfo and malformed input. No server-side URL fetching. URL shorteners can still facilitate phishing: production requires abuse detection and stronger creation controls.
- Stateless shared bearer token for demo management only. Production needs TLS, per-user authentication/authorization, rotation and abuse controls. HTTP-only loopback is for development.
- No expiration field in V1, intentionally reserved for the genuine brownfield scenario.
- Testcontainers integration tests require Docker and image/dependency access. No claim of production deployment or full validation.

## 4. Establish Git baseline after tests pass
In the repository root:
```sh
git init
git add .
git diff --cached --stat
git commit -m "feat: establish tested URL shortener greenfield baseline"
```
Review that no credentials or confidential information are staged before committing. This reference implementation is not itself the live autonomous greenfield demo; later phases must demonstrate actual orchestrated generation/patching in an isolated worktree.

Stop app with Ctrl+C, then from repository root run `docker compose down`. This preserves the DB volume. Never delete a volume unless you explicitly want to erase its contents.

## 5. Phase 2 validation status
See docs/PHASE_2_VALIDATION.md for actual local validation and remaining checks. Begin Phase 3 only after running Gradle tests locally and recording any failures.
