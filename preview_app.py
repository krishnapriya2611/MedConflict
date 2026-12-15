"""Entry point that runs the integrated MedConflict Flask app.

Previously a frontend-only preview runner; now delegates to backend/app.py
so both `python preview_app.py` and `python backend/app.py` serve the
connected frontend and backend together.
"""
import os
import sys

BACKEND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app import app  # noqa: E402

if __name__ == "__main__":
    host = os.getenv("FLASK_HOST", "127.0.0.1")
    port = int(os.getenv("FLASK_PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "True").strip().lower() == "true"
    app.run(host=host, port=port, debug=debug)
