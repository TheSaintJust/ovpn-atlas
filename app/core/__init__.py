"""Shared contracts: models, events, exceptions, service registry."""
from app.core.exceptions import (
    AtlasError,
    AuthenticationFailed,
    ConnectionTimeout,
    CredentialStoreError,
    EngineError,
    EngineUnavailable,
    JobCancelled,
    ProfileBlockedByPolicy,
    ProfileNotFound,
)
from app.core.models import (
    ConnectionInfo,
    ConnectionOutcome,
    ConnectionState,
    PolicyDecision,
    ProfileState,
    ProfileSummary,
    TrustTier,
)

__all__ = [
    "AtlasError", "AuthenticationFailed", "ConnectionTimeout",
    "CredentialStoreError", "EngineError", "EngineUnavailable",
    "JobCancelled", "ProfileBlockedByPolicy", "ProfileNotFound",
    "ConnectionInfo", "ConnectionOutcome", "ConnectionState",
    "PolicyDecision", "ProfileState", "ProfileSummary", "TrustTier",
]
