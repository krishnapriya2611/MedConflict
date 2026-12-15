"""Data models for MedConflict using Object-Oriented Programming.

Demonstrates:
- Classes and objects (Medicine, Interaction)
- Constructors (__init__) and instance/static methods
- Dictionaries for structured representation
- Special methods (__eq__, __hash__, __repr__) for set compatibility
"""

import re
from typing import Any, Dict, FrozenSet, List, Optional


class Medicine:
    """Represents a medication entity with normalization and validation."""

    _VALID_NAME_PATTERN = re.compile(r"^[A-Za-z0-9\s\-\(\)/\.]+$")

    def __init__(
        self,
        name: str,
        generic_name: str = "",
        drug_class: str = "",
        source: str = "",
    ) -> None:
        """Initialize a Medicine object after validating and normalizing its name."""
        cleaned_name = self.validate_name(name)
        self.name: str = cleaned_name
        self.normalized_name: str = cleaned_name.lower()
        self.generic_name: str = (generic_name or "").strip()
        self.drug_class: str = (drug_class or "").strip()
        self.source: str = (source or "").strip()

    @staticmethod
    def validate_name(name: object) -> str:
        """Validate a raw medicine name and return its normalized string form.

        Raises:
            ValueError: If the name is not a valid non-empty medicine name.
        """
        if not isinstance(name, str):
            raise ValueError("Medicine name must be a text string.")

        cleaned = " ".join(name.strip().split())
        if not cleaned:
            raise ValueError("Medicine name cannot be empty.")

        if len(cleaned) < 2:
            raise ValueError(
                f"Medicine name '{cleaned}' is too short (minimum 2 characters)."
            )

        if not any(ch.isalpha() for ch in cleaned):
            raise ValueError(
                f"Medicine name '{cleaned}' must contain at least one letter."
            )

        if not Medicine._VALID_NAME_PATTERN.match(cleaned):
            raise ValueError(
                f"Medicine name '{cleaned}' contains unsupported characters."
            )

        return cleaned

    def to_dict(self) -> Dict[str, str]:
        """Return a dictionary representation of the medicine."""
        return {
            "name": self.name,
            "normalized_name": self.normalized_name,
            "generic_name": self.generic_name,
            "drug_class": self.drug_class,
            "source": self.source,
        }

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Medicine):
            return NotImplemented
        return self.normalized_name == other.normalized_name

    def __hash__(self) -> int:
        return hash(self.normalized_name)

    def __repr__(self) -> str:
        return f"Medicine(name={self.name!r})"


class Interaction:
    """Represents a drug-drug interaction lookup result for a medicine pair."""

    def __init__(
        self,
        drug1: str,
        drug2: str,
        severity: str,
        description: str,
        safety_information: str,
        source: str,
        status: str = "recorded",
        risk_level: str = "",
        summary: str = "",
        drug_details: Optional[List[Dict[str, Any]]] = None,
        evidence_excerpt: str = "",
        reference_url: str = "",
    ) -> None:
        """Initialize an Interaction object with source-attributed details."""
        self.drug1: str = drug1.strip()
        self.drug2: str = drug2.strip()
        self.severity: str = severity.strip()
        self.description: str = description.strip()
        self.safety_information: str = safety_information.strip()
        self.source: str = source.strip()
        self.status: str = status.strip()
        self.risk_level: str = (risk_level or severity).strip()
        self.summary: str = (summary or description).strip()
        self.drug_details: List[Dict[str, Any]] = drug_details or []
        self.evidence_excerpt: str = (evidence_excerpt or "").strip()
        self.reference_url: str = (reference_url or "").strip()

    def pair_key(self) -> FrozenSet[str]:
        """Return an order-independent frozenset key for this medication pair."""
        return frozenset({self.drug1.lower(), self.drug2.lower()})

    def has_recorded_interaction(self) -> bool:
        """Return True if an actual interaction record was retrieved."""
        return self.status == "recorded"

    def to_dict(self, include_status: bool = False) -> Dict[str, Any]:
        """Return a dictionary representation suitable for JSON serialization."""
        payload: Dict[str, Any] = {
            "drug1": self.drug1,
            "drug2": self.drug2,
            "severity": self.severity,
            "description": self.description,
            "safety_information": self.safety_information,
            "source": self.source,
            "risk_level": self.risk_level,
            "summary": self.summary,
            "drug_details": self.drug_details,
            "evidence_excerpt": self.evidence_excerpt,
            "reference_url": self.reference_url,
        }
        if include_status:
            payload["status"] = self.status
        return payload

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Interaction":
        """Construct an Interaction instance from a dictionary record."""
        raw_details = data.get("drug_details")
        drug_details = raw_details if isinstance(raw_details, list) else []
        return cls(
            drug1=str(data.get("drug1") or ""),
            drug2=str(data.get("drug2") or ""),
            severity=str(data.get("severity") or ""),
            description=str(data.get("description") or ""),
            safety_information=str(data.get("safety_information") or ""),
            source=str(data.get("source") or ""),
            status=str(data.get("status") or "recorded"),
            risk_level=str(data.get("risk_level") or data.get("severity") or ""),
            summary=str(data.get("summary") or data.get("description") or ""),
            drug_details=drug_details,
            evidence_excerpt=str(data.get("evidence_excerpt") or ""),
            reference_url=str(data.get("reference_url") or ""),
        )

    def __repr__(self) -> str:
        return (
            f"Interaction(drug1={self.drug1!r}, drug2={self.drug2!r}, "
            f"severity={self.severity!r}, status={self.status!r})"
        )
