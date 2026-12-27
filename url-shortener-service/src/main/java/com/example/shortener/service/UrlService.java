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

@Service
public class UrlService {
    private final UrlRepository repository;
    private final ShortCodeGenerator generator = new ShortCodeGenerator();
    private final String publicBaseUrl;

    public UrlService(UrlRepository repository,
                      @Value("${app.public-base-url}") String publicBaseUrl) {
        this.repository = repository;
        URI base = URI.create(UrlValidator.normalize(publicBaseUrl));
        if (base.getRawQuery() != null || base.getRawFragment() != null) {
            throw new IllegalArgumentException("Public base URL must not contain a query or fragment");
        }
        this.publicBaseUrl = base.toASCIIString().replaceAll("/+$", "");
    }

    @Transactional
    public UrlResponse create(String originalUrl) {
        String url = UrlValidator.normalize(originalUrl);
        for (int attempt = 0; attempt < 4; attempt++) {
            String code = generator.generate();
            Instant now = Instant.now();
            if (repository.insertIfAbsent(code, url, now) == 1) {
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
                publicBaseUrl + "/" + url.getShortCode(), url.getCreatedAt(), url.isActive());
    }

    private static ApiException notFound() {
        return new ApiException(HttpStatus.NOT_FOUND, "URL_NOT_FOUND", "Short URL not found");
    }
}
