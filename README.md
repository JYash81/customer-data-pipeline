# Customer Data Pipeline

A production-grade data pipeline built with **Flask**, **FastAPI**, **dlt**, and **PostgreSQL** — orchestrated via Docker Compose.

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                   Docker Network                    │
│                                                     │
│  ┌────────────────┐      ┌────────────────────────┐ │
│  │  Flask         │      │  FastAPI               │ │
│  │  Mock Server   │◄─────│  Pipeline Service      │ │
│  │  :5000         │      │  :8000                 │ │
│  └────────────────┘      └──────────┬─────────────┘ │
│                                     │               │
│                           ┌─────────▼─────────────┐ │
│                           │  PostgreSQL :5432      │ │
│                           │  DB: customer_db       │ │
│                           └───────────────────────┘ │
└─────────────────────────────────────────────────────┘
```

**Flow:** Flask (JSON source) → FastAPI `POST /api/ingest` → dlt pipeline → PostgreSQL → API response

---

## Project Structure

```
project-root/
├── docker-compose.yml
├── README.md
├── mock-server/
│   ├── app.py                  # Flask REST API
│   ├── data/
│   │   └── customers.json      # 25 customer records
│   ├── Dockerfile
│   └── requirements.txt
└── pipeline-service/
    ├── main.py                 # FastAPI app & routes
    ├── database.py             # SQLAlchemy engine + session
    ├── models/
    │   ├── __init__.py
    │   └── customer.py         # ORM model
    ├── services/
    │   ├── __init__.py
    │   └── ingestion.py        # dlt pipeline + upsert logic
    ├── Dockerfile
    └── requirements.txt
```

---

## Prerequisites

| Tool           | Version  | Check                     |
|----------------|----------|---------------------------|
| Docker Desktop | Latest   | `docker --version`        |
| Docker Compose | v2+      | `docker compose version`  |
| Git            | Any      | `git --version`           |

> Python is **not** required locally — everything runs inside Docker containers.

---

## Quick Start

### 1. Clone / download the project

```bash
cd project-root
```

### 2. Start all services

```bash
docker compose up --build -d
```

Docker will:
1. Pull `postgres:15-alpine`
2. Build the Flask `mock-server` image
3. Build the FastAPI `pipeline-service` image
4. Start all three containers in dependency order

### 3. Verify all services are healthy

```bash
docker compose ps
```

Wait ~30 seconds for all services to show **healthy** status.

---

## API Reference

### Flask Mock Server (port 5000)

| Method | Endpoint                      | Description                  |
|--------|-------------------------------|------------------------------|
| GET    | `/api/health`                 | Service liveness check       |
| GET    | `/api/customers?page=1&limit=10` | Paginated customer list   |
| GET    | `/api/customers/{id}`         | Single customer by ID        |

```bash
# Health check
curl http://localhost:5000/api/health

# Paginated list
curl "http://localhost:5000/api/customers?page=1&limit=5"

# Single customer
curl http://localhost:5000/api/customers/CUST-001

# 404 example
curl http://localhost:5000/api/customers/CUST-999
```

---

### FastAPI Pipeline Service (port 8000)

| Method | Endpoint                      | Description                     |
|--------|-------------------------------|---------------------------------|
| GET    | `/api/health`                 | Service + DB liveness check     |
| POST   | `/api/ingest`                 | Run full ETL pipeline           |
| GET    | `/api/customers?page=1&limit=10` | Paginated results from DB    |
| GET    | `/api/customers/{id}`         | Single customer from DB         |
| GET    | `/docs`                       | Swagger UI (auto-generated)     |
| GET    | `/redoc`                      | ReDoc documentation             |

```bash
# Trigger ingestion
curl -X POST http://localhost:8000/api/ingest

# Query database
curl "http://localhost:8000/api/customers?page=1&limit=5"

# Single customer from DB
curl http://localhost:8000/api/customers/CUST-001
```

**Ingest response:**
```json
{
  "status": "success",
  "records_processed": 25,
  "source_url": "http://mock-server:5000"
}
```

---

## Pagination Response Format

All list endpoints return:

```json
{
  "data": [...],
  "total": 25,
  "page": 1,
  "limit": 10,
  "total_pages": 3,
  "has_next": true,
  "has_prev": false
}
```

---

## Full Test Walkthrough

```bash
# 1. Start everything
docker compose up --build -d

# 2. Wait for healthy status (~30s)
docker compose ps

# 3. Test Flask health
curl http://localhost:5000/api/health

# 4. Test Flask pagination
curl "http://localhost:5000/api/customers?page=1&limit=5"

# 5. Test Flask single customer
curl http://localhost:5000/api/customers/CUST-001

# 6. Test Flask 404
curl http://localhost:5000/api/customers/CUST-999

# 7. Test FastAPI health
curl http://localhost:8000/api/health

# 8. Run ingestion pipeline (must do this first!)
curl -X POST http://localhost:8000/api/ingest

# 9. Query database (page 1)
curl "http://localhost:8000/api/customers?page=1&limit=5"

# 10. Query database (page 2)
curl "http://localhost:8000/api/customers?page=2&limit=5"

# 11. Single customer from DB
curl http://localhost:8000/api/customers/CUST-001

# 12. FastAPI 404
curl http://localhost:8000/api/customers/CUST-999

# 13. Re-run ingestion (upsert — no duplicates)
curl -X POST http://localhost:8000/api/ingest
```

---

## View Logs

```bash
# All services
docker compose logs -f

# Individual service
docker compose logs -f mock-server
docker compose logs -f pipeline-service
docker compose logs -f postgres
```

---

## Stop & Clean Up

```bash
# Stop containers (keep postgres data volume)
docker compose down

# Stop containers AND delete the postgres volume (fresh DB)
docker compose down -v
```

---

## Database Schema

```sql
CREATE TABLE customers (
    customer_id     VARCHAR(50)       PRIMARY KEY,
    first_name      VARCHAR(100)      NOT NULL,
    last_name       VARCHAR(100)      NOT NULL,
    email           VARCHAR(255)      NOT NULL,
    phone           VARCHAR(20),
    address         TEXT,
    date_of_birth   DATE,
    account_balance DECIMAL(15, 2),
    created_at      TIMESTAMP WITH TIME ZONE
);
```

---

## Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| `gunicorn` for Flask | Production-grade multi-worker WSGI server |
| `uvicorn` for FastAPI | High-performance ASGI server |
| `dlt` library | Declarative data-loading with schema inference |
| `INSERT … ON CONFLICT DO UPDATE` | Idempotent upserts — safe to re-run ingestion |
| Health-check dependent startup | `pipeline-service` waits for both `postgres` and `mock-server` to be healthy |
| `pool_pre_ping=True` | Drops stale DB connections before use |
| Retry loop on startup | Tolerates slow Postgres initialisation |
| mock-server has no postgres dependency | Flask serves static JSON — no DB needed |
| curl installed in both images | Required for Docker health-check probes |

---

## Interactive API Docs

After starting the services:

- **Swagger UI:** http://localhost:8000/docs
- **ReDoc:**       http://localhost:8000/redoc
