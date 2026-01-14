"""
GDPR compliance utilities.

Provides PII detection, anonymization, and data handling
in compliance with EU General Data Protection Regulation.
"""

import re
import hashlib
import logging
from typing import Optional, Dict, Any, List, Set
from datetime import datetime, timedelta
from dataclasses import dataclass

logger = logging.getLogger(__name__)


# PII detection patterns
PII_PATTERNS = {
    "email": re.compile(
        r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
        re.IGNORECASE,
    ),
    "phone_de": re.compile(
        r'\b(?:\+49|0049|0)[1-9]\d{1,14}\b',
    ),
    "phone_intl": re.compile(
        r'\b\+?[1-9]\d{6,14}\b',
    ),
    "credit_card": re.compile(
        r'\b(?:\d{4}[-\s]?){3}\d{4}\b',
    ),
    "iban": re.compile(
        r'\b[A-Z]{2}\d{2}[A-Z0-9]{4,30}\b',
    ),
    "ip_address": re.compile(
        r'\b(?:\d{1,3}\.){3}\d{1,3}\b',
    ),
    "german_id": re.compile(
        r'\b[CFGHJKLMNPRTVWXYZ0-9]{9}\b',  # German ID card
    ),
    "ssn_like": re.compile(
        r'\b\d{3}[-\s]?\d{2}[-\s]?\d{4}\b',
    ),
    "date_of_birth": re.compile(
        r'\b(?:0[1-9]|[12]\d|3[01])[-./](?:0[1-9]|1[0-2])[-./](?:19|20)\d{2}\b',
    ),
    "name_prefix": re.compile(
        r'\b(?:Herr|Frau|Dr\.|Prof\.|Mr\.|Mrs\.|Ms\.)\s+[A-ZÄÖÜ][a-zäöüß]+\b',
    ),
}

# Sensitive keywords that might indicate PII context
SENSITIVE_KEYWORDS = {
    "password", "passwort", "kennwort",
    "geheimzahl", "pin",
    "sozialversicherung", "social security",
    "geburtsdatum", "birthday", "date of birth",
    "adresse", "address", "anschrift",
    "telefon", "phone", "mobile", "handy",
    "bankverbindung", "bank account", "kontonummer",
    "kreditkarte", "credit card",
    "personalausweis", "id card", "ausweis",
    "reisepass", "passport",
}


@dataclass
class PIIDetectionResult:
    """Result of PII detection scan."""
    contains_pii: bool
    detected_types: Set[str]
    locations: List[Dict[str, Any]]
    risk_level: str  # low, medium, high
    recommendation: str


def anonymize_user_id(user_id: str, salt: str = "") -> str:
    """
    Anonymize a user ID using SHA-256 hashing.

    Args:
        user_id: Original user identifier
        salt: Optional salt for additional security

    Returns:
        Hashed, anonymized identifier
    """
    if not user_id:
        return ""

    # Combine with salt and hash
    combined = f"{salt}{user_id}".encode("utf-8")
    return hashlib.sha256(combined).hexdigest()[:32]


def anonymize_ip(ip_address: str) -> str:
    """
    Anonymize an IP address (GDPR-compliant).

    Zeros out the last octet for IPv4, last 80 bits for IPv6.

    Args:
        ip_address: Original IP address

    Returns:
        Anonymized IP address
    """
    if not ip_address:
        return ""

    if ":" in ip_address:
        # IPv6: mask last 80 bits
        parts = ip_address.split(":")
        if len(parts) >= 3:
            return ":".join(parts[:3]) + ":0:0:0:0:0"
    else:
        # IPv4: mask last octet
        parts = ip_address.split(".")
        if len(parts) == 4:
            return ".".join(parts[:3]) + ".0"

    return hashlib.sha256(ip_address.encode()).hexdigest()[:16]


def detect_pii(text: str, strict: bool = True) -> PIIDetectionResult:
    """
    Detect potential PII in text.

    Args:
        text: Text to scan for PII
        strict: Enable strict detection (more false positives)

    Returns:
        PIIDetectionResult with findings
    """
    if not text:
        return PIIDetectionResult(
            contains_pii=False,
            detected_types=set(),
            locations=[],
            risk_level="low",
            recommendation="No text to analyze",
        )

    detected_types: Set[str] = set()
    locations: List[Dict[str, Any]] = []

    # Check patterns
    for pii_type, pattern in PII_PATTERNS.items():
        matches = list(pattern.finditer(text))
        for match in matches:
            detected_types.add(pii_type)
            locations.append({
                "type": pii_type,
                "start": match.start(),
                "end": match.end(),
                "masked": mask_text(match.group()),
            })

    # Check for sensitive keywords in strict mode
    if strict:
        text_lower = text.lower()
        for keyword in SENSITIVE_KEYWORDS:
            if keyword in text_lower:
                detected_types.add("sensitive_context")
                break

    # Determine risk level
    if not detected_types:
        risk_level = "low"
        recommendation = "No PII detected"
    elif len(detected_types) == 1 and "sensitive_context" in detected_types:
        risk_level = "medium"
        recommendation = "Sensitive context detected, review before logging"
    elif any(t in detected_types for t in ["credit_card", "iban", "ssn_like"]):
        risk_level = "high"
        recommendation = "Financial PII detected, do not log raw content"
    else:
        risk_level = "medium"
        recommendation = "PII detected, anonymize before logging"

    return PIIDetectionResult(
        contains_pii=len(detected_types) > 0,
        detected_types=detected_types,
        locations=locations,
        risk_level=risk_level,
        recommendation=recommendation,
    )


def mask_text(text: str, visible_chars: int = 4) -> str:
    """
    Mask sensitive text, keeping only first/last characters visible.

    Args:
        text: Text to mask
        visible_chars: Number of characters to keep visible at each end

    Returns:
        Masked text
    """
    if len(text) <= visible_chars * 2:
        return "*" * len(text)

    return text[:visible_chars] + "*" * (len(text) - visible_chars * 2) + text[-visible_chars:]


def redact_pii(text: str) -> str:
    """
    Redact all detected PII from text.

    Args:
        text: Text containing potential PII

    Returns:
        Text with PII replaced by [REDACTED]
    """
    if not text:
        return text

    result = text
    for pii_type, pattern in PII_PATTERNS.items():
        result = pattern.sub(f"[{pii_type.upper()}_REDACTED]", result)

    return result


class GDPRHandler:
    """
    GDPR compliance handler for data operations.

    Provides:
    - PII detection and redaction
    - Data retention management
    - Right to erasure handling
    - Audit logging
    """

    def __init__(
        self,
        retention_days: int = 90,
        anonymization_salt: str = "",
        enable_pii_detection: bool = True,
    ):
        """
        Initialize GDPR handler.

        Args:
            retention_days: Days to retain data
            anonymization_salt: Salt for anonymization
            enable_pii_detection: Enable PII scanning
        """
        self.retention_days = retention_days
        self.anonymization_salt = anonymization_salt
        self.enable_pii_detection = enable_pii_detection

    def process_for_logging(
        self,
        data: Dict[str, Any],
        fields_to_anonymize: List[str] = None,
    ) -> Dict[str, Any]:
        """
        Process data for GDPR-compliant logging.

        Args:
            data: Data to process
            fields_to_anonymize: Fields requiring anonymization

        Returns:
            Processed data safe for logging
        """
        fields_to_anonymize = fields_to_anonymize or ["user_id", "ip_address"]
        result = data.copy()

        # Anonymize specified fields
        for field in fields_to_anonymize:
            if field in result and result[field]:
                if field == "ip_address":
                    result[f"{field}_hash"] = anonymize_ip(result[field])
                else:
                    result[f"{field}_hash"] = anonymize_user_id(
                        result[field],
                        self.anonymization_salt,
                    )
                del result[field]

        # Check for PII in text fields
        if self.enable_pii_detection:
            text_fields = ["prompt", "response", "content", "message"]
            for field in text_fields:
                if field in result and isinstance(result[field], str):
                    detection = detect_pii(result[field])
                    if detection.risk_level == "high":
                        # Redact high-risk PII
                        result[field] = redact_pii(result[field])
                        result[f"{field}_pii_detected"] = True
                    elif detection.contains_pii:
                        result[f"{field}_pii_risk"] = detection.risk_level

        return result

    def get_retention_cutoff(self) -> datetime:
        """Get the datetime cutoff for data retention."""
        return datetime.utcnow() - timedelta(days=self.retention_days)

    def anonymize_for_export(
        self,
        records: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        Anonymize records for GDPR data export.

        Args:
            records: Records to export

        Returns:
            Anonymized records suitable for data subject access request
        """
        anonymized = []
        for record in records:
            clean = {}
            for key, value in record.items():
                # Skip internal IDs
                if key.endswith("_id") and key != "request_id":
                    continue
                # Skip hashes
                if key.endswith("_hash"):
                    continue
                # Include other fields
                clean[key] = value

            anonymized.append(clean)

        return anonymized

    def prepare_deletion_report(
        self,
        user_id: str,
        deleted_count: int,
    ) -> Dict[str, Any]:
        """
        Prepare a deletion confirmation report.

        Args:
            user_id: User whose data was deleted
            deleted_count: Number of records deleted

        Returns:
            Deletion confirmation report
        """
        return {
            "action": "data_deletion",
            "user_id_hash": anonymize_user_id(user_id, self.anonymization_salt),
            "records_deleted": deleted_count,
            "deletion_timestamp": datetime.utcnow().isoformat(),
            "retention_policy_days": self.retention_days,
            "confirmation": "All personal data has been permanently deleted",
        }
