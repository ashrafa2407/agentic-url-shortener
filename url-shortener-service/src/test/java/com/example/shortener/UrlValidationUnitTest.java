package com.example.shortener;

import com.example.shortener.service.UrlValidator;
import com.example.shortener.service.ShortCodeGenerator;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class UrlValidationUnitTest {
    @Test void allowsHttpAndHttps() {
        assertEquals("https://example.com/a?b=1", UrlValidator.normalize("https://example.com/a?b=1"));
        assertEquals("http://example.com/", UrlValidator.normalize("http://example.com/"));
    }

    @Test void rejectsMalformedAndUnsafeSchemes() {
        for (String url : new String[]{"", "example.com", "javascript:alert(1)", "file:///etc/passwd",
                "https://user:pass@example.com/", "https://bad host", "https://example.com:99999",
                "https://example.com/" + "a".repeat(2048)}) {
            assertThrows(IllegalArgumentException.class, () -> UrlValidator.normalize(url), url);
        }
        assertThrows(IllegalArgumentException.class, () -> UrlValidator.normalize(null));
    }

    @Test void generatesEightBase62Characters() {
        ShortCodeGenerator generator = new ShortCodeGenerator();
        for (int i = 0; i < 100; i++) {
            assertTrue(generator.generate().matches("[a-zA-Z0-9]{8}"));
        }
    }
}
