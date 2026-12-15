"""Core interaction checking logic for MedConflict.

Demonstrates:
- Sets for duplicate removal and unique unordered pair generation
- Dictionaries for lookup summaries and warning tracking
- Integration of OOP models (Medicine, Interaction), SQLite, and external API
- Clear distinction between no recorded interaction and unknown medication data
"""

from itertools import combinations
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple

from api_handler import PublicDrugAPIHandler
from database import DatabaseManager
from models import Interaction, Medicine


class InteractionChecker:
    """Coordinates validation, deduplication, pair generation, and lookup."""

    def __init__(
        self,
        db_manager: DatabaseManager,
        api_handler: Optional[PublicDrugAPIHandler] = None,
    ) -> None:
        """Initialize the checker with a DatabaseManager and optional API handler."""
        self.db_manager: DatabaseManager = db_manager
        self.api_handler: PublicDrugAPIHandler = api_handler or PublicDrugAPIHandler()

    @staticmethod
    def deduplicate_medications(raw_medications: List[Any]) -> List[Medicine]:
        """Validate and remove duplicate medicine names using a Python set.

        Preserves the first-seen display order while using a set of Medicine
        objects (hashed by normalized lowercase name) to eliminate duplicates.
        """
        if not isinstance(raw_medications, list):
            raise ValueError("'medications' must be a list of medicine names.")

        seen_medicines: Set[Medicine] = set()
        unique_medicines: List[Medicine] = []

        for raw_name in raw_medications:
            medicine = Medicine(raw_name)
            if medicine not in seen_medicines:
                seen_medicines.add(medicine)
                unique_medicines.append(medicine)

        if len(unique_medicines) < 2:
            raise ValueError(
                "Please provide at least two distinct valid medication names "
                "to check for interactions."
            )

        return unique_medicines

    @staticmethod
    def generate_unique_pairs(
        medicines: List[Medicine],
    ) -> List[Tuple[Medicine, Medicine]]:
        """Generate all unique unordered pairs of medications using sets."""
        seen_pairs: Set[FrozenSet[str]] = set()
        unique_pairs: List[Tuple[Medicine, Medicine]] = []

        for med_a, med_b in combinations(medicines, 2):
            pair_key: FrozenSet[str] = frozenset(
                {med_a.normalized_name, med_b.normalized_name}
            )
            if pair_key not in seen_pairs:
                seen_pairs.add(pair_key)
                unique_pairs.append((med_a, med_b))

        return unique_pairs

    def _build_local_drug_details(
        self, med_a: Medicine, med_b: Medicine
    ) -> List[Dict[str, Any]]:
        """Build drug_details entries from the local medications table."""
        details: List[Dict[str, Any]] = []
        for med in (med_a, med_b):
            stored = self.db_manager.get_medication(med.name)
            if stored is not None:
                purpose = (
                    f"{stored.drug_class} (local reference dataset)"
                    if stored.drug_class
                    else "Listed in local reference dataset."
                )
                norm = stored.generic_name or stored.normalized_name
                details.append(
                    {
                        "input_name": med.name,
                        "normalized_name": norm,
                        "display_name": PublicDrugAPIHandler.format_display_name(
                            med.name, norm
                        ),
                        "rxcui": "",
                        "purpose": purpose,
                    }
                )
            else:
                details.append(
                    {
                        "input_name": med.name,
                        "normalized_name": med.normalized_name,
                        "display_name": PublicDrugAPIHandler.format_display_name(
                            med.name, med.normalized_name
                        ),
                        "rxcui": "",
                        "purpose": "",
                    }
                )
        return details

    def _build_missing_record_result(
        self, med_a: Medicine, med_b: Medicine, api_note: Optional[str] = None
    ) -> Interaction:
        """Build an Unknown result when public API resolution fails or times out."""
        drug_details = self._build_local_drug_details(med_a, med_b)
        if api_note:
            description = (
                f"Unable to evaluate interaction between {med_a.name} and "
                f"{med_b.name} via public APIs: {api_note}"
            )
            return Interaction(
                drug1=med_a.name,
                drug2=med_b.name,
                severity="Unknown",
                description=description,
                safety_information=(
                    "Automated risk classification from FDA label text is informational "
                    "and could not be completed due to an API error or timeout. "
                    "Consult a licensed pharmacist or physician."
                ),
                source="public_api",
                status="api_error",
                risk_level="Unknown",
                summary=description,
                drug_details=drug_details,
                evidence_excerpt="",
                reference_url="",
            )

        known_a = self.db_manager.medication_exists(med_a.name)
        known_b = self.db_manager.medication_exists(med_b.name)

        unknown_names: List[str] = []
        if not known_a:
            unknown_names.append(med_a.name)
        if not known_b:
            unknown_names.append(med_b.name)

        unknown_str = ", ".join(unknown_names) if unknown_names else f"{med_a.name}, {med_b.name}"
        description = (
            f"Medication data could not be resolved in the local dataset or public "
            f"APIs for: {unknown_str}."
        )
        return Interaction(
            drug1=med_a.name,
            drug2=med_b.name,
            severity="Unknown",
            description=description,
            safety_information=(
                "Cannot evaluate interaction because one or more medications could "
                "not be resolved. Do not assume this combination is safe; consult a "
                "licensed pharmacist or physician."
            ),
            source="public_api",
            status="unknown_medication",
            risk_level="Unknown",
            summary=description,
            drug_details=drug_details,
            evidence_excerpt="",
            reference_url="",
        )

    def check_interactions(self, raw_medications: List[Any]) -> Dict[str, Any]:
        """Run local-first interaction check with public API fallback."""
        unique_medications = self.deduplicate_medications(raw_medications)
        pairs = self.generate_unique_pairs(unique_medications)

        results: List[Interaction] = []
        warnings: List[str] = []

        for med_a, med_b in pairs:
            api_error: Optional[str] = None
            interaction: Optional[Interaction] = self.db_manager.get_interaction(
                med_a.name, med_b.name
            )

            if interaction is not None:
                if not interaction.drug_details:
                    interaction.drug_details = self._build_local_drug_details(
                        med_a, med_b
                    )
            else:
                interaction, api_error = self.api_handler.check_pair(
                    med_a.name, med_b.name, db_manager=self.db_manager
                )
                if api_error:
                    warnings.append(api_error)

            if interaction is None:
                interaction = self._build_missing_record_result(
                    med_a, med_b, api_note=api_error
                )

            results.append(interaction)

        return {
            "medications": [med.name for med in unique_medications],
            "pairs_checked": len(pairs),
            "interactions": results,
            "warnings": warnings,
        }
