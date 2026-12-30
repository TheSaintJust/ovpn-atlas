import dataclasses

import pytest

from app.core.exceptions import AtlasError, EngineError, ProfileNotFound
from app.core.models import ProfileSummary
from app.core.service_registry import create_services
from app.core.settings import typed_settings


def test_typed_settings_coercion(project):
    project.set("schedule.incremental_interval_hours", "9")
    project.set("profiles.max_age_days", 30)
    typed = typed_settings(project)
    assert typed.schedule.incremental_interval_hours == 9
    assert typed.profiles.max_age_days == 30
    assert typed.http.timeout_sec == 30
    assert typed.safety.max_file_mb == 2


def test_profile_summary_is_frozen_and_labels_nation():
    s = ProfileSummary(config_id=1, identity_key="s:x", filename="x.ovpn",
                       country_code="JP", country_name="Japan")
    assert s.nation_label == "Japan (JP)"
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.filename = "y.ovpn"


def test_exception_hierarchy():
    assert issubclass(ProfileNotFound, AtlasError)
    assert issubclass(EngineError, AtlasError)


def test_service_registry_wires_real_services(project):
    svc = create_services(project)
    assert svc.profiles is not None and svc.servers is not None and svc.security is not None
    assert svc.profiles.db is svc.db and svc.servers.db is svc.db
    svc.close()
