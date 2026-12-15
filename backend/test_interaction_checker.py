"""Automated verification tests for MedConflict local-first + RxNorm/openFDA pipeline."""

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

import requests

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from api_handler import InvalidMedicationNameError, PublicDrugAPIHandler  # noqa: E402
from app import create_app  # noqa: E402
from database import DatabaseManager  # noqa: E402
from interaction_checker import InteractionChecker  # noqa: E402
from models import Interaction, Medicine  # noqa: E402
from result_handler import ResultHandler  # noqa: E402


class TestMedConflictPipeline(unittest.TestCase):
    """Covers local-dataset, live RxNorm+openFDA, caching, unknown, and timeout cases."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self._tmpdir.name, "test_medconflict.db")
        with DatabaseManager(self.db_path) as db:
            db.initialize_tables()

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_a_local_dataset_pair_takes_priority(self) -> None:
        """(a) Pair present in local dataset returns source='local_dataset' without API calls."""
        with DatabaseManager(self.db_path) as db:
            db.insert_medication(
                Medicine("Aspirin", generic_name="aspirin", drug_class="NSAID", source="local")
            )
            db.insert_medication(
                Medicine("Warfarin", generic_name="warfarin", drug_class="Anticoagulant", source="local")
            )
            db.insert_interaction(
                Interaction(
                    drug1="Aspirin",
                    drug2="Warfarin",
                    severity="High",
                    description="Increased bleeding risk when aspirin is combined with warfarin.",
                    safety_information="Monitor closely for signs of bleeding.",
                    source="Local Clinical Reference",
                )
            )
            checker = InteractionChecker(db_manager=db, api_handler=PublicDrugAPIHandler())
            with patch.object(
                checker.api_handler, "check_pair", side_effect=AssertionError("Should not hit API")
            ):
                outcome = checker.check_interactions(["  aspirin ", "WARFARIN"])

        payload = ResultHandler.format_success_response(
            interactions=outcome["interactions"],
            medications=outcome["medications"],
            warnings=outcome["warnings"],
        )
        print("\n=== (a) LOCAL DATASET RESPONSE ===")
        print(json.dumps(payload, indent=2))

        self.assertTrue(payload["success"])
        item = payload["results"][0]
        self.assertEqual(item["source"], "local_dataset")
        self.assertEqual(item["risk_level"], "High")
        self.assertEqual(len(item["drug_details"]), 2)

    def test_b_live_public_api_interacting_pairs_and_cache(self) -> None:
        """(b) Live RxNorm + openFDA lookup for warfarin+ibuprofen and sertraline+tramadol."""
        with DatabaseManager(self.db_path) as db:
            checker = InteractionChecker(db_manager=db, api_handler=PublicDrugAPIHandler())

            outcome1 = checker.check_interactions(["warfarin", "ibuprofen"])
            payload1 = ResultHandler.format_success_response(
                interactions=outcome1["interactions"],
                medications=outcome1["medications"],
                warnings=outcome1["warnings"],
            )
            print("\n=== (b1) LIVE PUBLIC API: warfarin + ibuprofen ===")
            print(json.dumps(payload1, indent=2))

            item1 = payload1["results"][0]
            self.assertEqual(item1["source"], "public_api")
            self.assertIn(item1["risk_level"], ("High", "Moderate"))
            self.assertTrue(item1["evidence_excerpt"])
            self.assertTrue(item1["reference_url"].startswith("https://api.fda.gov/"))
            self.assertEqual(len(item1["drug_details"]), 2)
            self.assertTrue(item1["drug_details"][0]["rxcui"])

            # Repeat lookup should hit SQLite cache and NOT call requests.get
            with patch("api_handler.requests.get", side_effect=AssertionError("Cache miss!")):
                cached_outcome = checker.check_interactions(["ibuprofen", "warfarin"])
                self.assertEqual(
                    cached_outcome["interactions"][0].risk_level,
                    item1["risk_level"],
                )

            outcome2 = checker.check_interactions(["sertraline", "tramadol"])
            payload2 = ResultHandler.format_success_response(
                interactions=outcome2["interactions"],
                medications=outcome2["medications"],
                warnings=outcome2["warnings"],
            )
            print("\n=== (b2) LIVE PUBLIC API: sertraline + tramadol ===")
            print(json.dumps(payload2, indent=2))

            item2 = payload2["results"][0]
            self.assertEqual(item2["source"], "public_api")
            self.assertEqual(item2["risk_level"], "High")
            self.assertIn("serotonin", item2["evidence_excerpt"].lower())

    def test_c_live_public_api_no_cross_mention(self) -> None:
        """(c) Resolved pair with no flagged cross-mention returns risk_level='None Found'."""
        with DatabaseManager(self.db_path) as db:
            checker = InteractionChecker(db_manager=db, api_handler=PublicDrugAPIHandler())
            outcome = checker.check_interactions(["metformin", "loratadine"])

        payload = ResultHandler.format_success_response(
            interactions=outcome["interactions"],
            medications=outcome["medications"],
            warnings=outcome["warnings"],
        )
        print("\n=== (c) LIVE PUBLIC API NO CROSS-MENTION: metformin + loratadine ===")
        print(json.dumps(payload, indent=2))

        item = payload["results"][0]
        self.assertEqual(item["source"], "public_api")
        self.assertEqual(item["risk_level"], "None Found")
        self.assertEqual(len(item["drug_details"]), 2)

    def test_d_invalid_drug_and_simulated_timeout(self) -> None:
        """(d) Invalid drug name raises InvalidMedicationNameError; timeout returns Unknown."""
        with DatabaseManager(self.db_path) as db:
            checker = InteractionChecker(db_manager=db, api_handler=PublicDrugAPIHandler())
            with self.assertRaises(InvalidMedicationNameError) as ctx:
                checker.check_interactions(["notarealmedicationxyz", "ibuprofen"])
        print("\n=== (d1) INVALID DRUG NAME EXCEPTION ===")
        print(str(ctx.exception), "| suggestions:", ctx.exception.suggestions)
        self.assertEqual(ctx.exception.input_name, "notarealmedicationxyz")
        self.assertEqual(ctx.exception.suggestions, [])

        with DatabaseManager(self.db_path) as db:
            checker_timeout = InteractionChecker(
                db_manager=db, api_handler=PublicDrugAPIHandler(timeout_seconds=8.0)
            )
            with patch("api_handler.requests.get", side_effect=requests.Timeout("timed out")):
                outcome_timeout = checker_timeout.check_interactions(["warfarin", "ibuprofen"])

        payload_timeout = ResultHandler.format_success_response(
            interactions=outcome_timeout["interactions"],
            medications=outcome_timeout["medications"],
            warnings=outcome_timeout["warnings"],
        )
        print("\n=== (d2) SIMULATED NETWORK TIMEOUT ===")
        print(json.dumps(payload_timeout, indent=2))
        self.assertEqual(payload_timeout["results"][0]["risk_level"], "Unknown")
        self.assertTrue(payload_timeout.get("warnings"))

    def test_e_flask_api_and_ui_integration(self) -> None:
        """Verify /api/health and /api/check-interactions work via Flask test client."""
        app = create_app(db_path=self.db_path)
        client = app.test_client()
        health = client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        health_json = health.get_json()
        self.assertEqual(health_json["external_api"]["provider"], "RxNorm + openFDA")

        resp = client.post(
            "/api/check-interactions",
            json={"medications": ["warfarin", "ibuprofen"]},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["results"][0]["source"], "public_api")

    def test_f_paracetomol_and_paracetamol_resolution(self) -> None:
        """Verify typo 'paracetomol' raises InvalidMedicationNameError and 'paracetamol' resolves."""
        import sqlite3

        for db_file in (
            os.path.join(BACKEND_DIR, "data", "medconflict.db"),
            os.path.join(os.path.dirname(BACKEND_DIR), "MedConflict", "backend", "data", "medconflict.db"),
        ):
            if os.path.exists(db_file):
                conn = sqlite3.connect(db_file)
                has_tbl = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='api_drug_cache'"
                ).fetchone()
                if has_tbl:
                    conn.execute(
                        "DELETE FROM api_drug_cache WHERE query_key IN ('paracetomol', 'paracetamol')"
                    )
                    conn.execute(
                        "DELETE FROM api_interaction_cache WHERE drug1_normalized IN ('paracetomol', 'paracetamol') OR drug2_normalized IN ('paracetomol', 'paracetamol')"
                    )
                    conn.commit()
                conn.close()

        with DatabaseManager(self.db_path) as db:
            checker = InteractionChecker(db_manager=db, api_handler=PublicDrugAPIHandler())
            with self.assertRaises(InvalidMedicationNameError) as ctx:
                checker.check_interactions(["paracetomol", "warfarin"])
            self.assertIn("Paracetamol", ctx.exception.suggestions)

            out2 = checker.check_interactions(["paracetamol", "ibuprofen"])

        p2 = ResultHandler.format_success_response(
            interactions=out2["interactions"],
            medications=out2["medications"],
            warnings=out2["warnings"],
        )
        self.assertEqual(p2["results"][0]["drug_details"][0]["normalized_name"], "acetaminophen")
        self.assertTrue(p2["results"][0]["drug_details"][0]["purpose"])

    def test_g_strict_exact_only_policy(self) -> None:
        """Verify paracetomol+cetirizine, paracetamol+cetirizine, and asdfghjk+warfarin via API."""
        app = create_app(db_path=self.db_path)
        client = app.test_client()

        r1 = client.post(
            "/api/check-interactions",
            json={"medications": ["paracetomol", "cetirizine"]},
        )
        j1 = r1.get_json()
        print("\n=== (g1) paracetomol + cetirizine ===")
        print(f"HTTP {r1.status_code}:", json.dumps(j1, indent=2))
        self.assertEqual(r1.status_code, 400)
        self.assertEqual(j1["error"], "invalid_medication_name")
        self.assertEqual(j1["invalid_input"], "paracetomol")
        self.assertIn("Paracetamol", j1["suggestions"])

        r2 = client.post(
            "/api/check-interactions",
            json={"medications": ["paracetamol", "cetirizine"]},
        )
        j2 = r2.get_json()
        print("\n=== (g2) paracetamol + cetirizine ===")
        print(f"HTTP {r2.status_code}:", json.dumps(j2, indent=2))
        self.assertEqual(r2.status_code, 200)
        details2 = j2["results"][0]["drug_details"]
        self.assertEqual(details2[0]["normalized_name"], "acetaminophen")
        self.assertEqual(details2[0]["display_name"], "Paracetamol (Acetaminophen)")
        self.assertEqual(details2[1]["normalized_name"], "cetirizine")
        self.assertEqual(details2[1]["display_name"], "Cetirizine")

        html_resp = client.post(
            "/check",
            data={"medications": ["paracetamol", "cetirizine"]},
        )
        if html_resp.status_code == 200:
            html_body = html_resp.get_data(as_text=True)
            self.assertIn("Paracetamol (Acetaminophen)", html_body)
            self.assertIn("RxCUI: 161", html_body)

        r3 = client.post(
            "/api/check-interactions",
            json={"medications": ["asdfghjk", "warfarin"]},
        )
        j3 = r3.get_json()
        print("\n=== (g3) asdfghjk + warfarin ===")
        print(f"HTTP {r3.status_code}:", json.dumps(j3, indent=2))
        self.assertEqual(r3.status_code, 400)
        self.assertEqual(j3["error"], "invalid_medication_name")
        self.assertEqual(j3["invalid_input"], "asdfghjk")
        self.assertEqual(j3["suggestions"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
