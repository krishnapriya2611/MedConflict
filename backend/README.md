# MedConflict – Backend Service

Python + Flask + SQLite backend for **MedConflict – Medication Interaction Reference Tool**, developed for the Advanced Python Programming mini project.

## Architecture Overview

The backend follows a modular layered architecture:

1. **API Layer (`app.py`)** – Exposes REST endpoints (`POST /api/check-interactions`, `GET /api/health`), validates JSON payloads, configures CORS headers, and maps exceptions to HTTP status codes.
2. **Formatting Layer (`result_handler.py`)** – Serializes `Interaction` objects and validation/server errors into consistent JSON responses.
3. **Business Logic Layer (`interaction_checker.py`)** – Deduplicates medication inputs using Python `set`s, generates unique unordered pairs, queries the external API or SQLite fallback, and distinguishes between *No Recorded Interaction* and *Unknown Medication Data*.
4. **External Integration Layer (`api_handler.py`)** – Connects to the documented DrugBank Clinical API v1 (`GET /drugs`, `GET /ddi`) when `DRUGBANK_API_KEY` is provided in environment variables, with timeout and error handling.
5. **Persistence Layer (`database.py`)** – Manages SQLite connections (`medications` and `drug_interactions` tables) and imports JSON datasets from `data/`.
6. **Domain Models (`models.py`)** – Defines `Medicine` and `Interaction` classes with validation, normalization, hashing, and serialization methods.

## File Reference

| File | Purpose |
| :--- | :--- |
| `app.py` | Flask application factory, routes, CORS headers, and error handlers (`http://127.0.0.1:5000`). |
| `models.py` | `Medicine` and `Interaction` OOP classes with constructors, validation, and `to_dict()` methods. |
| `database.py` | `DatabaseManager` for SQLite table creation, record insertion, parameterized lookup, connection cleanup, and JSON loading. |
| `api_handler.py` | `DrugBankAPIHandler` for documented DrugBank API calls with `requests`, timeouts, and fallback support. |
| `interaction_checker.py` | `InteractionChecker` for set-based deduplication, unique pair generation, and interaction lookup orchestration. |
| `result_handler.py` | `ResultHandler` for formatting success and error payloads into structured JSON. |
| `data/medications.json` | Local JSON reference dataset schema for known medications (empty by default). |
| `data/interactions.json` | Local JSON reference dataset schema for verified drug interactions (empty by default). |
| `requirements.txt` | Python package dependencies (`Flask`, `requests`, `python-dotenv`). |
| `.env.example` | Sample environment configuration for Flask, SQLite, and DrugBank API credentials. |

## Installation

1. Navigate to the `backend` directory:
   ```bash
   cd backend
   ```
2. (Optional) Create and activate a virtual environment:
   ```bash
   python -m venv venv
   # Windows PowerShell:
   .\venv\Scripts\Activate.ps1
   ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. (Optional) Copy `.env.example` to `.env` and add your DrugBank API key if available:
   ```bash
   copy .env.example .env
   ```

## Running the Backend

From inside the `backend` directory:

```bash
python app.py
```

The server starts on `http://127.0.0.1:5000`.

## Frontend API Handoff Contract

- **Base URL:** `http://127.0.0.1:5000`
- **CORS:** Enabled for all origins (`Access-Control-Allow-Origin: *`, `Access-Control-Allow-Methods: GET, POST, OPTIONS`, `Access-Control-Allow-Headers: Content-Type, Authorization`), supporting `http://localhost:3000`, `http://localhost:5173`, `http://127.0.0.1:*`, and `file://`.
- **Query Parameters:** None required on any endpoint.

### 1. `GET /`
Returns service status and available routes.

**Success Response (`200 OK`):**
```json
{
  "success": true,
  "service": "MedConflict Backend API",
  "status": "running",
  "endpoints": [
    { "method": "GET", "path": "/" },
    { "method": "GET", "path": "/health" },
    { "method": "GET", "path": "/api/health" },
    { "method": "POST", "path": "/api/check-interactions" }
  ]
}
```

### 2. `GET /health` & `GET /api/health`
Returns server health status, local SQLite record counts, and whether DrugBank API credentials are configured.

**Success Response (`200 OK`):**
```json
{
  "success": true,
  "status": "healthy",
  "database": {
    "medications": 0,
    "interactions": 0
  },
  "external_api": {
    "provider": "DrugBank",
    "configured": false
  }
}
```

**Error Response (`500 Internal Server Error`):**
```json
{
  "success": false,
  "error": "Failed to count database records: ...",
  "error_type": "database_error",
  "results": []
}
```

### 3. `POST /api/check-interactions`
Validates a list of medication names, removes duplicates, generates all unique pairs, and returns interaction results.

**Required Headers:**
- `Content-Type: application/json`

**Request Body Schema:**
```json
{
  "medications": ["string (at least 2 distinct valid medication names)"]
}
```

**Example Request:**
```json
{
  "medications": ["Aspirin", "Ibuprofen"]
}
```

**Success Response (`200 OK`):**
```json
{
  "success": true,
  "medications": ["Aspirin", "Ibuprofen"],
  "results": [
    {
      "drug1": "Aspirin",
      "drug2": "Ibuprofen",
      "severity": "Unknown Medication Data",
      "description": "Medication data not available in the local reference dataset for: Aspirin, Ibuprofen. No external DrugBank API credentials are configured.",
      "safety_information": "Cannot evaluate interaction because one or more medications are not present in the verified reference dataset. Do not assume this combination is safe; consult a licensed pharmacist or physician.",
      "source": "MedConflict Local Reference Database (Unverified / Missing Data)"
    }
  ]
}
```

**Error Responses:**
- `400 Bad Request` (`validation_error` / `invalid_input` / `missing_field` / `invalid_json`):
```json
{
  "success": false,
  "error": "Please provide at least two distinct valid medication names to check for interactions.",
  "error_type": "validation_error",
  "results": []
}
```
- `415 Unsupported Media Type` (`unsupported_media_type` when `Content-Type` is not `application/json`):
```json
{
  "success": false,
  "error": "Content-Type must be 'application/json'.",
  "error_type": "unsupported_media_type",
  "results": []
}
```
- `500 Internal Server Error` (`database_error` / `server_error`):
```json
{
  "success": false,
  "error": "Database error: ...",
  "error_type": "database_error",
  "results": []
}
```

## Advanced Python Concepts Demonstrated

1. **Object-Oriented Programming** – Modular separation across `DatabaseManager`, `DrugBankAPIHandler`, `InteractionChecker`, `ResultHandler`, `Medicine`, and `Interaction`.
2. **Classes and Objects** – Instantiation of `Medicine` and `Interaction` entities throughout the request pipeline.
3. **Constructors and Methods** – `__init__`, `@staticmethod`, `@classmethod`, `__eq__`, `__hash__`, `__repr__`, and context manager methods (`__enter__`, `__exit__`).
4. **Dictionaries** – Used for JSON serialization, structured API responses, drug ID caching, and database count summaries.
5. **Sets** – `Set[Medicine]` for case-insensitive duplicate removal and `Set[FrozenSet[str]]` for order-independent unique pair generation.
6. **JSON File Handling** – Safe reading and validation of `data/medications.json` and `data/interactions.json` using `json.load`.
7. **SQLite Database Connectivity** – Parameterized SQL queries, unique constraints, transaction rollbacks, and explicit connection closing via `sqlite3`.
8. **External API Integration** – Documented DrugBank Clinical API v1 (`GET /drugs`, `GET /ddi`) via `requests` with configurable timeouts and environment-variable credentials.
9. **Exception Handling** – Custom `DatabaseError` and `ExternalAPIError` classes plus handling of `ValueError`, `FileNotFoundError`, `json.JSONDecodeError`, `sqlite3.Error`, `requests.Timeout`, and `requests.RequestException`.

## Data Source & Limitations

- **No Fabricated Medical Data:** `data/medications.json` and `data/interactions.json` ship with an empty-data state (`[]`) so that no unverified or synthetic clinical claims are ever presented as real medical facts.
- **External API Requirement:** Live interaction lookups require a valid DrugBank Clinical API key (`DRUGBANK_API_KEY`). Without credentials or a populated verified dataset, the backend returns `"Unknown Medication Data"` for unrecognized medications.
- **Missing Records Are Not Proof of Safety:** Even when both medications exist in a verified dataset with no recorded interaction (`"No Recorded Interaction"`), the system explicitly warns that absence of a record does not guarantee safety.
