"""Flask API entry point for MedConflict – Medication Interaction Reference Tool.

Demonstrates:
- Flask REST API routing (POST /api/check-interactions, GET /api/health)
- CORS configuration for independent frontend integration
- Input validation, HTTP status codes, and structured JSON error handling
- Environment variable loading with python-dotenv
"""

import os
from typing import Tuple

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request
from werkzeug.exceptions import BadRequest, UnsupportedMediaType

from api_handler import DrugBankAPIHandler
from database import DatabaseError, DatabaseManager
from interaction_checker import InteractionChecker
from result_handler import ResultHandler

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")


def _resolve_db_path(raw_path: str) -> str:
    """Resolve database path relative to backend/ if not absolute."""
    if os.path.isabs(raw_path):
        return raw_path
    return os.path.join(BASE_DIR, raw_path)


def create_app(db_path: str = "") -> Flask:
    """Application factory for creating and configuring the Flask app."""
    app = Flask(__name__)

    configured_db = db_path or os.getenv("DATABASE_PATH", "data/medconflict.db")
    resolved_db_path = _resolve_db_path(configured_db)
    app.config["DATABASE_PATH"] = resolved_db_path

    medications_json = os.path.join(DATA_DIR, "medications.json")
    interactions_json = os.path.join(DATA_DIR, "interactions.json")

    with DatabaseManager(resolved_db_path) as db_manager:
        db_manager.initialize_tables()
        db_manager.load_from_json(medications_json, interactions_json)

    @app.after_request
    def add_cors_headers(response: Response) -> Response:
        """Attach CORS headers so the standalone frontend can call the API."""
        response.headers["Access-Control-Allow-Origin"] = "*"
        response.headers["Access-Control-Allow-Headers"] = (
            "Content-Type, Authorization"
        )
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        return response

    @app.route("/", methods=["GET"])
    def index() -> Tuple[Response, int]:
        """Return API status and available endpoints so root URL never 404s."""
        return (
            jsonify(
                {
                    "success": True,
                    "service": "MedConflict Backend API",
                    "status": "running",
                    "endpoints": [
                        {"method": "GET", "path": "/"},
                        {"method": "GET", "path": "/health"},
                        {"method": "GET", "path": "/api/health"},
                        {"method": "POST", "path": "/api/check-interactions"},
                    ],
                }
            ),
            200,
        )

    @app.route("/health", methods=["GET"])
    @app.route("/api/health", methods=["GET"])
    def health_check() -> Tuple[Response, int]:
        """Return backend health status, dataset counts, and API config state."""
        try:
            with DatabaseManager(app.config["DATABASE_PATH"]) as db_manager:
                counts = db_manager.get_counts()
            api_handler = DrugBankAPIHandler()
            return (
                jsonify(
                    {
                        "success": True,
                        "status": "healthy",
                        "database": counts,
                        "external_api": {
                            "provider": "DrugBank",
                            "configured": api_handler.is_configured(),
                        },
                    }
                ),
                200,
            )
        except DatabaseError as exc:
            return (
                jsonify(
                    ResultHandler.format_error_response(
                        str(exc), error_type="database_error"
                    )
                ),
                500,
            )

    @app.route("/api/check-interactions", methods=["POST", "OPTIONS"])
    def check_interactions() -> Tuple[Response, int]:
        """Validate input medications, check all unique pairs, and return JSON."""
        if request.method == "OPTIONS":
            return jsonify({"success": True}), 200

        try:
            payload = request.get_json(force=False, silent=False)
        except UnsupportedMediaType:
            return (
                jsonify(
                    ResultHandler.format_error_response(
                        "Content-Type must be 'application/json'.",
                        error_type="unsupported_media_type",
                    )
                ),
                415,
            )
        except BadRequest:
            return (
                jsonify(
                    ResultHandler.format_error_response(
                        "Invalid JSON payload in request body.",
                        error_type="invalid_json",
                    )
                ),
                400,
            )

        if not isinstance(payload, dict):
            return (
                jsonify(
                    ResultHandler.format_error_response(
                        "Request body must be a JSON object with a 'medications' list.",
                        error_type="invalid_request",
                    )
                ),
                400,
            )

        if "medications" not in payload:
            return (
                jsonify(
                    ResultHandler.format_error_response(
                        "Missing required field: 'medications'.",
                        error_type="missing_field",
                    )
                ),
                400,
            )

        raw_medications = payload["medications"]
        if not isinstance(raw_medications, list) or len(raw_medications) == 0:
            return (
                jsonify(
                    ResultHandler.format_error_response(
                        "'medications' must be a non-empty list of medicine names.",
                        error_type="invalid_input",
                    )
                ),
                400,
            )

        try:
            api_handler = DrugBankAPIHandler()
            with DatabaseManager(app.config["DATABASE_PATH"]) as db_manager:
                checker = InteractionChecker(
                    db_manager=db_manager, api_handler=api_handler
                )
                outcome = checker.check_interactions(raw_medications)

            response_data = ResultHandler.format_success_response(
                interactions=outcome["interactions"],
                medications=outcome["medications"],
                warnings=outcome["warnings"],
            )
            return jsonify(response_data), 200

        except ValueError as exc:
            return (
                jsonify(
                    ResultHandler.format_error_response(
                        str(exc), error_type="validation_error"
                    )
                ),
                400,
            )
        except DatabaseError as exc:
            return (
                jsonify(
                    ResultHandler.format_error_response(
                        f"Database error: {exc}", error_type="database_error"
                    )
                ),
                500,
            )
        except Exception as exc:
            return (
                jsonify(
                    ResultHandler.format_error_response(
                        f"Unexpected server error: {exc}",
                        error_type="server_error",
                    )
                ),
                500,
            )

    @app.errorhandler(404)
    def handle_not_found(_error: Exception) -> Tuple[Response, int]:
        return (
            jsonify(
                ResultHandler.format_error_response(
                    "Requested API endpoint was not found.",
                    error_type="not_found",
                )
            ),
            404,
        )

    @app.errorhandler(405)
    def handle_method_not_allowed(_error: Exception) -> Tuple[Response, int]:
        return (
            jsonify(
                ResultHandler.format_error_response(
                    "HTTP method not allowed for this endpoint.",
                    error_type="method_not_allowed",
                )
            ),
            405,
        )

    return app


app = create_app()

if __name__ == "__main__":
    host = os.getenv("FLASK_HOST", "127.0.0.1")
    port = int(os.getenv("FLASK_PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "False").strip().lower() == "true"
    app.run(host=host, port=port, debug=debug)
