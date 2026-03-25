"""
Flask Mock Server - Customer Data API
Serves customer data from a JSON file with full pagination support.
"""

import json
import os
import logging
from datetime import datetime, timezone
from flask import Flask, jsonify, request, abort

# ── Logging Setup ─────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# ── App Initialisation ────────────────────────────────────────────────────────
app = Flask(__name__)

# ── Data Loading ──────────────────────────────────────────────────────────────
DATA_FILE = os.path.join(os.path.dirname(__file__), "data", "customers.json")


def load_customers() -> list[dict]:
    """Load customer data from the JSON file at startup."""
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    logger.info("Loaded %d customers from %s", len(data), DATA_FILE)
    return data


CUSTOMERS: list[dict] = load_customers()
CUSTOMER_INDEX: dict[str, dict] = {c["customer_id"]: c for c in CUSTOMERS}


# ── Helper Utilities ──────────────────────────────────────────────────────────

def paginate(items: list, page: int, limit: int) -> dict:
    """Return a paginated slice of *items* together with metadata."""
    page  = max(1, page)
    limit = max(1, min(limit, 100))          # hard cap at 100
    total = len(items)
    start = (page - 1) * limit
    end   = start + limit
    return {
        "data":        items[start:end],
        "total":       total,
        "page":        page,
        "limit":       limit,
        "total_pages": (total + limit - 1) // limit if total else 0,
        "has_next":    end < total,
        "has_prev":    page > 1,
    }


def parse_pagination_params() -> tuple[int, int]:
    """Extract and validate *page* and *limit* query-string parameters."""
    try:
        page = int(request.args.get("page", 1))
    except (ValueError, TypeError):
        abort(400, description="'page' must be a positive integer.")
    try:
        limit = int(request.args.get("limit", 10))
    except (ValueError, TypeError):
        abort(400, description="'limit' must be a positive integer.")
    if page < 1 or limit < 1:
        abort(400, description="'page' and 'limit' must be >= 1.")
    return page, limit


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/api/health", methods=["GET"])
def health_check():
    """Liveness probe for Docker health-checks and orchestrators."""
    return jsonify({
        "status":           "healthy",
        "service":          "mock-server",
        "timestamp":        datetime.now(timezone.utc).isoformat(),
        "total_customers":  len(CUSTOMERS),
    }), 200


@app.route("/api/customers", methods=["GET"])
def get_customers():
    """
    Return a paginated list of all customers.

    Query Parameters
    ----------------
    page  : int  – page number (default 1)
    limit : int  – records per page (default 10, max 100)
    """
    page, limit = parse_pagination_params()
    result = paginate(CUSTOMERS, page, limit)
    logger.info(
        "GET /api/customers  page=%d  limit=%d  returned=%d",
        page, limit, len(result["data"]),
    )
    return jsonify(result), 200


@app.route("/api/customers/<string:customer_id>", methods=["GET"])
def get_customer(customer_id: str):
    """Return a single customer by *customer_id*, or 404 if not found."""
    customer = CUSTOMER_INDEX.get(customer_id)
    if customer is None:
        logger.warning("GET /api/customers/%s  → 404", customer_id)
        return jsonify({
            "error":   "Not Found",
            "message": f"Customer '{customer_id}' does not exist.",
        }), 404

    logger.info("GET /api/customers/%s  → 200", customer_id)
    return jsonify({"data": customer}), 200


# ── Error Handlers ────────────────────────────────────────────────────────────

@app.errorhandler(400)
def bad_request(exc):
    return jsonify({"error": "Bad Request", "message": str(exc.description)}), 400


@app.errorhandler(404)
def not_found(exc):
    return jsonify({"error": "Not Found", "message": str(exc.description)}), 404


@app.errorhandler(405)
def method_not_allowed(exc):
    return jsonify({"error": "Method Not Allowed"}), 405


@app.errorhandler(500)
def internal_error(exc):
    logger.exception("Unhandled server error")
    return jsonify({"error": "Internal Server Error"}), 500


# ── Entry Point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
