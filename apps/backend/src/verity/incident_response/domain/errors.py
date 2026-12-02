class IncidentDomainError(Exception):
    """Base exception for incident domain errors."""


class InvalidIncidentError(IncidentDomainError):
    """Raised when incident data violates domain invariants."""


class InvalidIncidentTransitionError(IncidentDomainError):
    """Raised when a status transition is not allowed."""


class IncidentConcurrencyError(IncidentDomainError):
    """Raised when the incident changed after it was read (optimistic locking)."""
