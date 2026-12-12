"""Temporary Flask runner for previewing the MedConflict frontend.

This file is only for frontend preview. When the team creates the real backend,
merge the routes into the team's app.py and keep the real interaction checker there.
"""
from flask import Flask, render_template, request

app = Flask(__name__)


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/about")
def about():
    return render_template("about.html")


@app.get("/help")
def help_page():
    return render_template("help.html")


@app.get("/disclaimer")
def disclaimer():
    return render_template("disclaimer.html")


@app.post("/check")
def check_interactions():
    medications = [name.strip() for name in request.form.getlist("medications") if name.strip()]
    if len(medications) < 2:
        return render_template(
            "results.html",
            medications=medications,
            results=[],
            error="Please enter at least two medicine names.",
            preview_mode=True,
        ), 400

    # No medical interaction data is fabricated in frontend-preview mode.
    return render_template(
        "results.html",
        medications=medications,
        results=[],
        error=None,
        preview_mode=True,
    )


if __name__ == "__main__":
    app.run(debug=True)
