"""
Ingestion Service
=================
Fetches customer data from the Flask mock-server (auto-pagination)
and upserts every record into PostgreSQL.

Uses the *dlt* library to declare the data source/resource, then
performs the actual DB write via SQLAlchemy's
``INSERT … ON CONFLICT DO UPDATE`` for idempotent upserts.

Public API
----------
run_ingestion(db_session) → dict
    Execute the full ETL cycle and return a summary dict.
"""

import os
import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Generator

import dlt
import httpx
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from models.customer import Customer

logger = logging.getLogger(__name__)

# ── Configuration ─────────────────────────────────────────────────────────────
MOCK_SERVER_URL: str = os.getenv("MOCK_SERVER_URL", "http://mock-server:5000")
FETCH_LIMIT: int     = int(os.getenv("FETCH_LIMIT", "50"))    # records per page
HTTP_TIMEOUT: float  = float(os.getenv("HTTP_TIMEOUT", "30"))


# ── Data Fetching (auto-pagination) ──────────────────────────────────────────

def fetch_all_customers() -> list[dict]:
    """
    Pull every customer from the Flask mock server.
    Handles pagination transparently — keeps fetching until no more pages.
    """
    all_customers: list[dict] = []
    page = 1

    with httpx.Client(timeout=HTTP_TIMEOUT) as client:
        while True:
            url    = f"{MOCK_SERVER_URL}/api/customers"
            params = {"page": page, "limit": FETCH_LIMIT}
            logger.info("Fetching page %d from %s …", page, url)

            response = client.get(url, params=params)
            response.raise_for_status()
            payload = response.json()

            records  = payload.get("data", [])
            all_customers.extend(records)
            has_next = payload.get("has_next", False)

            logger.info(
                "  → page %d: %d records  (total so far: %d)",
                page, len(records), len(all_customers),
            )

            if not has_next:
                break
            page += 1

    logger.info("Fetched %d customers total from mock server.", len(all_customers))
    return all_customers


# ── dlt Source / Resource ─────────────────────────────────────────────────────

@dlt.resource(name="customers", write_disposition="replace")
def customers_resource() -> Generator[dict, None, None]:
    """dlt resource – yields raw customer dicts from the mock server."""
    for record in fetch_all_customers():
        yield record


@dlt.source
def mock_server_source():
    """dlt source wrapping the mock-server customer endpoint."""
    return customers_resource()


# ── Data Cleaning / Type Coercion ─────────────────────────────────────────────

def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError):
        logger.warning("Could not parse date '%s', setting to NULL.", value)
        return None


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        logger.warning("Could not parse datetime '%s', setting to NULL.", value)
        return None


def _parse_decimal(value) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        logger.warning("Could not parse balance '%s', setting to NULL.", value)
        return None


def _clean_record(raw: dict) -> dict:
    """Coerce raw JSON fields to the correct Python / DB types."""
    return {
        "customer_id":     str(raw["customer_id"]).strip(),
        "first_name":      str(raw.get("first_name", "")).strip(),
        "last_name":       str(raw.get("last_name",  "")).strip(),
        "email":           str(raw.get("email",      "")).strip(),
        "phone":           raw.get("phone"),
        "address":         raw.get("address"),
        "date_of_birth":   _parse_date(raw.get("date_of_birth")),
        "account_balance": _parse_decimal(raw.get("account_balance")),
        "created_at":      _parse_datetime(raw.get("created_at")),
    }


# ── Upsert Logic ──────────────────────────────────────────────────────────────

def upsert_customers(db: Session, records: list[dict]) -> int:
    """
    Upsert *records* into the customers table.

    Uses PostgreSQL ``INSERT … ON CONFLICT DO UPDATE`` so that:
    • New rows  → inserted.
    • Existing rows (matched on customer_id) → updated in-place.

    Returns the number of records processed.
    """
    if not records:
        return 0

    cleaned = [_clean_record(r) for r in records]

    stmt = pg_insert(Customer).values(cleaned)
    stmt = stmt.on_conflict_do_update(
        index_elements=["customer_id"],
        set_={
            "first_name":      stmt.excluded.first_name,
            "last_name":       stmt.excluded.last_name,
            "email":           stmt.excluded.email,
            "phone":           stmt.excluded.phone,
            "address":         stmt.excluded.address,
            "date_of_birth":   stmt.excluded.date_of_birth,
            "account_balance": stmt.excluded.account_balance,
            "created_at":      stmt.excluded.created_at,
        },
    )

    db.execute(stmt)
    db.commit()
    logger.info("Upserted %d customer records.", len(cleaned))
    return len(cleaned)


# ── Public Entry Point ────────────────────────────────────────────────────────

def run_ingestion(db: Session) -> dict:
    """
    Full ETL cycle:
    1. Fetch all pages from the Flask mock server.
    2. Upsert into PostgreSQL via SQLAlchemy.
    3. Return a status summary dict.
    """
    logger.info("=== Ingestion started ===")
    try:
        raw_records       = fetch_all_customers()
        records_processed = upsert_customers(db, raw_records)

        summary = {
            "status":            "success",
            "records_processed": records_processed,
            "source_url":        MOCK_SERVER_URL,
        }
        logger.info("=== Ingestion finished: %s ===", summary)
        return summary

    except httpx.HTTPStatusError as exc:
        logger.error("HTTP error while fetching mock server: %s", exc)
        raise RuntimeError(
            f"Mock server returned HTTP {exc.response.status_code}"
        ) from exc
    except httpx.RequestError as exc:
        logger.error("Network error while fetching mock server: %s", exc)
        raise RuntimeError(f"Cannot reach mock server: {exc}") from exc
