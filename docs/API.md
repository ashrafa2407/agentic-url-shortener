# REST API quick reference

| Method | Path | Auth | Expected status |
|---|---|---|---|
| POST | /api/v1/urls | Bearer | 201, 400, 401, 503 |
| GET | /{code} (8 Base62 characters) | Public | 302, 404, 410, 503 |
| GET | /api/v1/urls/{code} | Bearer | 200, 401, 404, 503 |
| GET | /api/v1/urls/{code}/analytics | Bearer | 200, 401, 404, 503 |
| DELETE | /api/v1/urls/{code} | Bearer | 204, 401, 404, 503 |
| GET | /actuator/health | Public | 200, 503 |

Creation request: {"originalUrl":"https://example.com/article"}.
Creation response: code, originalUrl, shortUrl, createdAt, active.
Analytics response: code and clickCount.
Handled business errors: code, message, requestId. Framework-level routing or authorization exceptions may use framework defaults.

## Independent review candidates (not merged into baseline)

**Greenfield candidate:** authenticated POST /api/v1/urls/validate receives
`{"originalUrl":"https://example.com/article"}` and returns HTTP 200 with
`{"normalizedUrl":"https://example.com/article"}`. Invalid URL returns 400,
missing bearer token returns 401, and no mapping is created.

**Expiry candidate:** POST /api/v1/urls accepts optional ISO-8601 `expiresAt`
(e.g. `2030-01-01T00:00:00Z`). Response adds `expiresAt` (null if absent).
Supported UTC years 1 through 9999; precision is truncated to microseconds.
Past instants are allowed and immediately expired. When now >= expiresAt,
public redirects return HTTP 410 with EXPIRED_URL and do not increment clickCount.
Administrative inactive state takes precedence over expiry; get, analytics and
deactivation remain available to authenticated users. No-expiry behavior is unchanged.
