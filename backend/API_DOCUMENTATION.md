# MedConflict Backend – API Endpoint Documentation

**Base URL:** `http://127.0.0.1:5000`  
**Backend Entry Point:** `backend/app.py`  
**CORS Policy:** Enabled for all origins (`Access-Control-Allow-Origin: *`, `Access-Control-Allow-Methods: GET, POST, OPTIONS`, `Access-Control-Allow-Headers: Content-Type, Authorization`), compatible with `http://localhost:3000`, `http://localhost:5173`, `http://127.0.0.1:*`, and `file://`.

---

## Table of Contents
1. [Implemented Endpoints (Module-Wise)](#1-implemented-endpoints-module-wise)
   - [Module A: Service Discovery (`app.py` – `index`)](#module-a-service-discovery)
   - [Module B: System Health & Readiness (`app.py` + `database.py` + `api_handler.py`)](#module-b-system-health--readiness)
   - [Module C: Medication Interaction Analysis (`app.py` + `interaction_checker.py` + `result_handler.py`)](#module-c-medication-interaction-analysis)
2. [CRUD Operations & Missing Endpoints Analysis](#2-crud-operations--missing-endpoints-analysis)
3. [Global Error Handling](#3-global-error-handling)
4. [Postman Testing Guide](#4-postman-testing-guide)

---

## 1. Implemented Endpoints (Module-Wise)

### Module A: Service Discovery
Implemented in `backend/app.py` (`index`).

#### `GET /`
- **API Endpoint URL:** `http://127.0.0.1:5000/`
- **HTTP Method:** `GET` (also supports `OPTIONS` for CORS preflight)
- **Purpose:** Returns a lightweight JSON status confirming the Flask API is running and lists all available endpoints so loading `http://127.0.0.1:5000/` in a browser does not return a `404`.
- **Required Parameters:** None
- **Required Request Body:** None
- **Expected Success Response (`200 OK`):**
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
- **Possible Error Responses:**
  - `405 Method Not Allowed` if called with `POST`, `PUT`, `PATCH`, or `DELETE`:
    ```json
    {
      "success": false,
      "error": "HTTP method not allowed for this endpoint.",
      "error_type": "method_not_allowed",
      "results": []
    }
    ```

---

### Module B: System Health & Readiness
Implemented in `backend/app.py` (`health_check`), querying `DatabaseManager.get_counts()` (`database.py`) and `DrugBankAPIHandler.is_configured()` (`api_handler.py`).

#### `GET /health` and `GET /api/health`
- **API Endpoint URL:**
  - `http://127.0.0.1:5000/health`
  - `http://127.0.0.1:5000/api/health`
- **HTTP Method:** `GET` (also supports `OPTIONS` for CORS preflight)
- **Purpose:** Verifies SQLite database connectivity, reports loaded medication and interaction record counts, and indicates whether an external DrugBank API key (`DRUGBANK_API_KEY`) is configured.
- **Required Parameters:** None
- **Required Request Body:** None
- **Expected Success Response (`200 OK`):**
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
- **Possible Error Responses:**
  - `500 Internal Server Error` (`database_error` if SQLite cannot be queried):
    ```json
    {
      "success": false,
      "error": "Failed to count database records: ...",
      "error_type": "database_error",
      "results": []
    }
    ```
  - `405 Method Not Allowed` if called with non-GET methods.

---

### Module C: Medication Interaction Analysis
Implemented in `backend/app.py` (`check_interactions`), orchestrating `Medicine` & `Interaction` (`models.py`), `InteractionChecker` (`interaction_checker.py`), `DrugBankAPIHandler` (`api_handler.py`), `DatabaseManager` (`database.py`), and `ResultHandler` (`result_handler.py`).

#### `POST /api/check-interactions`
- **API Endpoint URL:** `http://127.0.0.1:5000/api/check-interactions`
- **HTTP Method:** `POST` (`OPTIONS` also supported for CORS preflight returning `200 OK` with `{"success": true}`)
- **Purpose:** Accepts two or more medication names, validates each name, removes case-insensitive duplicates using Python `set`s, generates all unique unordered medication pairs, checks each pair against the DrugBank API (if configured) and local SQLite database, and returns structured interaction results.
- **Required Parameters:**
  - **Path / Query Parameters:** None
  - **Required Header:** `Content-Type: application/json`
- **Required Request Body (JSON):**
  ```json
  {
    "medications": ["Aspirin", "Ibuprofen"]
  }
  ```
  - `medications`: Non-empty JSON array of at least **2 distinct** valid medication name strings (minimum 2 characters each, must contain at least one letter, allowed characters: letters, digits, spaces, `-`, `(`, `)`, `/`, `.`).

- **Expected Success Response (`200 OK`):**
  - **When medication data is missing in local dataset and no DrugBank key is configured:**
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
  - **When both medications exist in a verified dataset and an interaction record is found:**
    ```json
    {
      "success": true,
      "medications": ["Medicine A", "Medicine B"],
      "results": [
        {
          "drug1": "Medicine A",
          "drug2": "Medicine B",
          "severity": "Source-provided severity",
          "description": "Actual interaction description from verified source",
          "safety_information": "Actual safety information from verified source",
          "source": "Verified Data Source"
        }
      ]
    }
    ```
  - **When both medications exist in a verified dataset and no interaction is recorded between them:**
    ```json
    {
      "success": true,
      "medications": ["Medicine A", "Medicine B"],
      "results": [
        {
          "drug1": "Medicine A",
          "drug2": "Medicine B",
          "severity": "No Recorded Interaction",
          "description": "No interaction record found between Medicine A and Medicine B in the available reference database.",
          "safety_information": "Absence of a recorded interaction in this reference dataset does not prove that combining these medications is safe. Always verify with a licensed healthcare professional.",
          "source": "MedConflict Local Reference Database"
        }
      ]
    }
    ```
  - Note: If the external API fails or times out during lookup, a top-level `"warnings": [...]` array is included while still falling back to SQLite.

- **Possible Error Responses & Status Codes:**

| HTTP Status | `error_type` | Trigger Condition | Sample JSON Response |
| :--- | :--- | :--- | :--- |
| `400 Bad Request` | `invalid_json` | Malformed JSON syntax in request body | `{"success": false, "error": "Invalid JSON payload in request body.", "error_type": "invalid_json", "results": []}` |
| `400 Bad Request` | `invalid_request` | Request body is not a JSON object (e.g. a JSON array) | `{"success": false, "error": "Request body must be a JSON object with a 'medications' list.", "error_type": "invalid_request", "results": []}` |
| `400 Bad Request` | `missing_field` | `"medications"` key is missing | `{"success": false, "error": "Missing required field: 'medications'.", "error_type": "missing_field", "results": []}` |
| `400 Bad Request` | `invalid_input` | `"medications"` is empty or not a list | `{"success": false, "error": "'medications' must be a non-empty list of medicine names.", "error_type": "invalid_input", "results": []}` |
| `400 Bad Request` | `validation_error` | Fewer than 2 distinct valid medicines, non-string item, or invalid characters (e.g. `"12345"`) | `{"success": false, "error": "Please provide at least two distinct valid medication names to check for interactions.", "error_type": "validation_error", "results": []}` |
| `415 Unsupported Media Type` | `unsupported_media_type` | Missing or non-`application/json` `Content-Type` header | `{"success": false, "error": "Content-Type must be 'application/json'.", "error_type": "unsupported_media_type", "results": []}` |
| `405 Method Not Allowed` | `method_not_allowed` | Using `GET`, `PUT`, `PATCH`, or `DELETE` on `/api/check-interactions` | `{"success": false, "error": "HTTP method not allowed for this endpoint.", "error_type": "method_not_allowed", "results": []}` |
| `500 Internal Server Error` | `database_error` | SQLite failure during lookup | `{"success": false, "error": "Database error: ...", "error_type": "database_error", "results": []}` |
| `500 Internal Server Error` | `server_error` | Unexpected unhandled exception | `{"success": false, "error": "Unexpected server error: ...", "error_type": "server_error", "results": []}` |

---

## 2. CRUD Operations & Missing Endpoints Analysis

### Implemented vs. Not Required
- **Implemented HTTP Endpoints:**
  - `GET /` (Service info & route list)
  - `GET /health` & `GET /api/health` (Readiness & database counts)
  - `POST /api/check-interactions` (Interaction checking)
  - `OPTIONS` preflight on all routes
- **SQLite Layer CRUD (`database.py`):**
  - **Create:** `initialize_tables()`, `insert_medication()`, `insert_interaction()`, `load_from_json()`
  - **Read:** `get_medication()`, `medication_exists()`, `get_interaction()`, `get_counts()`
- **Missing / Intentionally Unimplemented HTTP Endpoints (`PUT`, `PATCH`, `DELETE`):**
  - There are **no** `PUT`, `PATCH`, or `DELETE` HTTP endpoints for modifying or deleting medications/interactions.
  - **Reason:** Per the MedConflict project requirements, the application is a **read-only medication interaction reference tool** backed by a verified local dataset (`data/*.json`) or external DrugBank API. Exposing unauthenticated write/delete endpoints is outside the project scope and could compromise reference data integrity.
  - **Conclusion:** All endpoints required by the MedConflict project specification are implemented and operational.

---

## 3. Global Error Handling

Any unregistered route or unsupported HTTP method returns consistent JSON rather than HTML:
- **Unknown Route (`404 Not Found`):**
  ```json
  {
    "success": false,
    "error": "Requested API endpoint was not found.",
    "error_type": "not_found",
    "results": []
  }
  ```
- **Disallowed Method (`405 Method Not Allowed`):**
  ```json
  {
    "success": false,
    "error": "HTTP method not allowed for this endpoint.",
    "error_type": "method_not_allowed",
    "results": []
  }
  ```

---

## 4. Postman Testing Guide

Start the backend first:
```powershell
cd backend
python app.py
```

### Postman Request 1: Service Root (`GET /`)
- **Method:** `GET`
- **URL:** `http://127.0.0.1:5000/`
- **Headers:** None required
- **Body:** None
- **Expected Status:** `200 OK`

### Postman Request 2: Health Check (`GET /api/health` or `GET /health`)
- **Method:** `GET`
- **URL:** `http://127.0.0.1:5000/api/health`
- **Headers:** None required
- **Body:** None
- **Expected Status:** `200 OK`

### Postman Request 3: Check Interactions – Valid Input (`POST /api/check-interactions`)
- **Method:** `POST`
- **URL:** `http://127.0.0.1:5000/api/check-interactions`
- **Headers:**
  - `Content-Type: application/json`
- **Body (raw → JSON):**
  ```json
  {
    "medications": ["Aspirin", "Ibuprofen", "Metformin"]
  }
  ```
- **Expected Status:** `200 OK` (returns 3 unique pairs in `results`)

### Postman Request 4: Check Interactions – Duplicate Removal (`POST /api/check-interactions`)
- **Method:** `POST`
- **URL:** `http://127.0.0.1:5000/api/check-interactions`
- **Headers:**
  - `Content-Type: application/json`
- **Body (raw → JSON):**
  ```json
  {
    "medications": ["Aspirin", "aspirin", "Ibuprofen"]
  }
  ```
- **Expected Status:** `200 OK` (deduplicates `"Aspirin"` and `"aspirin"`, returns 1 pair)

### Postman Request 5: Check Interactions – Validation Error (`POST /api/check-interactions`)
- **Method:** `POST`
- **URL:** `http://127.0.0.1:5000/api/check-interactions`
- **Headers:**
  - `Content-Type: application/json`
- **Body (raw → JSON):**
  ```json
  {
    "medications": ["Aspirin"]
  }
  ```
- **Expected Status:** `400 Bad Request` (`error_type: "validation_error"`)

### Postman Request 6: Check Interactions – Invalid Medicine Name (`POST /api/check-interactions`)
- **Method:** `POST`
- **URL:** `http://127.0.0.1:5000/api/check-interactions`
- **Headers:**
  - `Content-Type: application/json`
- **Body (raw → JSON):**
  ```json
  {
    "medications": ["12345", "Aspirin"]
  }
  ```
- **Expected Status:** `400 Bad Request` (`error_type: "validation_error"`)
