package com.example.shortener.domain;

import jakarta.persistence.*;
import java.time.Instant;

@Entity
@Table(name = "url_mapping")
public class UrlMapping {
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    @Column(name = "short_code", nullable = false, unique = true, length = 8)
    private String shortCode;
    @Column(name = "original_url", nullable = false, length = 2048)
    private String originalUrl;
    @Column(nullable = false)
    private boolean active;
    @Column(name = "click_count", nullable = false)
    private long clickCount;
    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "expires_at")
    private Instant expiresAt;

    protected UrlMapping() {}
    public String getShortCode() { return shortCode; }
    public String getOriginalUrl() { return originalUrl; }
    public boolean isActive() { return active; }
    public long getClickCount() { return clickCount; }
    public Instant getCreatedAt() { return createdAt; }
    public Instant getExpiresAt() { return expiresAt; }
    public void deactivate() { active = false; }
    public void recordClick() { clickCount = Math.addExact(clickCount, 1); }
}
