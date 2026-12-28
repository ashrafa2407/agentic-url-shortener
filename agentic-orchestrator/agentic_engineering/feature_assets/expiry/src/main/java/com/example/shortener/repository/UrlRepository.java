package com.example.shortener.repository;

import com.example.shortener.domain.UrlMapping;
import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import java.time.Instant;
import java.util.Optional;

public interface UrlRepository extends JpaRepository<UrlMapping, Long> {
    Optional<UrlMapping> findByShortCode(String code);

    @Lock(LockModeType.PESSIMISTIC_WRITE)
    @Query("select u from UrlMapping u where u.shortCode = :code")
    Optional<UrlMapping> findForUpdate(@Param("code") String code);

    @Modifying
    @Query(value = """
        INSERT INTO url_mapping(short_code, original_url, active, click_count, created_at)
        VALUES (:code, :url, true, 0, :createdAt)
        ON CONFLICT (short_code) DO NOTHING
        """, nativeQuery = true)
    int insertIfAbsent(@Param("code") String code, @Param("url") String url,
                       @Param("createdAt") Instant createdAt);

    @Modifying
    @Query(value = """
        INSERT INTO url_mapping(short_code, original_url, active, click_count, created_at, expires_at)
        VALUES (:code, :url, true, 0, :createdAt, :expiresAt)
        ON CONFLICT (short_code) DO NOTHING
        """, nativeQuery = true)
    int insertExpiringIfAbsent(@Param("code") String code, @Param("url") String url,
                       @Param("createdAt") Instant createdAt,
                       @Param("expiresAt") Instant expiresAt);
}
