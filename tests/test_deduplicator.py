from app.deduplicator import archive_filename, collision_safe_name, is_duplicate, sha256_bytes, sha256_file


def test_known_hash_vector():
    assert sha256_bytes(b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_duplicate_detection():
    assert is_duplicate("abc", {"abc", "def"})
    assert not is_duplicate("xyz", {"abc"})


def test_archive_filename_uses_hash():
    sha = "a" * 64
    assert archive_filename("my server.ovpn", sha) == "my server.aaaaaaaa.ovpn"


def test_collision_safe_name_never_reuses():
    sha = "b" * 64
    assert collision_safe_name("x.ovpn", sha, lambda n: False) == "x.ovpn"
    assert collision_safe_name("x.ovpn", sha, lambda n: n == "x.ovpn") == "x.bbbbbbbb.ovpn"


def test_sha256_file(tmp_path):
    p = tmp_path / "f.ovpn"
    p.write_bytes(b"abc")
    assert sha256_file(p) == sha256_bytes(b"abc")
