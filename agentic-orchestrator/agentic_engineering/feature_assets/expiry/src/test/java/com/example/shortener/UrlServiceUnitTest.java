package com.example.shortener;

import com.example.shortener.repository.UrlRepository;
import com.example.shortener.service.*;
import org.junit.jupiter.api.Test;
import java.util.Optional;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import com.example.shortener.domain.UrlMapping;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class UrlServiceUnitTest {
    @Test void returns503WhenAllAllocationsCollide() {
        UrlRepository repository = mock(UrlRepository.class);
        when(repository.insertIfAbsent(anyString(), anyString(), any())).thenReturn(0);
        UrlService service = new UrlService(repository, "http://localhost:8080");
        ApiException error = assertThrows(ApiException.class, () -> service.create("https://example.com"));
        assertEquals(503, error.status().value());
        verify(repository, times(4)).insertIfAbsent(anyString(), anyString(), any());
    }

    @Test void rejectsInvalidUrlBeforeDatabaseAccess() {
        UrlRepository repository = mock(UrlRepository.class);
        UrlService service = new UrlService(repository, "http://localhost:8080");
        assertThrows(IllegalArgumentException.class, () -> service.create("file:///tmp/x"));
        verifyNoInteractions(repository);
    }

    @Test void unknownCodeReturns404() {
        UrlRepository repository = mock(UrlRepository.class);
        when(repository.findForUpdate("ABCDEFGH")).thenReturn(Optional.empty());
        UrlService service = new UrlService(repository, "http://localhost:8080");
        assertEquals(404, assertThrows(ApiException.class,
                () -> service.redirect("ABCDEFGH")).status().value());
    }

    @Test void expiryAtExactBoundaryDoesNotCountClick() {
        Instant boundary = Instant.parse("2030-01-01T00:00:00Z");
        UrlRepository repository = mock(UrlRepository.class);
        UrlMapping mapping = mock(UrlMapping.class);
        when(mapping.isActive()).thenReturn(true);
        when(mapping.getExpiresAt()).thenReturn(boundary);
        when(repository.findForUpdate("ABCDEFGH")).thenReturn(Optional.of(mapping));
        UrlService service = new UrlService(repository, "http://localhost:8080",
                Clock.fixed(boundary, ZoneOffset.UTC));
        ApiException error = assertThrows(ApiException.class, () -> service.redirect("ABCDEFGH"));
        assertEquals(410, error.status().value());
        assertEquals("EXPIRED_URL", error.code());
        verify(mapping, never()).recordClick();
    }

    @Test void redirectJustBeforeExpiryCountsClick() {
        Instant boundary = Instant.parse("2030-01-01T00:00:00Z");
        UrlRepository repository = mock(UrlRepository.class);
        UrlMapping mapping = mock(UrlMapping.class);
        when(mapping.isActive()).thenReturn(true);
        when(mapping.getExpiresAt()).thenReturn(boundary);
        when(mapping.getOriginalUrl()).thenReturn("https://example.com");
        when(repository.findForUpdate("ABCDEFGH")).thenReturn(Optional.of(mapping));
        UrlService service = new UrlService(repository, "http://localhost:8080",
                Clock.fixed(boundary.minusNanos(1_000), ZoneOffset.UTC));
        assertEquals("https://example.com", service.redirect("ABCDEFGH").toString());
        verify(mapping).recordClick();
    }

    @Test void rejectsOutOfRangeExpiryBeforeDatabaseAccess() {
        UrlRepository repository = mock(UrlRepository.class);
        UrlService service = new UrlService(repository, "http://localhost:8080");
        assertThrows(IllegalArgumentException.class, () -> service.create("https://example.com",
                Instant.parse("+10000-01-01T00:00:00Z")));
        verifyNoInteractions(repository);
    }
}
