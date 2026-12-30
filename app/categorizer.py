"""Country/provider categorization and Windows-safe library paths.

Country is only recorded when a source reliably provides it; the app
never guesses a country from a hostname or IP address.
"""
import re
from dataclasses import dataclass
from pathlib import Path

RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}


def sanitize_component(name, fallback="Unknown"):
    text = str(name or "").strip()
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", text)
    text = text.strip(" .")
    text = re.sub(r"\s+", " ", text)
    if not text:
        return fallback
    if text.upper() in RESERVED:
        text = text + "_"
    return text[:80].strip(" .") or fallback


@dataclass
class Category:
    country_code: str
    country_name: str
    provider: str
    library_relpath: Path  # relative to database/configurations

    def country_folder(self):
        if self.country_name and self.country_code:
            return sanitize_component(f"{self.country_name} ({self.country_code})", "Unknown")
        return sanitize_component(self.country_name or self.country_code or "Unknown", "Unknown")


def _norm_country(code, name):
    code = str(code or "").strip().upper()
    name = str(name or "").strip()
    if not code and len(name) == 2 and name.isalpha():
        code, name = name.upper(), ""
    if code == "UK":
        code = "GB"
    return code, name


def categorize(entry_meta: dict, source_cfg: dict, filename: str) -> Category:
    entry_meta = entry_meta or {}
    source_cfg = source_cfg or {}
    code, cname = _norm_country(
        entry_meta.get("country_code") or source_cfg.get("country_code", ""),
        entry_meta.get("country_name") or source_cfg.get("country_name", ""))
    if not code and not cname and entry_meta.get("country"):
        raw = str(entry_meta["country"]).strip()
        if len(raw) <= 3:
            code, cname = _norm_country(raw, "")
        else:
            code, cname = _norm_country("", raw)

    provider = (entry_meta.get("provider") or entry_meta.get("operator") or
                source_cfg.get("provider") or source_cfg.get("name") or "Unknown Provider")
    provider = sanitize_component(provider, "Unknown Provider")

    cat = Category(country_code=code, country_name=cname, provider=provider,
                   library_relpath=Path())
    safe_file = sanitize_component(Path(filename or "config.ovpn").name, "config.ovpn")
    if not safe_file.lower().endswith(".ovpn"):
        safe_file = Path(safe_file).stem + ".ovpn"
    cat.library_relpath = Path(cat.country_folder()) / provider / safe_file
    return cat
