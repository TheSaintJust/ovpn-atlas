"""Central exception hierarchy. Services raise these; the GUI maps them
to actionable messages. Messages must never contain secrets."""


class AtlasError(RuntimeError):
    """Base for all domain errors."""


class ProfileNotFound(AtlasError):
    pass


class ProfileBlockedByPolicy(AtlasError):
    def __init__(self, reasons, message=None):
        self.reasons = tuple(reasons or ())
        super().__init__(message or "Profile blocked by security policy: " + "; ".join(self.reasons))


class EngineUnavailable(AtlasError):
    pass


class EngineError(AtlasError):
    pass


class AuthenticationFailed(EngineError):
    pass


class ConnectionTimeout(EngineError):
    pass


class CredentialStoreError(AtlasError):
    pass


class JobCancelled(AtlasError):
    pass
