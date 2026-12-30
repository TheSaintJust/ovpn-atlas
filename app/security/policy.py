"""SecurityPolicy (CONTRACTS §3).

Inspection is static analysis of an untrusted profile, never execution.
Decisions: invalid syntax → BLOCK; local-command directives → BLOCK unless
the user has explicitly confirmed this exact SHA256; other warnings,
credential-requiring profiles, and unknown/disabled sources → WARN until
confirmed for that exact content.
"""
from dataclasses import dataclass, field

from app.config import now_iso
from app.core.models import PolicyDecision
from app.core.settings import typed_settings
from app.validator import validate_bytes


@dataclass(frozen=True)
class InspectionReport:
    decision: PolicyDecision
    reasons: tuple = ()
    checked_at: str = field(default_factory=now_iso)


class SecurityPolicy:
    def __init__(self, config, db):
        self.config = config
        self.db = db
        typed = typed_settings(config)
        self._max_bytes = typed.safety.max_file_mb * 1024 * 1024

    def has_confirmation(self, config_id, sha256) -> bool:
        row = self.db.conn.execute(
            """SELECT COUNT(*) AS n FROM policy_confirmations
               WHERE config_id=? AND sha256=? AND decision='warn_acknowledged'""",
            (config_id, sha256)).fetchone()
        return bool(row and row["n"] > 0)

    def inspect(self, profile, data: bytes) -> InspectionReport:
        result = validate_bytes(data, profile.filename, max_bytes=self._max_bytes)
        if result.status == "invalid":
            return InspectionReport(PolicyDecision.BLOCK, tuple(result.errors))
        confirmed = self.has_confirmation(profile.config_id, profile.sha256)
        exec_reasons = [w for w in result.warnings if "runs local commands" in w]
        if exec_reasons and not confirmed:
            return InspectionReport(PolicyDecision.BLOCK, tuple(
                exec_reasons + ["Explicit confirmation of this exact file (SHA256) is required"]))
        warn_reasons = [w for w in result.warnings if w not in exec_reasons]
        warn_reasons += [i for i in result.info if i.startswith("Requires auth-user-pass")]
        source = self.db.source_by_key(profile.source_key) if profile.source_key else None
        if profile.source_key and (source is None or not source.get("enabled")):
            warn_reasons.append(f"Source '{profile.source_key}' is not currently enabled/known")
        if warn_reasons and not confirmed:
            return InspectionReport(PolicyDecision.WARN, tuple(warn_reasons))
        notes = []
        if confirmed and (exec_reasons or warn_reasons):
            notes.append("User confirmed this exact content (SHA256) previously")
        if exec_reasons and confirmed:
            notes.append("Confirmed profile contains local-command directives — connect only if you trust it")
        return InspectionReport(PolicyDecision.ALLOW, tuple(notes) or ("Passed security inspection",))
