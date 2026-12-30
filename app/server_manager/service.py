"""ServerQueryService (CONTRACTS §8): read-only search over the database."""
from app.profile_manager.service import row_to_summary


class ServerQueryService:
    def __init__(self, config, db):
        self.config = config
        self.db = db

    def search(self, *, country_codes=(), providers=(), source_keys=(), text="",
               validation="", archive_status="", lifecycle=None,
               sort="ranked", limit=50, offset=0):
        rows, total = self.db.search_profiles(
            country_codes=country_codes, providers=providers, source_keys=source_keys,
            text=text, validation_status=validation, archive_status=archive_status,
            lifecycle=(lifecycle.value if hasattr(lifecycle, "value") else (lifecycle or "")),
            sort=sort, limit=limit, offset=offset)
        return [row_to_summary(r) for r in rows], total
