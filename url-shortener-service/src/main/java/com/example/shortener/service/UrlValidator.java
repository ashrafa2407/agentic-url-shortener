package com.example.shortener.service;

import java.net.URI;

public final class UrlValidator {
    private UrlValidator() {}

    public static String normalize(String value) {
        if (value == null || value.isBlank() || value.length() > 2048) {
            throw new IllegalArgumentException("URL must contain 1 to 2048 characters");
        }
        final URI uri;
        try {
            uri = URI.create(value);
        } catch (IllegalArgumentException e) {
            throw new IllegalArgumentException("Malformed URL");
        }
        String scheme = uri.getScheme();
        if (scheme == null || !(scheme.equalsIgnoreCase("http") || scheme.equalsIgnoreCase("https"))
                || uri.getHost() == null || uri.getRawUserInfo() != null
                || uri.getPort() > 65535 || uri.getPort() == 0) {
            throw new IllegalArgumentException("Use an absolute HTTP or HTTPS URL without credentials");
        }
        // ASCII serialization prevents illegal non-ASCII Location headers.
        String normalized = uri.toASCIIString();
        if (normalized.length() > 2048) {
            throw new IllegalArgumentException("Encoded URL exceeds 2048 characters");
        }
        return normalized;
    }
}
