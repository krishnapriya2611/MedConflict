"""External Drug Interaction API integration (DrugBank) with safe fallback.

Demonstrates:
- External API integration using requests
- Environment variable configuration (os.getenv)
- Timeout and HTTP/network exception handling
- Graceful fallback to local SQLite database when credentials are unavailable
"""

import os
from typing import Dict, Optional, Tuple

import requests

from models import Interaction


class ExternalAPIError(Exception):
    """Raised when an external drug interaction API request fails."""


class DrugBankAPIHandler:
    """Client for the documented DrugBank Clinical API v1.

    Documented endpoints used:
    - GET {base_url}/drugs?q={drug_name}
    - GET {base_url}/ddi?drugbank_id={id1},{id2}

    Requires a valid DrugBank API key in the DRUGBANK_API_KEY environment variable.
    """

    DEFAULT_BASE_URL = "https://api.drugbank.com/v1"

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
    ) -> None:
        """Initialize the API handler from arguments or environment variables."""
        self.api_key: str = (
            api_key if api_key is not None else os.getenv("DRUGBANK_API_KEY", "")
        ).strip()
        self.base_url: str = (
            base_url
            if base_url is not None
            else os.getenv("DRUGBANK_API_BASE_URL", self.DEFAULT_BASE_URL)
        ).rstrip("/")

        if timeout_seconds is not None:
            self.timeout: float = float(timeout_seconds)
        else:
            raw_timeout = os.getenv("API_TIMEOUT_SECONDS", "10").strip()
            try:
                self.timeout = max(1.0, float(raw_timeout))
            except ValueError:
                self.timeout = 10.0

        self._drug_id_cache: Dict[str, Optional[str]] = {}

    def is_configured(self) -> bool:
        """Return True if a DrugBank API key is present."""
        return bool(self.api_key)

    def _headers(self) -> Dict[str, str]:
        """Build HTTP authorization headers for DrugBank API requests."""
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
        }

    def resolve_drugbank_id(self, medicine_name: str) -> Optional[str]:
        """Look up a medication's DrugBank ID via GET /drugs?q=<name>."""
        if not self.is_configured():
            return None

        cache_key = medicine_name.strip().lower()
        if cache_key in self._drug_id_cache:
            return self._drug_id_cache[cache_key]

        url = f"{self.base_url}/drugs"
        try:
            response = requests.get(
                url,
                headers=self._headers(),
                params={"q": medicine_name},
                timeout=self.timeout,
            )
            response.raise_for_status()
            data = response.json()
        except requests.Timeout as exc:
            raise ExternalAPIError(
                f"DrugBank drug lookup timed out after {self.timeout}s."
            ) from exc
        except requests.RequestException as exc:
            raise ExternalAPIError(f"DrugBank drug lookup failed: {exc}") from exc
        except ValueError as exc:
            raise ExternalAPIError("DrugBank returned invalid JSON.") from exc

        if isinstance(data, list) and data:
            first_match = data[0]
            drugbank_id = (
                first_match.get("drugbank_id")
                if isinstance(first_match, dict)
                else None
            )
            self._drug_id_cache[cache_key] = drugbank_id
            return drugbank_id

        self._drug_id_cache[cache_key] = None
        return None

    def check_pair(
        self, drug1: str, drug2: str
    ) -> Tuple[Optional[Interaction], Optional[str]]:
        """Query DrugBank DDI endpoint for a pair of medications.

        Returns:
            (Interaction, None) if found,
            (None, None) if DrugBank is unconfigured or returned no interaction,
            (None, error_message) if an API error occurred.
        """
        if not self.is_configured():
            return None, None

        try:
            id1 = self.resolve_drugbank_id(drug1)
            id2 = self.resolve_drugbank_id(drug2)
            if not id1 or not id2:
                return None, None

            url = f"{self.base_url}/ddi"
            response = requests.get(
                url,
                headers=self._headers(),
                params={"drugbank_id": f"{id1},{id2}"},
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except ExternalAPIError as exc:
            return None, str(exc)
        except requests.Timeout:
            return None, f"DrugBank DDI request timed out after {self.timeout}s."
        except requests.RequestException as exc:
            return None, f"DrugBank DDI request failed: {exc}"
        except ValueError:
            return None, "DrugBank DDI endpoint returned invalid JSON."

        interactions_list = (
            payload.get("interactions", payload)
            if isinstance(payload, dict)
            else payload
        )
        if not isinstance(interactions_list, list) or not interactions_list:
            return None, None

        record = interactions_list[0]
        if not isinstance(record, dict):
            return None, None

        severity = str(record.get("severity") or "Not specified by source")
        description = str(
            record.get("description") or "No description provided by source."
        )
        safety_info = str(
            record.get("extended_description")
            or record.get("management")
            or "Consult a licensed healthcare professional for clinical guidance."
        )

        return (
            Interaction(
                drug1=drug1,
                drug2=drug2,
                severity=severity,
                description=description,
                safety_information=safety_info,
                source="DrugBank Clinical API",
                status="recorded",
            ),
            None,
        )
