"""Who can open Maria's files: Windows ACL rules (tested on any platform) and POSIX modes."""
from __future__ import annotations

import os
import stat

import pytest

from maria import winacl
from maria.paths import Paths, ensure_private_dir, privacy_problems, repair_privacy
from maria.winacl import (ADMINISTRATORS, CREATOR_OWNER, SYSTEM, Ace, assess, build_acl, parse_acl, parse_sid,
                          private_sddl, sid_bytes)

USER = "S-1-5-21-1004336348-1177238915-682003330-1001"
OTHER = "S-1-5-21-1004336348-1177238915-682003330-1002"
FULL, MODIFY, READ = 0x001F01FF, 0x001301BF, 0x001200A9
INHERIT = winacl.OBJECT_INHERIT | winacl.CONTAINER_INHERIT


def private_aces():
    return [Ace(0, INHERIT, FULL, USER), Ace(0, INHERIT, FULL, SYSTEM), Ace(0, INHERIT, FULL, ADMINISTRATORS)]


def test_sids_and_acls_round_trip_through_bytes():
    assert parse_sid(sid_bytes(USER)) == USER
    assert parse_sid(sid_bytes("S-1-1-0")) == "S-1-1-0"
    aces = private_aces() + [Ace(1, 0, READ, "S-1-1-0"), Ace(5, 0, 0, "")]
    parsed = parse_acl(build_acl(aces))
    assert [(a.kind, a.flags, a.mask, a.sid) for a in parsed[:4]] == [(a.kind, a.flags, a.mask, a.sid) for a in aces[:4]]
    assert parsed[4].kind == 5 and parsed[4].sid == ""
    with pytest.raises(winacl.PrivacyError):
        parse_acl(build_acl(aces)[:20])


def test_a_private_folder_passes():
    assert assess(USER, private_aces(), USER, directory=True) == []
    # Denials, harmless rights and CREATOR OWNER templates do not expose anything.
    extra = [Ace(1, 0, FULL, "S-1-1-0"), Ace(0, 0, 0x00120080, "S-1-5-11"),
             Ace(0, INHERIT | winacl.INHERIT_ONLY, FULL, CREATOR_OWNER)]
    assert assess(ADMINISTRATORS, private_aces() + extra, USER, directory=True) == []


def test_a_folder_inheriting_from_the_drive_root_is_flagged():
    # What C:\Maria would inherit: Authenticated Users may modify, Users may read.
    aces = private_aces() + [Ace(0, INHERIT, MODIFY, "S-1-5-11"), Ace(0, INHERIT, READ, "S-1-5-32-545")]
    problems = assess(USER, aces, USER, directory=True)
    assert any("Authenticated Users" in p for p in problems) and any("Users" in p for p in problems)


def test_null_lists_foreign_owners_unknown_entries_and_missing_inheritance_are_flagged():
    assert "anyone" in assess(USER, None, USER, directory=True)[0]
    assert any("owned by another account" in p for p in assess(OTHER, private_aces(), USER, directory=False))
    assert any("another account" in p for p in assess(USER, private_aces() + [Ace(0, 0, READ, OTHER)], USER,
                                                       directory=False))
    assert any("cannot check" in p for p in assess(USER, private_aces() + [Ace(9, 0, 0, "")], USER, directory=False))
    flat = [Ace(0, 0, FULL, USER), Ace(0, 0, FULL, SYSTEM)]
    assert any("pass private permissions on" in p for p in assess(USER, flat, USER, directory=True))
    assert assess(USER, flat, USER, directory=False) == []
    later = assess(USER, private_aces() + [Ace(0, INHERIT | winacl.INHERIT_ONLY, READ, "S-1-1-0")], USER,
                   directory=True)
    assert any("Everyone" in p and "new files" in p for p in later)


def test_private_descriptor_and_non_windows_behaviour(tmp_path):
    assert private_sddl(USER) == f"D:P(A;OICI;FA;;;{USER})(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"
    if os.name != "nt":
        assert winacl.check(tmp_path) == []


def test_windows_folders_are_created_with_the_private_list(tmp_path, monkeypatch):
    made = []

    def fake_create(path):
        made.append(path)
        path.mkdir()

    monkeypatch.setattr(winacl, "create_private_dir", fake_create)
    monkeypatch.setattr(os, "name", "nt")
    ensure_private_dir(tmp_path / "Maria")
    ensure_private_dir(tmp_path / "Maria")                 # already there: left alone
    monkeypatch.setattr(winacl, "create_private_dir", lambda path: (_ for _ in ()).throw(winacl.PrivacyError("x")))
    ensure_private_dir(tmp_path / "Fallback")              # an odd setup still gets a folder; doctor reports it
    monkeypatch.setattr(os, "name", "posix")
    assert made == [tmp_path / "Maria"] and (tmp_path / "Fallback").is_dir()


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_posix_modes_are_checked_and_repaired(tmp_path):
    paths = Paths.resolve(home=tmp_path / "home").ensure()
    paths.secrets_file.write_text("{}")
    paths.secrets_file.chmod(0o644)                         # inside a 0700 folder: shielded, not a problem
    assert privacy_problems(paths) == []
    paths.data_dir.chmod(0o755)
    problems = privacy_problems(paths)
    assert len(problems) == 1 and "Data folder" in problems[0] and "755" in problems[0]
    changed = repair_privacy(paths)
    assert any("Data folder" in c for c in changed) and any("API keys" in c for c in changed)
    assert stat.S_IMODE(paths.data_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE(paths.secrets_file.stat().st_mode) == 0o600
    assert privacy_problems(paths) == []


@pytest.mark.skipif(os.name != "nt", reason="the real Windows security calls")
def test_on_windows_a_private_folder_is_created_checked_widened_and_repaired(tmp_path):
    import subprocess
    folder = tmp_path / "Maria"
    winacl.create_private_dir(folder)
    owner, aces = winacl.read_security(folder)
    assert owner and aces is not None
    assert winacl.check(folder) == [], winacl.describe(aces) if hasattr(winacl, "describe") else aces
    # Let Everyone read it, as a careless share or a migrated profile might: she must notice.
    subprocess.run(["icacls", str(folder), "/grant", "*S-1-1-0:(OI)(CI)R"], check=True, capture_output=True)
    assert winacl.check(folder), "a folder anyone can read must be reported"
    winacl.make_private(folder)
    assert winacl.check(folder) == []
    note = folder / "secrets.json"
    note.write_text("{}")                                    # a file made inside inherits the private list
    assert winacl.check(note) == []
