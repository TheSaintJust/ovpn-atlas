from conftest import VALID_CFG, write_source_files
from app import reporter
from app.collector import CollectionEngine
from app.database import Database
from app.source_manager import load_sources, save_sources


def test_daily_report_and_metadata_exports_hide_secrets(project):
    sources, _ = load_sources(project.paths)
    save_sources(project.paths, [s for s in sources if s["source_key"] != "vpngate"])
    secret_cfg = VALID_CFG.replace("FAKECERTDATA", "FAKECERTDATA") + "\n<key>\nFAKESECRETKEYMATERIAL\n</key>\n"
    write_source_files(project, {"one.ovpn": secret_cfg})
    db = Database(project.paths.db_file)
    CollectionEngine(project, db).collect()

    stats = reporter.daily_cleanup(project, db)
    assert stats["integrity"] == "ok"
    report_path = project.paths.reports_dir / f"daily-{__import__('datetime').datetime.now().strftime('%Y-%m-%d')}.md"
    assert report_path.exists()
    report_text = report_path.read_text(encoding="utf-8")
    assert "FAKESECRETKEYMATERIAL" not in report_text
    assert "total" in report_text

    rows, _total = db.search_configs()
    csv_bytes = reporter.export_metadata_csv(rows)
    json_bytes = reporter.export_metadata_json(rows)
    assert b"FAKESECRETKEYMATERIAL" not in csv_bytes
    assert b"FAKESECRETKEYMATERIAL" not in json_bytes
    assert b"one.ovpn" in csv_bytes
    db.close()
