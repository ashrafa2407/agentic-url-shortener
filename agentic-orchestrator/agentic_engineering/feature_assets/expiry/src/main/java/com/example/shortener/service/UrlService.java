package com.example.shortener.service;

import com.example.shortener.api.UrlDtos.*;
import com.example.shortener.domain.UrlMapping;
import com.example.shortener.repository.UrlRepository;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import java.net.URI;
import java.time.Instant;
import java.time.Clock;
import java.time.temporal.ChronoUnit;
import org.springframework.beans.factory.annotation.Autowired;

@Service
public class UrlService {
    private final UrlRepository repository;
    private final ShortCodeGenerator generator = new ShortCodeGenerator();
    private final String publicBaseUrl;
    private final Clock clock;

    @Autowired
    public UrlService(UrlRepository repository,
                      @Value("${app.public-base-url}") String publicBaseUrl) {
        this(repository, publicBaseUrl, Clock.systemUTC());
    }

    public UrlService(UrlRepository repository, String publicBaseUrl, Clock clock) {
        this.clock = java.util.Objects.requireNonNull(clock);
        this.repository = repository;
        URI base = URI.create(UrlValidator.normalize(publicBaseUrl));
        if (base.getRawQuery() != null || base.getRawFragment() != null) {
            throw new IllegalArgumentException("Public base URL must not contain a query or fragment");
        }
        this.publicBaseUrl = base.toASCIIString().replaceAll("/+$", "");
    }

    @Transactional
    public UrlResponse create(String originalUrl) {
        return create(originalUrl, null);
    }

    @Transactional
    public UrlResponse create(String originalUrl, Instant expiresAt) {
        String url = UrlValidator.normalize(originalUrl);
        if (expiresAt != null && (expiresAt.isBefore(Instant.parse("0001-01-01T00:00:00Z"))
                || !expiresAt.isBefore(Instant.parse("+10000-01-01T00:00:00Z")))) {
            throw new IllegalArgumentException("Expiry must be within UTC years 1 through 9999");
        }
        // PostgreSQL TIMESTAMPTZ is stored at microsecond precision.
        Instant expiry = expiresAt == null ? null : expiresAt.truncatedTo(ChronoUnit.MICROS);
        for (int attempt = 0; attempt < 4; attempt++) {
            String code = generator.generate();
            Instant now = clock.instant();
            int inserted = expiry == null ? repository.insertIfAbsent(code, url, now)
                    : repository.insertExpiringIfAbsent(code, url, now, expiry);
            if (inserted == 1) {
                return response(find(code));
            }
        }
        throw new ApiException(HttpStatus.SERVICE_UNAVAILABLE, "CODE_UNAVAILABLE",
                "Could not allocate a short code; retry later");
    }

    @Transactional
    public URI redirect(String code) {
        UrlMapping url = repository.findForUpdate(code).orElseThrow(UrlService::notFound);
        if (!url.isActive()) {
            throw new ApiException(HttpStatus.GONE, "INACTIVE_URL", "Short URL is inactive");
        }
        Instant expiry = url.getExpiresAt();
        // Check within the row-locked transaction, before counting the redirect.
        if (expiry != null && !clock.instant().isBefore(expiry)) {
            throw new ApiException(HttpStatus.GONE, "EXPIRED_URL", "Short URL has expired");
        }
        url.recordClick();
        return URI.create(url.getOriginalUrl());
    }

    @Transactional(readOnly = true)
    public UrlResponse get(String code) {
        return response(find(code));
    }

    @Transactional(readOnly = true)
    public AnalyticsResponse analytics(String code) {
        UrlMapping url = find(code);
        return new AnalyticsResponse(code, url.getClickCount());
    }

    @Transactional
    public void deactivate(String code) {
        repository.findForUpdate(code).orElseThrow(UrlService::notFound).deactivate();
    }

    private UrlMapping find(String code) {
        return repository.findByShortCode(code).orElseThrow(UrlService::notFound);
    }

    private UrlResponse response(UrlMapping url) {
        return new UrlResponse(url.getShortCode(), url.getOriginalUrl(),
                publicBaseUrl + "/" + url.getShortCode(), url.getCreatedAt(), url.isActive(), url.getExpiresAt());
    }

    private static ApiException notFound() {
        return new ApiException(HttpStatus.NOT_FOUND, "URL_NOT_FOUND", "Short URL not found");
    }
}
