"""Execute the real Streamlit script headlessly (AppTest) against a temp project.

This proves the dashboard code path runs end-to-end without exceptions;
the browser session itself is covered by the START.ps1 health check.
"""
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")


def test_dashboard_script_runs(project, monkeypatch):
    monkeypatch.setenv("OVPN_MANAGER_ROOT", str(project.paths.root))
    script = Path(__file__).resolve().parent.parent / "app" / "main.py"
    at = st_testing.AppTest.from_file(str(script), default_timeout=60)
    at.run()
    assert not at.exception, f"Dashboard raised: {[str(e.value) for e in at.exception]}"
    # Overview page (default) renders metric widgets
    assert len(at.metric) >= 1
    assert any("OVPN Manager" in (el.value or "") for el in at.sidebar.title)
