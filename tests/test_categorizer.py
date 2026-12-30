from pathlib import Path

from app.categorizer import categorize, sanitize_component


def test_sanitize_windows_reserved_and_chars():
    assert sanitize_component("CON") == "CON_"
    assert sanitize_component('a<b>:"/\\|?*c') == "a-b--------c"
    assert sanitize_component("") == "Unknown"
    assert sanitize_component("  spaced  name ") == "spaced name"


def test_country_and_provider_from_entry():
    cat = categorize({"country_code": "JP", "country_name": "Japan", "provider": "Some Operator"},
                     {"name": "VPNGate"}, "public-vpn-1.ovpn")
    assert cat.country_code == "JP" and cat.provider == "Some Operator"
    assert cat.library_relpath == Path("Japan (JP)") / "Some Operator" / "public-vpn-1.ovpn"


def test_unknown_country_and_provider_fallback():
    cat = categorize({}, {"name": "Local import folder"}, "mine.ovpn")
    assert cat.country_code == "" and cat.provider == "Local import folder"
    assert cat.library_relpath.parts[0] == "Unknown"


def test_filename_sanitized_and_extension_forced():
    cat = categorize({}, {"name": "S"}, "bad:name.txt")
    assert cat.library_relpath.name == "bad-name.ovpn"
