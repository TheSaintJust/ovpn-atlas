"""Dashboard export helpers (the wired-to-real-files core of the UI)."""
import zipfile
from io import BytesIO

from conftest import VALID_CFG, write_source_files
from app.collector import CollectionEngine
from app.database import Database
from app.main import build_zip_bytes, export_to_folder
from app.source_manager import load_sources, save_sources


def test_export_selected_to_folder_and_zip(project, tmp_path):
    sources, _ = load_sources(project.paths)
    save_sources(project.paths, [s for s in sources if s["source_key"] != "vpngate"])
    write_source_files(project, {
        "one.ovpn": VALID_CFG,
        "two.ovpn": VALID_CFG.replace("1194", "1195"),
    })
    db = Database(project.paths.db_file)
    CollectionEngine(project, db).collect()
    rows, total = db.search_configs()
    assert total == 2

    dest = tmp_path / "my-export"
    folder, copied = export_to_folder(project, db, rows, dest)
    assert copied == 2 and len(list(folder.glob("*.ovpn"))) == 2
    exports = db.list_exports()
    assert exports and exports[0]["format"] == "folder" and exports[0]["item_count"] == 2

    blob = build_zip_bytes(project, rows)
    with zipfile.ZipFile(BytesIO(blob)) as zf:
        assert len(zf.namelist()) == 2
        contents = b"".join(zf.read(n) for n in zf.namelist())
        assert b"203.0.113.10" in contents
    db.close()
