"""Public Drug API integration (RxNorm REST API + openFDA Drug Label API).

Uses only active, no-license-required public APIs:
- RxNorm REST API (https://rxnav.nlm.nih.gov/REST/) for drug name normalization,
  spelling-variant fallback, brand-to-generic resolution, and RxCUI lookup.
- openFDA Drug Label API (https://api.fda.gov/drug/label.json) for official FDA
  label sections (drug_interactions, contraindications, warnings, boxed_warning,
  indications_and_usage / purpose) and deterministic risk classification.

Does NOT use the discontinued NLM RxNav Drug-Drug Interaction API.
"""

import difflib
import os
import re
import time
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import quote

import requests

from models import Interaction


class ExternalAPIError(Exception):
    """Raised when a public drug API request fails or times out."""


class InvalidMedicationNameError(ValueError):
    """Raised when a medication name cannot be confidently resolved."""

    def __init__(
        self, input_name: str, suggestions: Optional[List[str]] = None
    ) -> None:
        self.input_name: str = input_name.strip()
        self.suggestions: List[str] = list(suggestions or [])[:3]
        message = (
            f"Unrecognized medication '{self.input_name}'. "
            "Please enter the medicine with the proper spelling."
        )
        if self.suggestions:
            message += f" Did you mean: {', '.join(self.suggestions)}?"
        super().__init__(message)


# INN-to-USAN generic name synonym fallback
INN_TO_USAN: Dict[str, str] = {
    "paracetamol": "acetaminophen",
    "salbutamol": "albuterol",
    "adrenaline": "epinephrine",
    "noradrenaline": "norepinephrine",
    "lignocaine": "lidocaine",
    "frusemide": "furosemide",
    "pethidine": "meperidine",
}

# Curated common drug-class terms & synonyms to bridge generic names and
# FDA label class-level interaction statements.
DRUG_CLASS_TERMS: Dict[str, List[str]] = {
    # NSAIDs
    "ibuprofen": ["nsaid", "nsaids", "nonsteroidal anti-inflammatory", "non-steroidal anti-inflammatory"],
    "naproxen": ["nsaid", "nsaids", "nonsteroidal anti-inflammatory", "non-steroidal anti-inflammatory"],
    "aspirin": ["nsaid", "nsaids", "nonsteroidal anti-inflammatory", "salicylate", "antiplatelet"],
    "celecoxib": ["nsaid", "nsaids", "nonsteroidal anti-inflammatory", "cox-2"],
    "meloxicam": ["nsaid", "nsaids", "nonsteroidal anti-inflammatory"],
    "diclofenac": ["nsaid", "nsaids", "nonsteroidal anti-inflammatory"],
    "indomethacin": ["nsaid", "nsaids", "nonsteroidal anti-inflammatory"],
    "ketorolac": ["nsaid", "nsaids", "nonsteroidal anti-inflammatory"],
    "piroxicam": ["nsaid", "nsaids", "nonsteroidal anti-inflammatory"],
    # Anticoagulants / Antiplatelets
    "warfarin": ["anticoagulant", "anticoagulants", "vitamin k antagonist", "coumarin"],
    "apixaban": ["anticoagulant", "anticoagulants", "factor xa inhibitor"],
    "rivaroxaban": ["anticoagulant", "anticoagulants", "factor xa inhibitor"],
    "dabigatran": ["anticoagulant", "anticoagulants", "direct thrombin inhibitor"],
    "edoxaban": ["anticoagulant", "anticoagulants", "factor xa inhibitor"],
    "heparin": ["anticoagulant", "anticoagulants"],
    "enoxaparin": ["anticoagulant", "anticoagulants", "low molecular weight heparin"],
    "clopidogrel": ["antiplatelet", "antiplatelets", "p2y12"],
    # SSRIs / SNRIs
    "sertraline": ["ssri", "ssris", "selective serotonin reuptake inhibitor", "serotonergic", "serotonin"],
    "fluoxetine": ["ssri", "ssris", "selective serotonin reuptake inhibitor", "serotonergic", "serotonin", "cyp2d6 inhibitor"],
    "paroxetine": ["ssri", "ssris", "selective serotonin reuptake inhibitor", "serotonergic", "serotonin", "cyp2d6 inhibitor"],
    "citalopram": ["ssri", "ssris", "selective serotonin reuptake inhibitor", "serotonergic", "serotonin"],
    "escitalopram": ["ssri", "ssris", "selective serotonin reuptake inhibitor", "serotonergic", "serotonin"],
    "fluvoxamine": ["ssri", "ssris", "selective serotonin reuptake inhibitor", "serotonergic", "serotonin", "cyp1a2 inhibitor"],
    "venlafaxine": ["snri", "snris", "serotonin norepinephrine reuptake inhibitor", "serotonergic", "serotonin"],
    "duloxetine": ["snri", "snris", "serotonin norepinephrine reuptake inhibitor", "serotonergic", "serotonin"],
    "desvenlafaxine": ["snri", "snris", "serotonin norepinephrine reuptake inhibitor", "serotonergic", "serotonin"],
    # Opioids / Serotonergic analgesics
    "tramadol": ["opioid", "opioids", "serotonergic", "serotonin"],
    "fentanyl": ["opioid", "opioids", "serotonergic", "cyp3a4"],
    "meperidine": ["opioid", "opioids", "serotonergic"],
    "methadone": ["opioid", "opioids", "serotonergic", "qt prolongation"],
    "oxycodone": ["opioid", "opioids"],
    "morphine": ["opioid", "opioids"],
    "hydrocodone": ["opioid", "opioids"],
    # ACE Inhibitors
    "lisinopril": ["ace inhibitor", "ace inhibitors", "angiotensin-converting enzyme inhibitor", "angiotensin converting enzyme"],
    "enalapril": ["ace inhibitor", "ace inhibitors", "angiotensin-converting enzyme inhibitor", "angiotensin converting enzyme"],
    "ramipril": ["ace inhibitor", "ace inhibitors", "angiotensin-converting enzyme inhibitor", "angiotensin converting enzyme"],
    "captopril": ["ace inhibitor", "ace inhibitors", "angiotensin-converting enzyme inhibitor", "angiotensin converting enzyme"],
    "benazepril": ["ace inhibitor", "ace inhibitors", "angiotensin-converting enzyme inhibitor", "angiotensin converting enzyme"],
    # Statins
    "atorvastatin": ["statin", "statins", "hmg-coa reductase inhibitor", "cyp3a4"],
    "simvastatin": ["statin", "statins", "hmg-coa reductase inhibitor", "cyp3a4"],
    "rosuvastatin": ["statin", "statins", "hmg-coa reductase inhibitor"],
    "pravastatin": ["statin", "statins", "hmg-coa reductase inhibitor"],
    "lovastatin": ["statin", "statins", "hmg-coa reductase inhibitor", "cyp3a4"],
    # Common CYP inhibitors / inducers
    "fluconazole": ["cyp2c9 inhibitor", "cyp3a4 inhibitor", "azole antifungal"],
    "ketoconazole": ["cyp3a4 inhibitor", "azole antifungal"],
    "itraconazole": ["cyp3a4 inhibitor", "azole antifungal"],
    "clarithromycin": ["cyp3a4 inhibitor", "macrolide"],
    "erythromycin": ["cyp3a4 inhibitor", "macrolide"],
    "ritonavir": ["cyp3a4 inhibitor", "cyp2d6 inhibitor"],
    "amiodarone": ["cyp2c9 inhibitor", "cyp3a4 inhibitor", "cyp2d6 inhibitor", "antiarrhythmic"],
    "bupropion": ["cyp2d6 inhibitor"],
    "carbamazepine": ["cyp3a4 inducer", "cyp inducer"],
    "phenytoin": ["cyp3a4 inducer", "cyp2c9 inducer", "cyp inducer"],
    "rifampin": ["cyp3a4 inducer", "cyp inducer"],
    "omeprazole": ["proton pump inhibitor", "ppi", "cyp2c19 inhibitor"],
}

HIGH_RISK_PATTERNS = [
    r"\bcontraindicated\b",
    r"\bcontraindication\b",
    r"\bavoid concomitant use\b",
    r"\bavoid coadministration\b",
    r"\bavoid use\b",
    r"\bboxed warning\b",
    r"\blife-threatening\b",
    r"\blife threatening\b",
    r"\bfatal\b",
    r"\bsevere bleeding\b",
    r"\bmajor bleeding\b",
    r"\bserious bleeding\b",
    r"\bhemorrhage\b",
    r"\bserotonin syndrome\b",
    r"\bqt prolongation\b",
    r"\btorsades\b",
]

MODERATE_RISK_PATTERNS = [
    r"\bmonitor closely\b",
    r"\bclose monitoring\b",
    r"\bmonitor\b",
    r"\bdose adjustment\b",
    r"\bdosage adjustment\b",
    r"\badjust dose\b",
    r"\breduce dose\b",
    r"\bincreased exposure\b",
    r"\bincreased plasma\b",
    r"\bincreased levels\b",
    r"\buse with caution\b",
    r"\bcaution\b",
    r"\breduced efficacy\b",
    r"\bdecreased effectiveness\b",
    r"\brisk of bleeding\b",
    r"\bbleeding risk\b",
    r"\bpotentiate\b",
]


class PublicDrugAPIHandler:
    """Client for RxNorm REST API and openFDA Drug Label API."""

    DEFAULT_RXNORM_BASE_URL = "https://rxnav.nlm.nih.gov/REST"
    DEFAULT_OPENFDA_URL = "https://api.fda.gov/drug/label.json"
    DEFAULT_TIMEOUT_SECONDS = 8.0
    MAX_RETRIES_429 = 2

    def __init__(
        self,
        openfda_api_key: Optional[str] = None,
        rxnorm_base_url: Optional[str] = None,
        openfda_url: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
    ) -> None:
        """Initialize the public API handler from arguments or environment variables."""
        self.openfda_api_key: str = (
            openfda_api_key
            if openfda_api_key is not None
            else os.getenv("OPENFDA_API_KEY", "")
        ).strip()
        self.rxnorm_base_url: str = (
            rxnorm_base_url
            if rxnorm_base_url is not None
            else os.getenv("RXNORM_BASE_URL", self.DEFAULT_RXNORM_BASE_URL)
        ).rstrip("/")
        self.openfda_url: str = (
            openfda_url
            if openfda_url is not None
            else os.getenv("OPENFDA_BASE_URL", self.DEFAULT_OPENFDA_URL)
        ).rstrip("/")

        if timeout_seconds is not None:
            self.timeout: float = float(timeout_seconds)
        else:
            raw_timeout = os.getenv(
                "API_TIMEOUT_SECONDS", str(self.DEFAULT_TIMEOUT_SECONDS)
            ).strip()
            try:
                self.timeout = max(1.0, float(raw_timeout))
            except ValueError:
                self.timeout = self.DEFAULT_TIMEOUT_SECONDS

        self._drug_cache: Dict[str, Dict[str, Any]] = {}

    def is_configured(self) -> bool:
        """Return True; RxNorm and openFDA require no mandatory license/key."""
        return True

    def has_openfda_key(self) -> bool:
        """Return True if an optional OPENFDA_API_KEY is configured."""
        return bool(self.openfda_api_key)

    def _get_json(
        self,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        allow_404: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Perform an HTTP GET returning JSON, with 8s timeout and HTTP 429 backoff."""
        headers = {"Accept": "application/json", "User-Agent": "MedConflict/1.0"}
        last_exc: Optional[Exception] = None

        for attempt in range(self.MAX_RETRIES_429 + 1):
            try:
                response = requests.get(
                    url,
                    headers=headers,
                    params=params,
                    timeout=self.timeout,
                )
                if response.status_code == 404 and allow_404:
                    return None
                if response.status_code == 429:
                    if attempt < self.MAX_RETRIES_429:
                        retry_after = response.headers.get("Retry-After", "")
                        try:
                            delay = min(float(retry_after), 5.0)
                        except (TypeError, ValueError):
                            delay = 1.0 * (2**attempt)
                        time.sleep(max(0.5, delay))
                        continue
                    raise ExternalAPIError(
                        "Public drug API rate limit (HTTP 429) exceeded after retries."
                    )
                response.raise_for_status()
                data = response.json()
                return data if isinstance(data, dict) else None
            except requests.Timeout as exc:
                raise ExternalAPIError(
                    f"Public API request timed out after {self.timeout}s."
                ) from exc
            except requests.RequestException as exc:
                last_exc = exc
                break
            except ValueError as exc:
                raise ExternalAPIError("Public API returned invalid JSON.") from exc

        raise ExternalAPIError(f"Public API request failed: {last_exc}")

    @staticmethod
    def _best_similarity(user_input: str, names_to_compare: List[str]) -> float:
        """Return max difflib SequenceMatcher ratio between user_input and candidate names."""
        target = user_input.strip().lower()
        best = 0.0
        for candidate in names_to_compare:
            cand_norm = candidate.strip().lower()
            if not cand_norm:
                continue
            ratio = difflib.SequenceMatcher(None, target, cand_norm).ratio()
            if ratio > best:
                best = ratio
        return best

    def _resolve_rxnorm(
        self, drug_name: str, local_med_names: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """Resolve a drug name strictly via exact match; use fuzzy matching only for suggestions."""
        cleaned = drug_name.strip()
        q = cleaned.lower()

        # (b) Exact INN-to-USAN synonym dictionary match
        if q in INN_TO_USAN:
            canonical_usan = INN_TO_USAN[q]
            exact_data = self._get_json(
                f"{self.rxnorm_base_url}/rxcui.json",
                params={"name": canonical_usan, "search": 0},
            )
            ids = (exact_data or {}).get("idGroup", {}).get("rxnormId") or []
            rxcui = str(ids[0]) if ids else ""
            return {
                "rxcui": rxcui,
                "generic_name": canonical_usan,
                "resolved": True,
            }

        # (c) RxNorm exact lookup (search=0), verifying returned name matches q case-insensitively
        exact_data = self._get_json(
            f"{self.rxnorm_base_url}/rxcui.json",
            params={"name": q, "search": 0},
        )
        ids = (exact_data or {}).get("idGroup", {}).get("rxnormId") or []
        if ids:
            cand_rxcui = str(ids[0])
            props_data = (
                self._get_json(
                    f"{self.rxnorm_base_url}/rxcui/{cand_rxcui}/properties.json",
                    allow_404=True,
                )
                or {}
            )
            prop_name = str(
                (props_data.get("properties") or {}).get("name") or ""
            ).strip().lower()
            if prop_name == q:
                generic_name = self._resolve_ingredient_name(cand_rxcui, q)
                return {
                    "rxcui": cand_rxcui,
                    "generic_name": generic_name,
                    "resolved": True,
                }

        # (a) Exact match in local dataset (medications.json / SQLite medications table)
        if local_med_names:
            for med_name in local_med_names:
                if med_name.strip().lower() == q:
                    return {
                        "rxcui": "",
                        "generic_name": q,
                        "resolved": True,
                    }

        # Exact lookup failed: gather fuzzy candidates ONLY for suggestions (never auto-accept)
        candidate_pool: List[str] = []
        if local_med_names:
            candidate_pool.extend(local_med_names)
        candidate_pool.extend(inn.title() for inn in INN_TO_USAN.keys())

        approx_data = self._get_json(
            f"{self.rxnorm_base_url}/approximateTerm.json",
            params={"term": q, "maxEntries": 5},
        )
        approx_candidates = (
            (approx_data or {})
            .get("approximateGroup", {})
            .get("candidate", [])
        )
        seen_rxcuis: Set[str] = set()
        if isinstance(approx_candidates, list):
            for cand in approx_candidates:
                if not isinstance(cand, dict) or not cand.get("rxcui"):
                    continue
                cand_rxcui = str(cand["rxcui"])
                if cand_rxcui in seen_rxcuis:
                    continue
                seen_rxcuis.add(cand_rxcui)

                cand_name = str(cand.get("name") or "").strip()
                if cand_name:
                    candidate_pool.append(cand_name)
                ingredient_name = self._resolve_ingredient_name(
                    cand_rxcui, cand_name or q
                )
                if ingredient_name:
                    candidate_pool.append(ingredient_name.title())

        scored: List[Tuple[float, str]] = []
        seen_lower: Set[str] = set()
        for cand_label in candidate_pool:
            label_clean = cand_label.strip()
            label_lower = label_clean.lower()
            if not label_lower or label_lower in seen_lower:
                continue
            seen_lower.add(label_lower)
            sim = difflib.SequenceMatcher(None, q, label_lower).ratio()
            if sim >= 0.55:
                scored.append((sim, label_clean))

        scored.sort(key=lambda item: item[0], reverse=True)
        suggestions = [label for _, label in scored[:3]]
        raise InvalidMedicationNameError(cleaned, suggestions=suggestions)

    def _resolve_ingredient_name(self, rxcui: str, fallback: str) -> str:
        """Resolve an RxCUI to its US generic ingredient (tty=IN) and apply INN_TO_USAN."""
        props_url = f"{self.rxnorm_base_url}/rxcui/{rxcui}/properties.json"
        props_data = self._get_json(props_url, allow_404=True) or {}
        props = props_data.get("properties") or {}
        prop_name = str(props.get("name") or "").strip()
        tty = str(props.get("tty") or "").strip().upper()

        generic_name = prop_name.lower()
        related_url = f"{self.rxnorm_base_url}/rxcui/{rxcui}/related.json"
        rel_data = self._get_json(
            related_url, params={"tty": "IN"}, allow_404=True
        )
        ingredient_name = self._extract_related_name(rel_data, "IN")
        if ingredient_name:
            generic_name = ingredient_name.lower()
        elif tty != "IN":
            rel_pin = self._get_json(
                related_url, params={"tty": "PIN"}, allow_404=True
            )
            pin_name = self._extract_related_name(rel_pin, "PIN")
            if pin_name:
                generic_name = pin_name.lower()

        return INN_TO_USAN.get(
            generic_name, generic_name or fallback.strip().lower()
        )

    @staticmethod
    def _extract_related_name(
        rel_data: Optional[Dict[str, Any]], target_tty: str
    ) -> str:
        """Extract first concept name from RxNorm related.json response."""
        if not rel_data:
            return ""
        groups = rel_data.get("relatedGroup", {}).get("conceptGroup") or []
        for group in groups:
            if not isinstance(group, dict):
                continue
            if str(group.get("tty", "")).upper() != target_tty:
                continue
            concepts = group.get("conceptProperties") or []
            if concepts and isinstance(concepts[0], dict):
                return str(concepts[0].get("name") or "").strip()
        return ""

    def _fetch_openfda_label(
        self, generic_name: str, original_name: str
    ) -> Dict[str, Any]:
        """Fetch official FDA label sections from openFDA for a resolved drug."""
        queries: List[str] = []
        if generic_name:
            queries.append(f'openfda.generic_name:"{generic_name}"')
            queries.append(f'openfda.substance_name:"{generic_name}"')
        if original_name and original_name.lower() != generic_name.lower():
            queries.append(f'openfda.brand_name:"{original_name}"')
            queries.append(f'openfda.generic_name:"{original_name}"')
        if generic_name and " " in generic_name:
            queries.append(f"openfda.generic_name:{generic_name}")

        results: List[Dict[str, Any]] = []
        used_query = ""
        for query in queries:
            params: Dict[str, Any] = {"search": query, "limit": 5}
            if self.openfda_api_key:
                params["api_key"] = self.openfda_api_key
            payload = self._get_json(
                self.openfda_url, params=params, allow_404=True
            )
            if payload and isinstance(payload.get("results"), list) and payload["results"]:
                results = [r for r in payload["results"] if isinstance(r, dict)]
                if results:
                    used_query = query
                    break

        if not results:
            return {
                "has_label": False,
                "purpose": "",
                "sections": {},
                "pharm_classes": [],
                "reference_url": "",
            }

        def _join_field(record: Dict[str, Any], field_name: str) -> str:
            val = record.get(field_name)
            if isinstance(val, list):
                return " ".join(str(x).strip() for x in val if x)
            if isinstance(val, str):
                return val.strip()
            return ""

        # Pick the richest label for interaction sections (preferring drug_interactions + purpose/indications)
        best_label = results[0]
        for candidate in results:
            has_interactions = bool(candidate.get("drug_interactions"))
            has_purpose = bool(
                candidate.get("indications_and_usage") or candidate.get("purpose")
            )
            if has_interactions and has_purpose:
                best_label = candidate
                break
            if has_interactions and not best_label.get("drug_interactions"):
                best_label = candidate

        warnings_text = " ".join(
            part
            for part in [
                _join_field(best_label, "warnings"),
                _join_field(best_label, "warnings_and_cautions"),
            ]
            if part
        )

        sections = {
            "boxed_warning": _join_field(best_label, "boxed_warning"),
            "contraindications": _join_field(best_label, "contraindications"),
            "drug_interactions": _join_field(best_label, "drug_interactions"),
            "warnings": warnings_text,
        }

        # Pick the first record with non-empty indications_and_usage or purpose;
        # fall back to description and openfda.pharm_class_epc / pharm_class_moa.
        purpose = ""
        for candidate in results:
            raw_purpose = _join_field(candidate, "indications_and_usage") or _join_field(
                candidate, "purpose"
            )
            if raw_purpose:
                purpose = self._summarize_purpose(raw_purpose)
                if purpose:
                    break

        if not purpose:
            for candidate in results:
                raw_desc = _join_field(candidate, "description")
                if raw_desc:
                    purpose = self._summarize_purpose(raw_desc)
                    if purpose:
                        break

        pharm_classes: List[str] = []
        for candidate in results:
            openfda_meta = candidate.get("openfda") or {}
            for key in ("pharm_class_epc", "pharm_class_moa"):
                vals = openfda_meta.get(key) or []
                if isinstance(vals, list):
                    for v in vals:
                        if v and str(v) not in pharm_classes:
                            pharm_classes.append(str(v))

        if not purpose and pharm_classes:
            cleaned_classes = [
                re.sub(r"\s*\[.*?\]\s*", "", cls).strip() for cls in pharm_classes[:2]
            ]
            cleaned_classes = [c for c in cleaned_classes if c]
            if cleaned_classes:
                purpose = f"Drug class: {', '.join(cleaned_classes)}."

        encoded_query = quote(used_query, safe=':"')
        ref_url = f"{self.openfda_url}?search={encoded_query}&limit=1"

        return {
            "has_label": True,
            "purpose": purpose,
            "sections": sections,
            "pharm_classes": pharm_classes,
            "reference_url": ref_url,
        }

    @staticmethod
    def _summarize_purpose(raw_text: str, max_chars: int = 220) -> str:
        """Extract a concise, readable 1-2 sentence drug purpose summary."""
        if not raw_text:
            return ""
        cleaned = re.sub(r"\s+", " ", raw_text).strip()
        # Strip leading FDA section headers like "1 INDICATIONS AND USAGE"
        cleaned = re.sub(
            r"^(?:\d+(?:\.\d+)?\s+)?(?:INDICATIONS AND USAGE|PURPOSE|USES)\s*[:\-]?\s*",
            "",
            cleaned,
            flags=re.IGNORECASE,
        ).strip()
        if not cleaned:
            return ""

        sentences = re.split(r"(?<=[.!?])\s+", cleaned)
        summary = sentences[0]
        if len(summary) < 80 and len(sentences) > 1:
            summary = f"{summary} {sentences[1]}"
        if len(summary) > max_chars:
            summary = summary[: max_chars - 3].rsplit(" ", 1)[0] + "..."
        return summary

    def resolve_drug(
        self, raw_name: str, db_manager: Optional[Any] = None
    ) -> Dict[str, Any]:
        """Resolve a drug via cache, RxNorm, and openFDA."""
        cache_key = raw_name.strip().lower()
        if cache_key in self._drug_cache:
            return self._drug_cache[cache_key]

        if db_manager is not None:
            cached = db_manager.get_cached_drug(cache_key)
            if cached is not None:
                self._drug_cache[cache_key] = cached
                return cached

        local_med_names: List[str] = []
        if db_manager is not None:
            local_med = db_manager.get_medication(raw_name.strip())
            if local_med is not None:
                local_med_names.append(local_med.name)
                if local_med.generic_name:
                    local_med_names.append(local_med.generic_name)

        rx = self._resolve_rxnorm(raw_name.strip(), local_med_names=local_med_names)
        generic_name = rx["generic_name"] or cache_key
        label = (
            self._fetch_openfda_label(generic_name, raw_name.strip())
            if rx["resolved"]
            else {
                "has_label": False,
                "purpose": "",
                "sections": {},
                "pharm_classes": [],
                "reference_url": "",
            }
        )

        # Fallback: if RxNorm missed but openFDA directly knows the name
        if not rx["resolved"]:
            fallback_label = self._fetch_openfda_label(cache_key, raw_name.strip())
            if fallback_label["has_label"]:
                rx["resolved"] = True
                label = fallback_label

        record: Dict[str, Any] = {
            "input_name": raw_name.strip(),
            "normalized_name": generic_name,
            "rxcui": rx["rxcui"],
            "resolved": rx["resolved"],
            "purpose": label["purpose"],
            "has_label": label["has_label"],
            "sections": label["sections"],
            "pharm_classes": label["pharm_classes"],
            "reference_url": label["reference_url"],
        }

        if record["resolved"]:
            self._drug_cache[cache_key] = record
            if db_manager is not None:
                db_manager.save_cached_drug(cache_key, record)

        return record

    @staticmethod
    def _build_search_terms(drug_record: Dict[str, Any]) -> List[str]:
        """Build generic, brand, and drug-class search terms for label matching."""
        terms: Set[str] = set()
        generic = (drug_record.get("normalized_name") or "").strip().lower()
        original = (drug_record.get("input_name") or "").strip().lower()

        if len(generic) >= 3:
            terms.add(generic)
            first_word = generic.split()[0]
            if len(first_word) >= 4:
                terms.add(first_word)
        if len(original) >= 3:
            terms.add(original)

        for key, class_terms in DRUG_CLASS_TERMS.items():
            if key == generic or key in generic.split():
                terms.update(class_terms)

        for raw_cls in drug_record.get("pharm_classes") or []:
            cleaned_cls = re.sub(r"\s*\[.*?\]\s*", "", raw_cls).strip().lower()
            if len(cleaned_cls) >= 4:
                terms.add(cleaned_cls)
            if "nonsteroidal anti-inflammatory" in cleaned_cls:
                terms.update(["nsaid", "nsaids", "nonsteroidal anti-inflammatory"])
            if "selective serotonin reuptake inhibitor" in cleaned_cls:
                terms.update(["ssri", "ssris", "serotonergic", "serotonin"])
            if "vitamin k antagonist" in cleaned_cls:
                terms.update(["anticoagulant", "anticoagulants", "vitamin k antagonist"])
            if "angiotensin-converting enzyme" in cleaned_cls:
                terms.update(["ace inhibitor", "ace inhibitors"])
            if "hmg-coa reductase inhibitor" in cleaned_cls:
                terms.update(["statin", "statins"])

        return sorted(terms, key=len, reverse=True)

    @staticmethod
    def _extract_matching_excerpts(
        sections: Dict[str, str],
        search_terms: List[str],
        max_chars: int = 420,
    ) -> List[Tuple[str, str]]:
        """Find sentences in FDA label sections matching any of search_terms."""
        if not search_terms or not sections:
            return []

        escaped = [re.escape(term) for term in search_terms if len(term) >= 3]
        if not escaped:
            return []
        pattern = re.compile(r"\b(?:" + "|".join(escaped) + r")\b", re.IGNORECASE)

        matches: List[Tuple[str, str]] = []
        for section_name in (
            "boxed_warning",
            "contraindications",
            "drug_interactions",
            "warnings",
        ):
            raw_text = sections.get(section_name) or ""
            if not raw_text:
                continue
            normalized_text = re.sub(r"\s+", " ", raw_text).strip()
            if not pattern.search(normalized_text):
                continue

            sentences = re.split(r"(?<=[.!?])\s+", normalized_text)
            matched_sentences = [s for s in sentences if pattern.search(s)]
            if not matched_sentences:
                continue

            excerpt = " ".join(matched_sentences[:2]).strip()
            if len(excerpt) > max_chars:
                excerpt = excerpt[: max_chars - 3].rsplit(" ", 1)[0] + "..."
            matches.append((section_name, excerpt))

        return matches

    @staticmethod
    def classify_risk(excerpts: List[Tuple[str, str]]) -> str:
        """Deterministically classify risk as High, Moderate, Low, or None Found."""
        if not excerpts:
            return "None Found"

        combined_text = " ".join(text for _, text in excerpts)
        section_names = {sec for sec, _ in excerpts}

        for pat in HIGH_RISK_PATTERNS:
            if re.search(pat, combined_text, re.IGNORECASE):
                return "High"

        if "boxed_warning" in section_names or "contraindications" in section_names:
            return "High"

        for pat in MODERATE_RISK_PATTERNS:
            if re.search(pat, combined_text, re.IGNORECASE):
                return "Moderate"

        return "Low"

    @staticmethod
    def format_display_name(input_name: str, normalized_name: str) -> str:
        """Return 'Input (Normalized)' when they differ, else 'Normalized'."""
        inp = (input_name or "").strip()
        norm = (normalized_name or "").strip()
        if inp and norm and inp.lower() != norm.lower():
            return f"{inp.title()} ({norm.title()})"
        return (norm or inp).title()

    @classmethod
    def _build_drug_detail(cls, record: Dict[str, Any]) -> Dict[str, Any]:
        """Format per-drug metadata for structured API responses."""
        input_name = str(record.get("input_name") or "").strip()
        normalized_name = str(record.get("normalized_name") or "").strip()
        return {
            "input_name": input_name,
            "normalized_name": normalized_name,
            "display_name": cls.format_display_name(input_name, normalized_name),
            "rxcui": record.get("rxcui", ""),
            "purpose": record.get("purpose", ""),
        }

    def check_pair(
        self,
        drug1: str,
        drug2: str,
        db_manager: Optional[Any] = None,
    ) -> Tuple[Optional[Interaction], Optional[str]]:
        """Resolve a drug pair via RxNorm + openFDA and classify interaction risk."""
        if db_manager is not None:
            cached_pair = db_manager.get_cached_interaction(drug1, drug2)
            if cached_pair is not None:
                cached_pair["drug1"] = drug1.strip()
                cached_pair["drug2"] = drug2.strip()
                for detail in cached_pair.get("drug_details") or []:
                    if isinstance(detail, dict) and not detail.get("display_name"):
                        detail["display_name"] = self.format_display_name(
                            str(detail.get("input_name") or ""),
                            str(detail.get("normalized_name") or ""),
                        )
                return Interaction.from_dict(cached_pair), None

        try:
            rec_a = self.resolve_drug(drug1, db_manager=db_manager)
            rec_b = self.resolve_drug(drug2, db_manager=db_manager)
        except ExternalAPIError as exc:
            return None, str(exc)

        drug_details = [
            self._build_drug_detail(rec_a),
            self._build_drug_detail(rec_b),
        ]

        unresolved = [
            rec["input_name"] for rec in (rec_a, rec_b) if not rec["resolved"]
        ]
        if unresolved:
            unresolved_str = ", ".join(unresolved)
            msg = (
                f"Could not resolve medication name(s) via RxNorm/openFDA: "
                f"{unresolved_str}."
            )
            return (
                Interaction(
                    drug1=drug1,
                    drug2=drug2,
                    severity="Unknown",
                    description=msg,
                    safety_information=(
                        "Automated risk classification could not be completed because "
                        "one or more medication names could not be verified. Check "
                        "spelling or consult a pharmacist or physician."
                    ),
                    source="public_api",
                    status="unknown_medication",
                    risk_level="Unknown",
                    summary=msg,
                    drug_details=drug_details,
                    evidence_excerpt="",
                    reference_url=rec_a.get("reference_url")
                    or rec_b.get("reference_url")
                    or "",
                ),
                None,
            )

        terms_a = self._build_search_terms(rec_a)
        terms_b = self._build_search_terms(rec_b)

        matches_in_a = self._extract_matching_excerpts(
            rec_a.get("sections") or {}, terms_b
        )
        matches_in_b = self._extract_matching_excerpts(
            rec_b.get("sections") or {}, terms_a
        )
        all_matches = matches_in_a + matches_in_b

        if not all_matches and (not rec_a["has_label"] or not rec_b["has_label"]):
            missing_labels = [
                rec["normalized_name"]
                for rec in (rec_a, rec_b)
                if not rec["has_label"]
            ]
            msg = (
                f"Resolved via RxNorm, but FDA drug label data was unavailable for: "
                f"{', '.join(missing_labels)}."
            )
            return (
                Interaction(
                    drug1=drug1,
                    drug2=drug2,
                    severity="Unknown",
                    description=msg,
                    safety_information=(
                        "Automated FDA label screening is informational and could not "
                        "be completed for both medications. Consult a healthcare "
                        "professional."
                    ),
                    source="public_api",
                    status="unknown_medication",
                    risk_level="Unknown",
                    summary=msg,
                    drug_details=drug_details,
                    evidence_excerpt="",
                    reference_url=rec_a.get("reference_url")
                    or rec_b.get("reference_url")
                    or "",
                ),
                None,
            )

        risk_level = self.classify_risk(all_matches)
        ref_url = rec_a.get("reference_url") or rec_b.get("reference_url") or ""

        if risk_level == "None Found":
            summary = (
                f"Both {rec_a['normalized_name']} and {rec_b['normalized_name']} "
                f"were resolved via RxNorm and their official FDA labels were "
                f"screened; no cross-mention of an interaction was found."
            )
            excerpt_text = ""
            status = "no_recorded_interaction"
        else:
            excerpt_parts: List[str] = []
            if matches_in_a:
                sec, txt = matches_in_a[0]
                excerpt_parts.append(
                    f"[{rec_a['normalized_name'].title()} FDA {sec.replace('_', ' ')}] {txt}"
                )
            if matches_in_b:
                sec, txt = matches_in_b[0]
                excerpt_parts.append(
                    f"[{rec_b['normalized_name'].title()} FDA {sec.replace('_', ' ')}] {txt}"
                )
            excerpt_text = " | ".join(excerpt_parts)
            summary = (
                f"Potential {risk_level.lower()}-risk interaction identified in official "
                f"FDA label text between {rec_a['normalized_name']} and "
                f"{rec_b['normalized_name']}."
            )
            status = "recorded"

        interaction = Interaction(
            drug1=drug1,
            drug2=drug2,
            severity=risk_level,
            description=summary,
            safety_information=(
                "Automated risk classification from FDA label text is informational "
                "and not clinical advice. Consult a licensed pharmacist or physician "
                "before starting, stopping, or combining medications."
            ),
            source="public_api",
            status=status,
            risk_level=risk_level,
            summary=summary,
            drug_details=drug_details,
            evidence_excerpt=excerpt_text,
            reference_url=ref_url,
        )

        if db_manager is not None:
            db_manager.save_cached_interaction(
                drug1, drug2, interaction.to_dict(include_status=True)
            )

        return interaction, None


# Backwards-compatible alias
DrugBankAPIHandler = PublicDrugAPIHandler
