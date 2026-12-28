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
    @Autowired com.example.shortener.repository.UrlRepository repository;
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

    @Test void validatesUrlWithoutCreatingMapping() throws Exception {
        long before = repository.count();
        var valid = send("/api/v1/urls/validate", "POST",
                "{\"originalUrl\":\"https://example.com/article\"}", true);
        assertEquals(200, valid.statusCode(), valid.body());
        var payload = json.readValue(valid.body(), com.example.shortener.api.UrlValidationController.ValidationResponse.class);
        assertEquals("https://example.com/article", payload.normalizedUrl());
        assertEquals(400, send("/api/v1/urls/validate", "POST",
                "{\"originalUrl\":\"javascript:alert(1)\"}", true).statusCode());
        assertEquals(401, send("/api/v1/urls/validate", "POST",
                "{\"originalUrl\":\"https://example.com/\"}", false).statusCode());
        assertEquals(before, repository.count());
    }
}
