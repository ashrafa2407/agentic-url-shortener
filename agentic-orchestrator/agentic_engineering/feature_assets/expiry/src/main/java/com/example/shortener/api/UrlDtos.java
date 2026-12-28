package com.example.shortener.api;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.time.Instant;

public final class UrlDtos {
    private UrlDtos() {}
    public record CreateRequest(@NotBlank @Size(max = 2048) String originalUrl, Instant expiresAt) {}
    public record UrlResponse(String code, String originalUrl, String shortUrl,
                              Instant createdAt, boolean active, Instant expiresAt) {}
    public record AnalyticsResponse(String code, long clickCount) {}
    public record ErrorResponse(String code, String message, String requestId) {}
}
