package com.example.shortener.api;

import com.example.shortener.api.UrlDtos.CreateRequest;
import com.example.shortener.service.UrlValidator;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class UrlValidationController {
    public record ValidationResponse(String normalizedUrl) {}

    @PostMapping("/api/v1/urls/validate")
    public ValidationResponse validate(@Valid @RequestBody CreateRequest request) {
        return new ValidationResponse(UrlValidator.normalize(request.originalUrl()));
    }
}
