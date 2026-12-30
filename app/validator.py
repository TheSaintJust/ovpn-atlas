"""OpenVPN configuration validation.

Syntactic validity only — a valid file does NOT mean its endpoint is
operational, and nothing here ever connects to a server.
"""
import re
from dataclasses import dataclass, field

VALID_PROTOS = {"udp", "tcp", "tcp-client", "tcp-server", "udp-client", "udp-server"}
BLOCK_TAGS = ("cert", "key", "ca", "tls-auth", "tls-crypt", "extra-certs", "pkcs12")
FILE_REF_DIRECTIVES = ("ca", "cert", "key", "tls-auth", "tls-crypt", "crl-verify", "dh", "pkcs12")
EXEC_DIRECTIVES = ("up", "down", "plugin", "script-security", "ipchange", "route-up")


@dataclass
class ValidationResult:
    status: str  # valid | warning | invalid
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    info: list = field(default_factory=list)
    parsed: dict = field(default_factory=dict)

    @property
    def messages(self):
        return ([f"ERROR: {m}" for m in self.errors] +
                [f"WARNING: {m}" for m in self.warnings] +
                [f"INFO: {m}" for m in self.info])


def _directive_lines(text):
    """(directive, rest, lineno) ignoring comments/blank lines."""
    out = []
    for i, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        m = re.match(r"^([A-Za-z][A-Za-z0-9_-]*)\b\s*(.*)$", line)
        if m:
            out.append((m.group(1).lower(), m.group(2).strip(), i))
    return out


def validate_text(text, filename="config.ovpn", sibling_files=None, max_bytes=2 * 1024 * 1024):
    errors, warnings, info = [], [], []
    parsed = {"remotes": [], "proto": "", "dev": "", "inline_blocks": []}

    if not str(filename).lower().endswith(".ovpn"):
        errors.append(f"File extension is not .ovpn: {filename}")
    size = len(text.encode("utf-8", "ignore"))
    if size == 0:
        errors.append("File is empty")
    if size > max_bytes:
        errors.append(f"File exceeds size limit ({size} > {max_bytes} bytes)")

    directives = _directive_lines(text)
    by_name = {}
    for name, rest, ln in directives:
        by_name.setdefault(name, []).append((rest, ln))

    # inline blocks balanced?
    for tag in BLOCK_TAGS:
        opens = len(re.findall(rf"<{tag}>", text))
        closes = len(re.findall(rf"</{tag}>", text))
        if opens != closes:
            errors.append(f"Unclosed inline block <{tag}> ({opens} open, {closes} close)")
        elif opens:
            parsed["inline_blocks"].append(tag)

    # required structure for a client config
    if "client" not in by_name:
        if "server" in by_name:
            info.append("Server-mode config (has 'server'), not a client config")
        else:
            errors.append("Missing 'client' directive (not a client config)")
    devs = by_name.get("dev", [])
    if devs:
        parsed["dev"] = devs[0][0].split()[0] if devs[0][0] else ""
        if parsed["dev"] not in ("tun", "tap"):
            warnings.append(f"Unusual dev value: '{parsed['dev']}'")
    else:
        warnings.append("No 'dev' directive")

    remotes = by_name.get("remote", [])
    if not remotes:
        errors.append("Missing required 'remote' directive")
    for rest, ln in remotes:
        parts = rest.split()
        if len(parts) < 2:
            errors.append(f"Malformed remote on line {ln}: '{rest}'")
            continue
        host, port = parts[0], parts[1]
        if not port.isdigit() or not (1 <= int(port) <= 65535):
            errors.append(f"Invalid remote port on line {ln}: '{port}'")
        parsed["remotes"].append({"host": host, "port": port})

    protos = by_name.get("proto", [])
    if protos:
        parsed["proto"] = protos[0][0].split()[0].lower() if protos[0][0] else ""
        if parsed["proto"] and parsed["proto"] not in VALID_PROTOS:
            warnings.append(f"Unusual proto value: '{parsed['proto']}'")

    if len(by_name.get("client", [])) > 1:
        warnings.append("Duplicate 'client' directive")

    # referenced external files: present alongside, or warning
    siblings = {str(s).lower() for s in (sibling_files or set())}
    for dname in FILE_REF_DIRECTIVES:
        for rest, ln in by_name.get(dname, []):
            ref = rest.split()[0] if rest.split() else ""
            if not ref or ref.startswith("<"):
                continue
            if ref.lower() not in siblings:
                warnings.append(
                    f"References external file '{ref}' ({dname}, line {ln}) not found alongside the config")
    # both an inline block and a file directive for the same kind is suspicious
    for dname, tag in (("ca", "ca"), ("cert", "cert"), ("key", "key")):
        if dname in by_name and f"<{tag}>" in text:
            warnings.append(f"Both '{dname}' file directive and inline <{tag}> block present")

    for dname in EXEC_DIRECTIVES:
        if dname in by_name:
            warnings.append(f"Config runs local commands via '{dname}' - treat with caution")
    if by_name.get("auth-user-pass"):
        arg = by_name["auth-user-pass"][0][0]
        info.append("Requires auth-user-pass" + (f" from file '{arg.split()[0]}'" if arg.split() else " (prompted/nocache)"))

    status = "invalid" if errors else ("warning" if warnings else "valid")
    return ValidationResult(status=status, errors=errors, warnings=warnings, info=info, parsed=parsed)


def validate_bytes(data, filename="config.ovpn", sibling_files=None, max_bytes=2 * 1024 * 1024):
    if data is None:
        r = ValidationResult(status="invalid", errors=["No data"])
        return r
    if len(data) > max_bytes:
        r = validate_text("", filename, sibling_files, max_bytes)
        r.errors.append(f"File exceeds size limit ({len(data)} > {max_bytes} bytes)")
        r.status = "invalid"
        return r
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("latin-1")
            r = validate_text(text, filename, sibling_files, max_bytes)
            r.warnings.append("File is not valid UTF-8 (decoded as latin-1)")
            if r.status == "valid":
                r.status = "warning"
            return r
        except Exception:
            return ValidationResult(status="invalid", errors=["File is not decodable text"])
    return validate_text(text, filename, sibling_files, max_bytes)
