# MedConflict frontend

A responsive, multi-page Flask/Jinja frontend with a soft sage, warm cream and muted olive colour palette.

## Pages and features

- `templates/index.html` — homepage and medicine entry form
- `templates/about.html` — project overview and objectives
- `templates/help.html` — usage instructions and FAQs
- `templates/disclaimer.html` — medical limitations and safety information
- `templates/results.html` — results layout for data returned by the backend
- `static/css/style.css` — shared responsive styling
- `static/js/script.js` — add/remove medicine fields, mobile navigation and client-side validation

The medicine form supports 2–10 entries, prevents blank submissions, and submits repeated fields named `medications`.

## Preview the frontend before the backend exists

This project includes `preview_app.py`, a temporary Flask app so you can open and test all frontend pages before your team creates the real backend or Git repository.

1. Open this folder in VS Code.
2. Open **Terminal → New Terminal**.
3. Install Flask:

   ```bash
   pip install -r requirements.txt
   ```

4. Start the preview server:

   ```bash
   python preview_app.py
   ```

5. Open `http://127.0.0.1:5000` in your browser.

The preview app supports `/`, `/about`, `/help`, `/disclaimer` and `/check`. Submitting medicines displays the results-page layout and a clear preview-only notice. It deliberately does **not** invent medication interaction results.

## When the team builds the real backend

Do not use `preview_app.py` as the final backend. Copy the `templates` and `static` folders into the team's main project beside its real `app.py`. Merge folders rather than deleting existing files. Integrate the routes and connect `/check` to the real interaction checker/API/database.

The templates currently expect these Flask endpoint names: `index`, `about`, `help`, `disclaimer`, and `check_interactions`. The real check route can read submitted names with `request.form.getlist("medications")` and render `results.html` with `medications`, `results`, and optionally `error`.

The results template can display result dictionaries with fields such as `drug_a`, `drug_b`, `severity`, `description`, `recommendation`, and `source`. Match these names to the actual backend response during integration.

## Medical safety

The frontend is an interface only. Interaction data must come from a validated project reference source or backend service. An empty result must not be presented as proof that a combination is safe. The tool must not replace advice from a doctor or pharmacist.
