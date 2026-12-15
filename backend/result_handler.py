"""Structured JSON response formatting for MedConflict.

Demonstrates:
- Dictionary construction for API response payloads
- Converting OOP Interaction objects into JSON-serializable structures
"""

from typing import Any, Dict, List, Optional

from models import Interaction


class ResultHandler:
    """Formats interaction check results and errors into structured JSON dicts."""

    @staticmethod
    def format_interaction(interaction: Interaction) -> Dict[str, Any]:
        """Format a single Interaction object into the standard API result dict."""
        return {
            "drug1": interaction.drug1,
            "drug2": interaction.drug2,
            "severity": interaction.severity,
            "description": interaction.description,
            "safety_information": interaction.safety_information,
            "source": interaction.source,
            "risk_level": interaction.risk_level or interaction.severity,
            "summary": interaction.summary or interaction.description,
            "drug_details": interaction.drug_details,
            "evidence_excerpt": interaction.evidence_excerpt,
            "reference_url": interaction.reference_url,
        }

    @classmethod
    def format_success_response(
        cls,
        interactions: List[Interaction],
        medications: Optional[List[str]] = None,
        warnings: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Build the complete JSON success payload for POST /api/check-interactions."""
        formatted_results = [
            cls.format_interaction(item) for item in interactions
        ]

        response: Dict[str, Any] = {
            "success": True,
            "results": formatted_results,
        }

        if medications is not None:
            response["medications"] = medications
        if warnings:
            response["warnings"] = warnings

        return response

    @staticmethod
    def format_error_response(
        message: str, error_type: str = "validation_error"
    ) -> Dict[str, Any]:
        """Build a structured JSON error payload."""
        return {
            "success": False,
            "error": message,
            "error_type": error_type,
            "results": [],
        }
