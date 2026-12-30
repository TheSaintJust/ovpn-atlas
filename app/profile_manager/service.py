"""ProfileService: lifecycle, eligibility, trust and connection outcomes.

Eligibility is policy-driven (SecurityPolicy): a syntactically valid
profile is VALIDATED, and becomes ELIGIBLE only when inspection returns
ALLOW or a WARN the user confirmed for that exact SHA256.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import now_iso, parse_iso
from app.core.exceptions import ProfileNotFound
from app.core.models import ConnectionOutcome, PolicyDecision, ProfileState, ProfileSummary, TrustTier
from app.core.settings import typed_settings
from app.security.policy import InspectionReport


def _lifecycle_of(row):
    raw = str(row.get("lifecycle_state") or "").lower()
    for state in ProfileState:
        if state.value == raw:
            return state
    return ProfileState.DOWNLOADED if row.get("validation_status") == "invalid" else ProfileState.VALIDATED


def _trust_of(row):
    return TrustTier.USER_TRUSTED if str(row.get("trust_tier") or "").lower() == "user_trusted" else TrustTier.UNKNOWN


def row_to_summary(row) -> ProfileSummary:
    return ProfileSummary(
        config_id=int(row["id"]),
        identity_key=row.get("identity_key") or "",
        filename=row.get("filename") or "",
        country_code=row.get("country_code") or "",
        country_name=row.get("country_name") or "",
        provider=row.get("provider") or "",
        source_key=row.get("joined_source_key") or row.get("source_name") or "",
        validation_status=row.get("validation_status") or "",
        archive_status=row.get("archive_status") or "",
        lifecycle=_lifecycle_of(row),
        trust=_trust_of(row),
        sha256=row.get("sha256") or "",
        first_seen_at=row.get("first_seen_at") or "",
        last_seen_at=row.get("last_seen_at") or "",
        last_connection_at=row.get("last_connection_at"),
        connection_successes=int(row.get("connection_successes") or 0),
        connection_failures=int(row.get("connection_failures") or 0),
        ping=int(row.get("ping") or 0),
        speed=int(row.get("speed") or 0),
    )


class ProfileService:
    def __init__(self, config, db):
        self.config = config
        self.db = db

    def _row(self, config_id):
        rows = self.db.get_configs_by_ids([config_id])
        return rows[0] if rows else None

    def get(self, config_id: int):
        row = self._row(config_id)
        return row_to_summary(row) if row else None

    def current_file(self, config_id: int) -> Path:
        row = self._row(config_id)
        if not row:
            raise ProfileNotFound(f"Configuration #{config_id} not found")
        for key in ("library_path", "archive_path"):
            rel = row.get(key) or ""
            if rel:
                p = self.config.paths.root / rel
                if p.exists():
                    return p
        raise ProfileNotFound(f"Configuration #{config_id} has no file on disk (library/archive missing)")

    def set_trust(self, config_id: int, tier: TrustTier) -> None:
        if not self._row(config_id):
            raise ProfileNotFound(f"Configuration #{config_id} not found")
        self.db.conn.execute(
            "UPDATE configurations SET trust_tier=?, updated_at=? WHERE id=?",
            (tier.value, now_iso(), config_id))
        self.db.conn.commit()

    def confirm_warning(self, config_id: int, note: str = "") -> None:
        """Record the user's explicit confirmation for this exact SHA256."""
        row = self._row(config_id)
        if not row:
            raise ProfileNotFound(f"Configuration #{config_id} not found")
        self.db.conn.execute(
            """INSERT INTO policy_confirmations(config_id,sha256,decision,note,acknowledged_at)
               VALUES(?,?,?,?,?)""",
            (config_id, row["sha256"], "warn_acknowledged", note, now_iso()))
        self.db.conn.commit()

    def is_expired(self, summary: ProfileSummary, now=None) -> bool:
        days = typed_settings(self.config).profiles.max_age_days
        if days <= 0:
            return False
        last = parse_iso(summary.last_seen_at)
        if last is None:
            return False
        now = now or datetime.now(timezone.utc)
        return (now - last) > timedelta(days=days)

    def evaluate_eligibility(self, config_id: int, policy) -> InspectionReport:
        summary = self.get(config_id)
        if summary is None:
            raise ProfileNotFound(f"Configuration #{config_id} not found")
        if self.is_expired(summary):
            report = InspectionReport(PolicyDecision.BLOCK,
                                      (f"Profile expired (last seen {summary.last_seen_at}); re-collect to refresh",))
        else:
            try:
                data = self.current_file(config_id).read_bytes()
            except Exception as e:
                report = InspectionReport(PolicyDecision.BLOCK, (f"Profile file unavailable: {e}",))
            else:
                report = policy.inspect(summary, data)
        eligible = report.decision is PolicyDecision.ALLOW or (
            report.decision is PolicyDecision.WARN and policy.has_confirmation(summary.config_id, summary.sha256))
        new_state = ProfileState.ELIGIBLE.value if eligible else ProfileState.VALIDATED.value
        if summary.validation_status == "invalid":
            new_state = ProfileState.DOWNLOADED.value
        self.db.conn.execute(
            "UPDATE configurations SET lifecycle_state=?, updated_at=? WHERE id=?",
            (new_state, now_iso(), config_id))
        self.db.conn.commit()
        return report

    def record_connection_outcome(self, config_id: int, outcome, started_at=None,
                                  ended_at=None, error="", external_ip="", assigned_ip="") -> int:
        row = self._row(config_id)
        if not row:
            raise ProfileNotFound(f"Configuration #{config_id} not found")
        outcome_value = outcome.value if isinstance(outcome, ConnectionOutcome) else str(outcome)
        ended = ended_at or now_iso()
        if outcome_value == ConnectionOutcome.CONNECTED.value:
            self.db.conn.execute(
                """UPDATE configurations SET last_connection_at=?, connection_successes=connection_successes+1,
                   lifecycle_state='eligible', updated_at=? WHERE id=?""",
                (ended, now_iso(), config_id))
        elif outcome_value == ConnectionOutcome.FAILED.value:
            self.db.conn.execute(
                """UPDATE configurations SET last_connection_at=?, connection_failures=connection_failures+1,
                   updated_at=? WHERE id=?""",
                (ended, now_iso(), config_id))
        cur = self.db.conn.execute(
            """INSERT INTO connection_history(config_id,identity_key,started_at,ended_at,outcome,
               final_state,error,external_ip,assigned_ip) VALUES(?,?,?,?,?,?,?,?,?)""",
            (config_id, row.get("identity_key") or "", started_at, ended, outcome_value,
             outcome_value, str(error)[:500], external_ip, assigned_ip))
        self.db.conn.commit()
        return cur.lastrowid

    def connection_history(self, config_id: int, limit=20):
        rows = self.db.conn.execute(
            "SELECT * FROM connection_history WHERE config_id=? ORDER BY id DESC LIMIT ?",
            (config_id, int(limit))).fetchall()
        return [dict(r) for r in rows]
