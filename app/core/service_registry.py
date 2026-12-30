"""Composition root: builds the service graph for a Config.

Services added by later stages (connection, background, notifications)
register here; until then their fields simply do not exist yet — the
registry never fabricates a service.
"""
from dataclasses import dataclass

from app.config import Config
from app.database import Database
from app.profile_manager import ProfileService
from app.security import SecurityPolicy
from app.server_manager import ServerQueryService


@dataclass
class Services:
    config: Config
    db: Database
    profiles: ProfileService
    servers: ServerQueryService
    security: SecurityPolicy

    def close(self):
        self.db.close()


def create_services(config=None, db=None) -> Services:
    cfg = config or Config()
    database = db or Database(cfg.paths.db_file)
    return Services(
        config=cfg,
        db=database,
        profiles=ProfileService(cfg, database),
        servers=ServerQueryService(cfg, database),
        security=SecurityPolicy(cfg, database),
    )
