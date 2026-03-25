"""
Flask application – Car Parts Shop powered by Claude AI.

Routes
------
GET  /               Main chat page
POST /api/chat       SSE stream: Claude agent response
POST /api/order      Place an order (JSON → SQLite)
GET  /api/orders     JSON list of all orders
GET  /orders         HTML orders dashboard
GET  /api/health     Health check
"""

import json
import logging
import os
from flask import (
    Flask,
    Response,
    jsonify,
    render_template,
    request,
    stream_with_context,
)

from agent import CarPartsAgent
from car_data import get_silux_id
from scraper import get_vehicle_categories
from database import (
    get_brands, get_fuels, get_models, get_year_ranges,
    get_orders, init_db, init_car_data, log_search, save_order,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config["JSON_ENSURE_ASCII"] = False

# Initialise DB on startup
init_db()
init_car_data()


# --------------------------------------------------------------------------- #
#  Pages                                                                       #
# --------------------------------------------------------------------------- #


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/search")
def search_page():
    return render_template("search.html")


@app.route("/orders")
def orders_page():
    orders = get_orders()
    return render_template("orders.html", orders=orders)


# --------------------------------------------------------------------------- #
#  API endpoints                                                               #
# --------------------------------------------------------------------------- #


@app.route("/api/categories")
def api_categories():
    import asyncio
    brand      = request.args.get("brand", "").strip()
    model      = request.args.get("model", "").strip()
    year_range = request.args.get("year_range", "").strip()
    silux_id   = get_silux_id(brand, model, year_range)
    logger.info("Fetching categories for %s %s %s (silux_id=%s)", brand, model, year_range, silux_id)
    cats = asyncio.run(get_vehicle_categories(brand, model, year_range, silux_id))
    # cats is now list[dict] with {name, url, slug}
    return jsonify({"categories": cats})


@app.route("/api/brands")
def api_brands():
    return jsonify(get_brands())


@app.route("/api/models")
def api_models():
    brand = request.args.get("brand", "").strip()
    return jsonify(get_models(brand))


@app.route("/api/year_ranges")
def api_year_ranges():
    brand = request.args.get("brand", "").strip()
    model = request.args.get("model", "").strip()
    return jsonify(get_year_ranges(brand, model))


@app.route("/api/fuels")
def api_fuels():
    return jsonify(get_fuels())


@app.route("/api/search_parts", methods=["POST"])
def api_search_parts():
    import asyncio
    from scraper import search_parts

    data       = request.get_json(silent=True) or {}
    brand      = data.get("brand", "").strip()
    model      = data.get("model", "").strip()
    year_range = data.get("year_range", "").strip()
    fuel_type  = data.get("fuel_type", "").strip()
    part_name  = data.get("part_name", "").strip()
    category_url = data.get("category_url", "").strip() or None

    if not part_name:
        return jsonify({"error": "Missing part_name"}), 400

    silux_id = get_silux_id(brand, model, year_range)
    logger.info(
        "🔍 Search request  | brand=%-15s model=%-20s year=%-12s fuel=%-10s part=%s",
        brand, model, year_range, fuel_type, part_name,
    )
    logger.info("   silux_id=%s", silux_id)

    result_json = asyncio.run(
        search_parts(
            brand=brand, model=model, year_range=year_range,
            part_name=part_name, silux_id=silux_id,
            category_url=category_url,
        )
    )

    result = json.loads(result_json)
    count  = result.get("results_count", 0)
    parts  = result.get("parts", [])
    logger.info("✅ Search complete | found=%d results_count=%d success=%s", len(parts), count, result.get("success"))
    for i, p in enumerate(parts, 1):
        logger.info(
            "   [%d] %-50s price=%-8s avail=%s",
            i,
            (p.get("name") or "")[:50],
            p.get("price_with_margin") or p.get("price") or "N/A",
            p.get("availability_text") or p.get("available"),
        )

    log_search(brand, model, year_range, fuel_type, part_name, count)
    return result_json, 200, {"Content-Type": "application/json"}


@app.route("/api/chat", methods=["POST"])
def chat():
    data    = request.get_json(silent=True) or {}
    message = data.get("message", "").strip()
    history = data.get("history", [])

    if not message:
        return jsonify({"error": "Empty message"}), 400

    agent = CarPartsAgent()

    def generate():
        try:
            for event in agent.stream_response(message, history):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as exc:
            logger.exception("Streaming error")
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control":   "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.route("/api/order", methods=["POST"])
def create_order():
    data = request.get_json(silent=True) or {}

    required = ["part_name"]
    for field in required:
        if not data.get(field):
            return jsonify({"error": f"Missing required field: {field}"}), 400

    order_id = save_order(data)
    logger.info("New order #%d: %s", order_id, data.get("part_name"))
    return jsonify({"success": True, "order_id": order_id})


@app.route("/api/orders")
def orders_api():
    return jsonify(get_orders())


@app.route("/api/health")
def health():
    return jsonify({"status": "ok"})


# --------------------------------------------------------------------------- #
#  Main                                                                        #
# --------------------------------------------------------------------------- #

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "1") == "1"
    logger.info("Starting car-parts shop on port %d (debug=%s)", port, debug)
    app.run(host="0.0.0.0", port=port, debug=debug, threaded=True)
