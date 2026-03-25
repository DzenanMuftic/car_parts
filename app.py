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
from database import get_orders, init_db, log_search, save_order

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config["JSON_ENSURE_ASCII"] = False

# Initialise DB on startup
init_db()


# --------------------------------------------------------------------------- #
#  Pages                                                                       #
# --------------------------------------------------------------------------- #


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/orders")
def orders_page():
    orders = get_orders()
    return render_template("orders.html", orders=orders)


# --------------------------------------------------------------------------- #
#  API endpoints                                                               #
# --------------------------------------------------------------------------- #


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
