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
