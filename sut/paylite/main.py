"""PayLite: a tiny payments API with a web page, built as a system under test.

Run:  uvicorn paylite.main:app --port 8080
The required behaviour is described in SPEC.md. The code does not always follow it.
"""

import hashlib
import json
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

from . import db, iban as iban_module

API_KEY = os.environ.get("PAYLITE_API_KEY", "paylite-secret")
PAYMENT_LIMIT = Decimal("10000.00")
AMOUNT_PATTERN = re.compile(r"^\d+(\.\d{1,2})?$")
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")


@asynccontextmanager
async def lifespan(_app):
    db.reset()
    yield


app = FastAPI(title="PayLite", version="1.0.0", lifespan=lifespan)


# ---------- helpers ----------

def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": code, "message": message})


def unauthorized(request: Request):
    if request.headers.get("X-API-Key") != API_KEY:
        return error(401, "UNAUTHORIZED", "Missing or wrong X-API-Key header")
    return None


def account_json(row) -> dict:
    return {
        "id": row["id"],
        "owner": row["owner"],
        "iban": row["iban"],
        "currency": row["currency"],
        "balance": f"{row['balance']:.2f}",
    }


def payment_json(row) -> dict:
    return {
        "id": row["id"],
        "fromAccountId": row["from_account_id"],
        "toIban": row["to_iban"],
        "amount": row["amount"],
        "currency": row["currency"],
        "reference": row["reference"],
        "status": row["status"],
        "rejectReason": row["reject_reason"],
        "createdAt": row["created_at"],
    }


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------- endpoints ----------

@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.post("/api/test/reset")
def reset(request: Request):
    if (resp := unauthorized(request)) is not None:
        return resp
    db.reset()
    return {"status": "reset"}


@app.post("/api/iban/validate")
async def validate_iban(request: Request):
    if (resp := unauthorized(request)) is not None:
        return resp
    try:
        body = await request.json()
    except Exception:
        return error(400, "BAD_REQUEST", "Body must be valid JSON")
    if not isinstance(body, dict) or not isinstance(body.get("iban"), str):
        return error(422, "VALIDATION_ERROR", "Field 'iban' (string) is required")
    return iban_module.validate(body["iban"])


@app.get("/api/accounts")
def list_accounts(request: Request):
    if (resp := unauthorized(request)) is not None:
        return resp
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM accounts ORDER BY id").fetchall()
    return [account_json(r) for r in rows]


@app.get("/api/accounts/{account_id}")
def get_account(account_id: int, request: Request):
    if (resp := unauthorized(request)) is not None:
        return resp
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if row is None:
        return error(404, "ACCOUNT_NOT_FOUND", f"Account {account_id} not found")
    return account_json(row)


@app.get("/api/accounts/{account_id}/statement")
def statement(account_id: int, request: Request):
    if (resp := unauthorized(request)) is not None:
        return resp
    with db.connect() as conn:
        account = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if account is None:
            return error(404, "ACCOUNT_NOT_FOUND", f"Account {account_id} not found")
        rows = conn.execute(
            "SELECT * FROM payments WHERE from_account_id = ? ORDER BY id", (account_id,)
        ).fetchall()
    lines = ["date,payment_id,counterparty_iban,amount,currency,reference"]
    for r in rows:
        reference = (r["reference"] or "").replace(",", " ")
        lines.append(f"{r['created_at'][:10]},{r['id']},{r['to_iban']},-{r['amount']},{r['currency']},{reference}")
    return PlainTextResponse("\n".join(lines) + "\n", media_type="text/csv")


@app.get("/api/payments")
def list_payments(request: Request, accountId: int | None = None):
    if (resp := unauthorized(request)) is not None:
        return resp
    with db.connect() as conn:
        if accountId is None:
            rows = conn.execute("SELECT * FROM payments ORDER BY id DESC").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM payments WHERE from_account_id = ? ORDER BY id DESC", (accountId,)
            ).fetchall()
    return [payment_json(r) for r in rows]


@app.get("/api/payments/{payment_id}")
def get_payment(payment_id: int, request: Request):
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
    if row is None:
        return error(404, "PAYMENT_NOT_FOUND", f"Payment {payment_id} not found")
    return payment_json(row)


@app.post("/api/payments")
async def create_payment(request: Request):
    if (resp := unauthorized(request)) is not None:
        return resp
    try:
        body = await request.json()
    except Exception:
        return error(400, "BAD_REQUEST", "Body must be valid JSON")
    if not isinstance(body, dict):
        return error(422, "VALIDATION_ERROR", "Body must be a JSON object")

    from_id = body.get("fromAccountId")
    to_iban_raw = body.get("toIban")
    amount_raw = body.get("amount")
    currency = body.get("currency")
    reference = body.get("reference")

    if not isinstance(from_id, int) or isinstance(from_id, bool):
        return error(422, "VALIDATION_ERROR", "Field 'fromAccountId' (integer) is required")
    if not isinstance(to_iban_raw, str):
        return error(422, "VALIDATION_ERROR", "Field 'toIban' (string) is required")
    if not isinstance(currency, str):
        return error(422, "VALIDATION_ERROR", "Field 'currency' (string) is required")
    if reference is not None and not isinstance(reference, str):
        return error(422, "VALIDATION_ERROR", "Field 'reference' must be a string")

    idem_key = request.headers.get("Idempotency-Key")
    request_hash = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()

    with db.connect() as conn:
        if idem_key:
            existing = conn.execute(
                "SELECT * FROM payments WHERE idempotency_key = ?", (idem_key,)
            ).fetchone()
            if existing is not None:
                if existing["request_hash"] != request_hash:
                    return error(409, "IDEMPOTENCY_CONFLICT",
                                 "This Idempotency-Key was already used with a different request")
                if existing["status"] == "COMPLETED":
                    conn.execute(
                        "UPDATE accounts SET balance = balance - ? WHERE id = ?",
                        (float(existing["amount"]), existing["from_account_id"]),
                    )
                return JSONResponse(status_code=200, content=payment_json(existing))

        account = conn.execute("SELECT * FROM accounts WHERE id = ?", (from_id,)).fetchone()
        if account is None:
            return error(404, "ACCOUNT_NOT_FOUND", f"Account {from_id} not found")

        check = iban_module.validate(to_iban_raw)
        if not check["valid"]:
            return error(422, "INVALID_IBAN", f"toIban is not valid: {check['reason']}")
        to_iban = check["iban"]
        if to_iban == account["iban"]:
            return error(422, "SAME_ACCOUNT", "Cannot send a payment to the same account")

        if not isinstance(amount_raw, str) or not AMOUNT_PATTERN.match(amount_raw):
            return error(422, "AMOUNT_INVALID",
                         "Field 'amount' must be a string like \"100.00\" with at most 2 decimals")
        amount = Decimal(amount_raw)
        if amount < 0:
            return error(422, "AMOUNT_TOO_SMALL", "Amount must be greater than 0")
        if amount >= PAYMENT_LIMIT:
            return error(422, "AMOUNT_LIMIT_EXCEEDED", "Amount must not exceed 10000.00")

        if currency != account["currency"]:
            return error(422, "CURRENCY_MISMATCH",
                         f"Account currency is {account['currency']}, payment currency is {currency}")
        if reference is not None and len(reference) > 140:
            return error(422, "REFERENCE_TOO_LONG", "Reference must be at most 140 characters")

        amount_text = f"{amount:.2f}"
        if account["balance"] >= float(amount):
            status, reason = "COMPLETED", None
            conn.execute(
                "UPDATE accounts SET balance = ? WHERE id = ?",
                (account["balance"] - float(amount), from_id),
            )
        else:
            status, reason = "REJECTED", "INSUFFICIENT_FUNDS"

        cur = conn.execute(
            """INSERT INTO payments (from_account_id, to_iban, amount, currency, reference,
                                     status, reject_reason, idempotency_key, request_hash, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (from_id, to_iban, amount_text, currency, reference, status, reason,
             idem_key, request_hash, now()),
        )
        row = conn.execute("SELECT * FROM payments WHERE id = ?", (cur.lastrowid,)).fetchone()

    return JSONResponse(status_code=201, content=payment_json(row))
