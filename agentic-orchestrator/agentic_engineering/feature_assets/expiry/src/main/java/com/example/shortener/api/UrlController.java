package com.example.shortener.api;

import com.example.shortener.api.UrlDtos.*;
import com.example.shortener.service.UrlService;
import jakarta.validation.Valid;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import java.net.URI;

@RestController
public class UrlController {
    private final UrlService service;

    public UrlController(UrlService service) { this.service = service; }

    @PostMapping("/api/v1/urls")
    public ResponseEntity<UrlResponse> create(@Valid @RequestBody CreateRequest request) {
        UrlResponse response = service.create(request.originalUrl(), request.expiresAt());
        return ResponseEntity.created(URI.create("/api/v1/urls/" + response.code())).body(response);
    }

    @GetMapping("/{code:[a-zA-Z0-9]{8}}")
    public ResponseEntity<Void> redirect(@PathVariable String code) {
        return ResponseEntity.status(302).location(service.redirect(code))
                .cacheControl(CacheControl.noStore()).build();
    }

    @GetMapping("/api/v1/urls/{code}")
    public UrlResponse get(@PathVariable String code) { return service.get(code); }

    @GetMapping("/api/v1/urls/{code}/analytics")
    public AnalyticsResponse analytics(@PathVariable String code) { return service.analytics(code); }

    @DeleteMapping("/api/v1/urls/{code}")
    public ResponseEntity<Void> deactivate(@PathVariable String code) {
        service.deactivate(code);
        return ResponseEntity.noContent().build();
    }
}
