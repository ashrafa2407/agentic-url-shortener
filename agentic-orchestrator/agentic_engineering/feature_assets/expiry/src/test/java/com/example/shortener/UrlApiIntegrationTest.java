package com.example.shortener;

//import com.fasterxml.jackson.databind.ObjectMapper;
import com.example.shortener.api.UrlDtos;
import tools.jackson.databind.json.JsonMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import java.net.URI;
import java.net.http.*;
import java.util.ArrayList;
import java.util.concurrent.CompletableFuture;
import static org.junit.jupiter.api.Assertions.*;

@Testcontainers
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT,
        properties = {"app.admin-token=integration-test-only-token-123456789",
                "spring.datasource.password=unused-test-placeholder"})
class UrlApiIntegrationTest {
    @Container
    @ServiceConnection
    static PostgreSQLContainer postgres =
            new PostgreSQLContainer("postgres:16");
    private static final String TOKEN = "integration-test-only-token-123456789";
    @LocalServerPort int port;
//    @Autowired ObjectMapper json;
@Autowired
JsonMapper json;
    private final HttpClient client = HttpClient.newBuilder().followRedirects(HttpClient.Redirect.NEVER).build();

    private HttpRequest request(String path, String method, String body, boolean auth) {
        var builder = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + path));
        if (auth) builder.header("Authorization", "Bearer " + TOKEN);
        if (body != null) builder.header("Content-Type", "application/json");
        return builder.method(method, body == null ? HttpRequest.BodyPublishers.noBody()
                : HttpRequest.BodyPublishers.ofString(body)).build();
    }
    private HttpResponse<String> send(String path, String method, String body, boolean auth) throws Exception {
        return client.send(request(path, method, body, auth), HttpResponse.BodyHandlers.ofString());
    }
    private String create() throws Exception {
        var response = send("/api/v1/urls", "POST", "{\"originalUrl\":\"https://example.com/article\"}", true);
        assertEquals(201, response.statusCode(), response.body());
       return json.readValue(response.body(), UrlDtos.UrlResponse.class).code();
    }

    @Test void fullLifecycle() throws Exception {
        String code = create();
        assertTrue(code.matches("[a-zA-Z0-9]{8}"));
        var redirect = send("/" + code, "GET", null, false);
        assertEquals(302, redirect.statusCode());
        assertEquals("https://example.com/article", redirect.headers().firstValue("Location").orElseThrow());
        assertEquals(200, send("/api/v1/urls/" + code, "GET", null, true).statusCode());
        var analytics = send("/api/v1/urls/" + code + "/analytics", "GET", null, true);
        assertEquals(200, analytics.statusCode());
        assertEquals(1, json.readValue(analytics.body(), UrlDtos.AnalyticsResponse.class)
                .clickCount());
        assertEquals(204, send("/api/v1/urls/" + code, "DELETE", null, true).statusCode());
        assertEquals(204, send("/api/v1/urls/" + code, "DELETE", null, true).statusCode());
        assertEquals(410, send("/" + code, "GET", null, false).statusCode());
        var after = send("/api/v1/urls/" + code + "/analytics", "GET", null, true);
        assertEquals(1, json.readTree(after.body()).get("clickCount").asLong());
    }

    @Test void protectsManagementAndRejectsInvalidUrls() throws Exception {
        assertEquals(401, send("/api/v1/urls", "POST", "{\"originalUrl\":\"https://example.com\"}", false).statusCode());
        assertEquals(400, send("/api/v1/urls", "POST", "{\"originalUrl\":\"javascript:alert(1)\"}", true).statusCode());
        assertEquals(404, send("/00000000", "GET", null, false).statusCode());
        assertEquals(200, send("/actuator/health", "GET", null, false).statusCode());
    }

    @Test void concurrentRedirectsDoNotLoseClicks() throws Exception {
        String code = create();
        var futures = new ArrayList<CompletableFuture<HttpResponse<String>>>();
        for (int i = 0; i < 16; i++) {
            futures.add(client.sendAsync(request("/" + code, "GET", null, false), HttpResponse.BodyHandlers.ofString()));
        }
        for (var future : futures) assertEquals(302, future.get().statusCode());
        var response = send("/api/v1/urls/" + code + "/analytics", "GET", null, true);
        assertEquals(16, json.readTree(response.body()).get("clickCount").asLong());
    }

    @Test void expiredUrlReturns410WithoutClickAndKeepsManagementAccessible() throws Exception {
        String expiresAt = java.time.Instant.now().minusSeconds(60).truncatedTo(
                java.time.temporal.ChronoUnit.MICROS).toString();
        var created = send("/api/v1/urls", "POST",
                "{\"originalUrl\":\"https://example.com/expired\",\"expiresAt\":\"" + expiresAt + "\"}", true);
        assertEquals(201, created.statusCode(), created.body());
        var response = json.readValue(created.body(), UrlDtos.UrlResponse.class);
        assertEquals(java.time.Instant.parse(expiresAt), response.expiresAt());
        var redirect = send("/" + response.code(), "GET", null, false);
        assertEquals(410, redirect.statusCode());
        assertEquals("EXPIRED_URL", json.readValue(redirect.body(), UrlDtos.ErrorResponse.class).code());
        var analytics = send("/api/v1/urls/" + response.code() + "/analytics", "GET", null, true);
        assertEquals(200, analytics.statusCode());
        assertEquals(0, json.readTree(analytics.body()).get("clickCount").asLong());
        assertEquals(200, send("/api/v1/urls/" + response.code(), "GET", null, true).statusCode());
    }

    @Test void futureExpiryRedirectsAndCountsClick() throws Exception {
        String expiresAt = java.time.Instant.now().plusSeconds(86400).truncatedTo(
                java.time.temporal.ChronoUnit.MICROS).toString();
        var created = send("/api/v1/urls", "POST",
                "{\"originalUrl\":\"https://example.com/future\",\"expiresAt\":\"" + expiresAt + "\"}", true);
        assertEquals(201, created.statusCode(), created.body());
        String code = json.readValue(created.body(), UrlDtos.UrlResponse.class).code();
        assertEquals(302, send("/" + code, "GET", null, false).statusCode());
        var analytics = send("/api/v1/urls/" + code + "/analytics", "GET", null, true);
        assertEquals(1, json.readTree(analytics.body()).get("clickCount").asLong());
    }

    @Test void malformedExpiryIsRejected() throws Exception {
        assertEquals(400, send("/api/v1/urls", "POST",
                "{\"originalUrl\":\"https://example.com/\",\"expiresAt\":\"invalid\"}", true).statusCode());
    }
}
