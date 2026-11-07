# PayLite — Requirements (v1.0)

PayLite is a small payments service: customers hold accounts and send outgoing payments to any IBAN.
This document is the **source of truth**. Where the running system behaves differently, the system is wrong.

## 1. General

- Base URL (local): `http://localhost:8080`
- All endpoints under `/api/` require the header `X-API-Key: paylite-secret`.
  A missing or wrong key returns **401** with `{"error": "UNAUTHORIZED", ...}`. There are no exceptions.
- Errors are JSON: `{"error": "<CODE>", "message": "<human text>"}`.
- Money amounts are **strings** with exactly two decimals in responses, e.g. `"100.00"`.
- `GET /health` (no key) returns `{"status": "ok"}`.
- `POST /api/test/reset` restores the seed data. Use it before each test run.

### Seed data

| id | owner          | IBAN                         | currency | balance |
|----|----------------|------------------------------|----------|---------|
| 1  | Anna Kowalska  | PL61109010140000071219812874 | PLN      | 5000.00 |
| 2  | Max Mueller    | DE89370400440532013000       | EUR      | 1200.00 |
| 3  | Jan Nowak      | PL60102010260000042270201111 | PLN      | 100.00  |

## 2. IBAN validation — `POST /api/iban/validate`

Request: `{"iban": "<text>"}`. Response **200**:

```json
{"valid": true, "iban": "PL61109010140000071219812874", "country": "PL", "reason": null}
```

Rules, checked in this order:

1. Spaces are ignored. Letters are **case-insensitive**: `pl61 1090 …` is the same as `PL61 1090 …`.
   The normalized IBAN in the response has no spaces and upper-case letters.
2. Empty input → `reason: "EMPTY"`.
3. Only letters A–Z and digits are allowed → otherwise `reason: "INVALID_CHARACTERS"`.
4. Supported countries and their **exact** IBAN lengths:
   PL 28, DE 22, GB 22, FR 27, UA 29, NL 18, ES 24, IT 27, CZ 24, LT 20.
   Other country codes → `"UNSUPPORTED_COUNTRY"`. Wrong length for the country → `"WRONG_LENGTH"`.
5. Check digits must pass ISO 7064 MOD 97-10 (remainder 1) → otherwise `"CHECKSUM_FAILED"`.

When `valid` is `false`, `iban` and `country` are `null`. A request without a string `iban` field → **422** `VALIDATION_ERROR`.

## 3. Accounts

- `GET /api/accounts` → **200**, list of accounts ordered by `id`.
- `GET /api/accounts/{id}` → **200** `{"id", "owner", "iban", "currency", "balance"}`, or **404** `ACCOUNT_NOT_FOUND`.
- Balances are exact: after any sequence of payments, the balance equals the opening balance minus the sum of
  completed payments, to the cent.

## 4. Payments — `POST /api/payments`

Request:

```json
{"fromAccountId": 1, "toIban": "DE89 3704 0044 0532 0130 00", "amount": "100.00", "currency": "PLN", "reference": "Invoice 42"}
```

Validation (all → **422** unless stated):

| Rule | Error code |
|------|-----------|
| `fromAccountId` (integer), `toIban`, `currency` (strings) present | `VALIDATION_ERROR` |
| Sender account exists | **404** `ACCOUNT_NOT_FOUND` |
| `toIban` valid by section 2 (stored normalized) | `INVALID_IBAN` |
| `toIban` differs from the sender's own IBAN | `SAME_ACCOUNT` |
| `amount` is a string, digits with at most 2 decimals | `AMOUNT_INVALID` |
| `amount` > 0.00 | `AMOUNT_TOO_SMALL` |
| `amount` ≤ 10000.00 (the limit itself is allowed) | `AMOUNT_LIMIT_EXCEEDED` |
| `currency` equals the account currency | `CURRENCY_MISMATCH` |
| `reference` optional, at most 140 characters | `REFERENCE_TOO_LONG` |

Processing:

- If balance ≥ amount: the payment is `COMPLETED` and the balance decreases by the amount.
  Paying the **whole** balance is allowed.
- Otherwise: the payment is stored as `REJECTED` with `rejectReason: "INSUFFICIENT_FUNDS"`; the balance does not change.
- Both cases return **201** with the payment:
  `{"id", "fromAccountId", "toIban", "amount", "currency", "reference", "status", "rejectReason", "createdAt"}`.

### Idempotency

The optional header `Idempotency-Key` protects against double sending:

- Same key + same body again → **200** with the original payment. **Nothing is charged again.**
- Same key + different body → **409** `IDEMPOTENCY_CONFLICT`.

## 5. Reading payments

- `GET /api/payments?accountId={id}` → **200**, payments of that account, newest first.
- `GET /api/payments/{id}` → **200** payment, or **404** `PAYMENT_NOT_FOUND`.

## 6. Statement — `GET /api/accounts/{id}/statement`

Returns **CSV** (`text/csv`) with header

```
date,payment_id,counterparty_iban,amount,currency,reference
```

One line per **COMPLETED** payment of the account, oldest first. Amounts are negative (money leaves the account),
e.g. `-100.00`. Rejected payments never appear in a statement.

## 7. Web page — `GET /`

- The user picks an account and sees its balance and its payments.
- The form sends a payment for the selected account in the account's currency.
- After a payment completes: a success message `Payment #<id> completed`, the form is cleared,
  **the balance and the payments table both update** without reloading the page.
- After a rejection or an error: a red message explains why.
