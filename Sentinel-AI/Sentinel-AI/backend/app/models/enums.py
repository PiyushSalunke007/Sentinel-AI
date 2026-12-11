from datetime import datetime, timezone
from enum import Enum


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class IncidentType(str, Enum):
    FIRE = "FIRE"
    SMOKE = "SMOKE"
    INTRUSION = "INTRUSION"
    ACCIDENT = "ACCIDENT"
    ABANDONED_OBJECT = "ABANDONED_OBJECT"
    FALL = "FALL"
    VIOLENCE = "VIOLENCE"
    CROWD_ANOMALY = "CROWD_ANOMALY"


class IncidentStatus(str, Enum):
    DETECTED = "DETECTED"
    FALSE_POSITIVE = "FALSE_POSITIVE"
    VERIFIED = "VERIFIED"
    ESCALATED = "ESCALATED"


class Severity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class VerificationDecision(str, Enum):
    TRUE = "TRUE"
    FALSE = "FALSE"
