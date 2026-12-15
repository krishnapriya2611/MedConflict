"""SQLite database management and JSON dataset loader for MedConflict.

Demonstrates:
- SQLite database connectivity (sqlite3)
- Table creation, insertion, parameterized search/retrieval, and proper connection closing
- JSON file reading and exception handling (FileNotFoundError, json.JSONDecodeError)
- Object-Relational mapping to Medicine and Interaction models
"""

import json
import os
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from models import Interaction, Medicine


class DatabaseError(Exception):
    """Raised when a SQLite database operation fails."""


class DatabaseManager:
    """Manages SQLite connections, schema initialization, and CRUD operations."""

    def __init__(self, db_path: str) -> None:
        """Initialize the manager with the target SQLite database path."""
        self.db_path: str = db_path
        self._connection: Optional[sqlite3.Connection] = None

    def connect(self) -> sqlite3.Connection:
        """Open a SQLite database connection if not already open."""
        try:
            db_dir = os.path.dirname(os.path.abspath(self.db_path))
            if db_dir:
                os.makedirs(db_dir, exist_ok=True)
            if self._connection is None:
                self._connection = sqlite3.connect(self.db_path)
                self._connection.row_factory = sqlite3.Row
            return self._connection
        except sqlite3.Error as exc:
            raise DatabaseError(f"Failed to connect to SQLite database: {exc}") from exc

    def close(self) -> None:
        """Close the active SQLite connection if open."""
        if self._connection is not None:
            try:
                self._connection.close()
            except sqlite3.Error as exc:
                raise DatabaseError(f"Failed to close SQLite database: {exc}") from exc
            finally:
                self._connection = None

    def __enter__(self) -> "DatabaseManager":
        self.connect()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def initialize_tables(self) -> None:
        """Create medications and drug_interactions tables if they do not exist."""
        conn = self.connect()
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS medications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    normalized_name TEXT NOT NULL UNIQUE,
                    generic_name TEXT DEFAULT '',
                    drug_class TEXT DEFAULT '',
                    source TEXT DEFAULT '',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS drug_interactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    drug1 TEXT NOT NULL,
                    drug2 TEXT NOT NULL,
                    drug1_normalized TEXT NOT NULL,
                    drug2_normalized TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    description TEXT NOT NULL,
                    safety_information TEXT NOT NULL,
                    source TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(drug1_normalized, drug2_normalized)
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS api_drug_cache (
                    query_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS api_interaction_cache (
                    drug1_normalized TEXT NOT NULL,
                    drug2_normalized TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (drug1_normalized, drug2_normalized)
                )
                """
            )
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            raise DatabaseError(f"Failed to initialize tables: {exc}") from exc

    def insert_medication(self, medicine: Medicine) -> bool:
        """Insert or ignore a Medicine record. Returns True if a new row was inserted."""
        conn = self.connect()
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR IGNORE INTO medications (
                    name, normalized_name, generic_name, drug_class, source
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    medicine.name,
                    medicine.normalized_name,
                    medicine.generic_name,
                    medicine.drug_class,
                    medicine.source,
                ),
            )
            conn.commit()
            return cursor.rowcount > 0
        except sqlite3.Error as exc:
            conn.rollback()
            raise DatabaseError(
                f"Failed to insert medication '{medicine.name}': {exc}"
            ) from exc

    @staticmethod
    def _canonical_pair(drug1: str, drug2: str) -> Tuple[str, str]:
        """Return a sorted (drug_a, drug_b) tuple of lowercase normalized names."""
        a = drug1.strip().lower()
        b = drug2.strip().lower()
        return (a, b) if a <= b else (b, a)

    def insert_interaction(self, interaction: Interaction) -> bool:
        """Insert or ignore a drug interaction record. Returns True if inserted."""
        conn = self.connect()
        norm1, norm2 = self._canonical_pair(interaction.drug1, interaction.drug2)
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR IGNORE INTO drug_interactions (
                    drug1, drug2, drug1_normalized, drug2_normalized,
                    severity, description, safety_information, source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    interaction.drug1,
                    interaction.drug2,
                    norm1,
                    norm2,
                    interaction.severity,
                    interaction.description,
                    interaction.safety_information,
                    interaction.source,
                ),
            )
            conn.commit()
            return cursor.rowcount > 0
        except sqlite3.Error as exc:
            conn.rollback()
            raise DatabaseError(
                f"Failed to insert interaction '{interaction.drug1}' + "
                f"'{interaction.drug2}': {exc}"
            ) from exc

    def get_medication(self, name: str) -> Optional[Medicine]:
        """Retrieve a Medicine by case-insensitive name, or None if not found."""
        conn = self.connect()
        normalized = name.strip().lower()
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT name, generic_name, drug_class, source
                FROM medications
                WHERE normalized_name = ? OR LOWER(generic_name) = ?
                LIMIT 1
                """,
                (normalized, normalized),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            return Medicine(
                name=row["name"],
                generic_name=row["generic_name"] or "",
                drug_class=row["drug_class"] or "",
                source=row["source"] or "",
            )
        except sqlite3.Error as exc:
            raise DatabaseError(f"Failed to search medication '{name}': {exc}") from exc

    def medication_exists(self, name: str) -> bool:
        """Return True if the medication exists in the local medications table."""
        return self.get_medication(name) is not None

    def get_interaction(self, drug1: str, drug2: str) -> Optional[Interaction]:
        """Search for an interaction between drug1 and drug2 (order-independent)."""
        conn = self.connect()
        norm1, norm2 = self._canonical_pair(drug1, drug2)
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT drug1, drug2, severity, description, safety_information, source
                FROM drug_interactions
                WHERE (drug1_normalized = ? AND drug2_normalized = ?)
                   OR (drug1_normalized = ? AND drug2_normalized = ?)
                LIMIT 1
                """,
                (norm1, norm2, norm2, norm1),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            raw_source = (row["source"] or "").strip()
            reference_url = (
                raw_source if raw_source.startswith(("http://", "https://")) else ""
            )
            return Interaction(
                drug1=drug1,
                drug2=drug2,
                severity=row["severity"],
                description=row["description"],
                safety_information=row["safety_information"],
                source="local_dataset",
                status="recorded",
                risk_level=row["severity"],
                summary=row["description"],
                reference_url=reference_url,
            )
        except sqlite3.Error as exc:
            raise DatabaseError(
                f"Failed to query interaction for '{drug1}' and '{drug2}': {exc}"
            ) from exc

    def get_cached_drug(self, query_key: str) -> Optional[Dict[str, Any]]:
        """Retrieve a cached public API drug resolution record by normalized query."""
        conn = self.connect()
        key = query_key.strip().lower()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT payload_json FROM api_drug_cache WHERE query_key = ? LIMIT 1",
                (key,),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            data = json.loads(row["payload_json"])
            return data if isinstance(data, dict) else None
        except (sqlite3.Error, json.JSONDecodeError):
            return None

    def save_cached_drug(self, query_key: str, payload: Dict[str, Any]) -> None:
        """Persist a resolved public API drug record in SQLite cache."""
        conn = self.connect()
        key = query_key.strip().lower()
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO api_drug_cache (query_key, payload_json)
                VALUES (?, ?)
                """,
                (key, json.dumps(payload)),
            )
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            raise DatabaseError(f"Failed to cache drug '{query_key}': {exc}") from exc

    def get_cached_interaction(
        self, drug1: str, drug2: str
    ) -> Optional[Dict[str, Any]]:
        """Retrieve a cached public API interaction result for a drug pair."""
        conn = self.connect()
        norm1, norm2 = self._canonical_pair(drug1, drug2)
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT payload_json FROM api_interaction_cache
                WHERE drug1_normalized = ? AND drug2_normalized = ?
                LIMIT 1
                """,
                (norm1, norm2),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            data = json.loads(row["payload_json"])
            return data if isinstance(data, dict) else None
        except (sqlite3.Error, json.JSONDecodeError):
            return None

    def save_cached_interaction(
        self, drug1: str, drug2: str, payload: Dict[str, Any]
    ) -> None:
        """Persist a public API interaction result for a drug pair."""
        conn = self.connect()
        norm1, norm2 = self._canonical_pair(drug1, drug2)
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO api_interaction_cache (
                    drug1_normalized, drug2_normalized, payload_json
                ) VALUES (?, ?, ?)
                """,
                (norm1, norm2, json.dumps(payload)),
            )
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            raise DatabaseError(
                f"Failed to cache interaction '{drug1}' + '{drug2}': {exc}"
            ) from exc

    def get_counts(self) -> Dict[str, int]:
        """Return record counts for medications and drug_interactions tables."""
        conn = self.connect()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) AS cnt FROM medications")
            med_count = int(cursor.fetchone()["cnt"])
            cursor.execute("SELECT COUNT(*) AS cnt FROM drug_interactions")
            int_count = int(cursor.fetchone()["cnt"])
            return {"medications": med_count, "interactions": int_count}
        except sqlite3.Error as exc:
            raise DatabaseError(f"Failed to count database records: {exc}") from exc

    @staticmethod
    def _read_json_file(file_path: str, expected_key: str) -> List[Dict[str, Any]]:
        """Read a JSON file safely and return the list under expected_key."""
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"JSON data file not found: {file_path}")

        try:
            with open(file_path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON syntax in '{file_path}': {exc}") from exc
        except OSError as exc:
            raise OSError(f"Could not read file '{file_path}': {exc}") from exc

        if isinstance(payload, dict):
            records = payload.get(expected_key, [])
        elif isinstance(payload, list):
            records = payload
        else:
            raise ValueError(
                f"Unexpected JSON root type in '{file_path}': expected dict or list."
            )

        if not isinstance(records, list):
            raise ValueError(
                f"Key '{expected_key}' in '{file_path}' must contain a JSON array."
            )

        return records

    def load_from_json(
        self, medications_path: str, interactions_path: str
    ) -> Dict[str, Any]:
        """Import medications and interactions from JSON files into SQLite.

        Returns a summary dictionary with inserted counts and any non-fatal warnings.
        """
        summary: Dict[str, Any] = {
            "medications_inserted": 0,
            "interactions_inserted": 0,
            "warnings": [],
        }

        try:
            med_records = self._read_json_file(medications_path, "medications")
            for record in med_records:
                if not isinstance(record, dict) or "name" not in record:
                    summary["warnings"].append("Skipped malformed medication entry.")
                    continue
                med = Medicine(
                    name=record["name"],
                    generic_name=record.get("generic_name", ""),
                    drug_class=record.get("drug_class", ""),
                    source=record.get("source", ""),
                )
                if self.insert_medication(med):
                    summary["medications_inserted"] += 1
        except (FileNotFoundError, ValueError, OSError) as exc:
            summary["warnings"].append(f"Medications JSON load warning: {exc}")

        try:
            int_records = self._read_json_file(interactions_path, "interactions")
            for record in int_records:
                required_keys = {
                    "drug1",
                    "drug2",
                    "severity",
                    "description",
                    "safety_information",
                    "source",
                }
                if not isinstance(record, dict) or not required_keys.issubset(
                    record.keys()
                ):
                    summary["warnings"].append("Skipped malformed interaction entry.")
                    continue
                interaction = Interaction.from_dict(record)
                if self.insert_interaction(interaction):
                    summary["interactions_inserted"] += 1
        except (FileNotFoundError, ValueError, OSError) as exc:
            summary["warnings"].append(f"Interactions JSON load warning: {exc}")

        return summary
