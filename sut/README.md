# PayLite (system under test)

A tiny payments API with a web page, written to be tested. Requirements: [SPEC.md](SPEC.md).
PayLite deliberately contains bugs. Finding them is the point of this repository.

## Run locally (macOS / Linux)

```bash
cd sut
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn paylite.main:app --port 8080
```

- Web page: http://localhost:8080
- API docs (Swagger UI): http://localhost:8080/docs
- Health check: `curl http://localhost:8080/health`

Every start resets the database (`paylite.db`) to the seed data. During tests use `POST /api/test/reset`.
