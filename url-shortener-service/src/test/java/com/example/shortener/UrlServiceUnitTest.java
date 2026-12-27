package com.example.shortener;

import com.example.shortener.repository.UrlRepository;
import com.example.shortener.service.*;
import org.junit.jupiter.api.Test;
import java.util.Optional;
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
}
