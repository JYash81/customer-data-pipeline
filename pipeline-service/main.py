"""
FastAPI Pipeline Service
========================
Ingests customer data from the Flask mock server into PostgreSQL
and exposes a clean REST API over that database.

Endpoints
---------
POST  /api/ingest            – trigger full ETL pipeline
GET   /api/customers         – paginated list from DB
GET   /api/customers/{id}    – single customer from DB
GET   /api/health            – liveness + DB probe
GET   /docs                  – Swagger UI (auto-generated)
GET   /redoc                 – ReDoc documentation
"""

import logging
import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from database import check_connection, create_tables, get_db
from models.customer import Customer
from services.ingestion import run_ingestion

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


# ── Lifespan (startup / shutdown) ─────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Run startup logic before the first request is accepted."""
    logger.info("Pipeline service starting up …")

    # Retry DB connection — tolerates slow Postgres initialisation
    for attempt in range(1, 16):
        if check_connection():
            logger.info("Database connection established on attempt %d.", attempt)
            break
        logger.warning(
            "DB not ready – attempt %d/15 – retrying in 3 s …", attempt
        )
        time.sleep(3)
    else:
        logger.error("Could not connect to the database after 15 attempts. "
                     "Service will start degraded — endpoints may fail.")

    create_tables()
    logger.info("Pipeline service ready.")
    yield
    logger.info("Pipeline service shutting down.")


# ── App Initialisation ────────────────────────────────────────────────────────

app = FastAPI(
    title="Customer Data Pipeline",
    description=(
        "Ingests customer records from a Flask mock server into PostgreSQL "
        "and provides a paginated REST API to query them."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# CORS — allow all origins (tighten for production with explicit allow_origins)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Internal Helper ───────────────────────────────────────────────────────────

def _paginate_query(query, page: int, limit: int) -> dict:
    """Apply offset/limit pagination to a SQLAlchemy query + return metadata."""
    page  = max(1, page)
    limit = max(1, min(limit, 100))

    total = query.count()
    items = query.offset((page - 1) * limit).limit(limit).all()

    return {
        "data":        [c.to_dict() for c in items],
        "total":       total,
        "page":        page,
        "limit":       limit,
        "total_pages": (total + limit - 1) // limit if total else 0,
        "has_next":    ((page - 1) * limit + len(items)) < total,
        "has_prev":    page > 1,
    }


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/api/health", tags=["Health"])
def health_check(db: Session = Depends(get_db)):
    """Liveness probe — checks application and database connectivity."""
    db_ok = check_connection()
    total = db.query(Customer).count() if db_ok else None
    return JSONResponse(
        status_code=200 if db_ok else 503,
        content={
            "status":          "healthy" if db_ok else "degraded",
            "service":         "pipeline-service",
            "database":        "connected" if db_ok else "unreachable",
            "customers_in_db": total,
        },
    )


@app.post("/api/ingest", tags=["Pipeline"])
def ingest_data(db: Session = Depends(get_db)):
    """
    Trigger the full ETL pipeline.

    Fetches all customers from the Flask mock server (handles pagination
    automatically), upserts them into PostgreSQL, and returns a summary.
    Safe to call multiple times — idempotent upsert logic prevents duplicates.
    """
    try:
        result = run_ingestion(db)
        return JSONResponse(status_code=200, content=result)
    except RuntimeError as exc:
        logger.error("Ingestion failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected error during ingestion")
        raise HTTPException(status_code=500, detail="Internal server error") from exc


@app.get("/api/customers", tags=["Customers"])
def list_customers(
    page:  int = Query(default=1,  ge=1,       description="Page number (1-based)"),
    limit: int = Query(default=10, ge=1, le=100, description="Records per page (max 100)"),
    db:    Session = Depends(get_db),
):
    """
    Return a paginated list of customers stored in the database.

    Trigger ``POST /api/ingest`` first to populate data.
    """
    query  = db.query(Customer).order_by(Customer.customer_id)
    result = _paginate_query(query, page, limit)
    return JSONResponse(status_code=200, content=result)


@app.get("/api/customers/{customer_id}", tags=["Customers"])
def get_customer(customer_id: str, db: Session = Depends(get_db)):
    """Return a single customer by *customer_id*, or 404 if not found."""
    customer = (
        db.query(Customer)
        .filter(Customer.customer_id == customer_id)
        .first()
    )
    if customer is None:
        raise HTTPException(
            status_code=404,
            detail=f"Customer '{customer_id}' not found in the database.",
        )
    return JSONResponse(status_code=200, content={"data": customer.to_dict()})
