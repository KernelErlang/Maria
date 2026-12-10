"""The installers' safety rules: they remove only what they made, keep her data, and never edit other lines."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
INSTALL_SH = ROOT / "install.sh"
pytestmark = pytest.mark.skipif(os.name == "nt" or not shutil.which("sh"), reason="POSIX installer")


def run(home: Path, *args: str, **extra_env: str) -> subprocess.CompletedProcess:
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "SHELL": "/bin/bash", **extra_env}
    return subprocess.run(["sh", str(INSTALL_SH), *args], env=env, capture_output=True, text=True, timeout=60)


def test_the_installer_parses_and_explains_itself(tmp_path):
    assert subprocess.run(["sh", "-n", str(INSTALL_SH)]).returncode == 0
    shown = run(tmp_path, "--help")
    assert shown.returncode == 0 and "--uninstall" in shown.stdout
    refused = run(tmp_path, "--bogus")
    assert refused.returncode != 0 and "Unknown option" in refused.stderr
    assert run(tmp_path, "--extras", "pdf;rm -rf ~").returncode != 0      # extras are names, nothing else


def test_uninstall_removes_only_its_own_work_and_keeps_her_data(tmp_path):
    home = tmp_path / "home"
    program = home / ".local/share/maria-app"
    (program / "venv").mkdir(parents=True)
    (program / ".maria-installer").write_text("made by the installer\n")
    launcher = home / ".local/bin/maria"
    launcher.parent.mkdir(parents=True)
    launcher.write_text("#!/bin/sh\n# maria-installer: starts Maria.\n")
    data = home / ".local/share/maria"
    data.mkdir(parents=True)
    (data / "maria.db").write_text("her memories")
    (home / ".profile").write_text('umask 022\nexport PATH="/x:$PATH"  # maria-installer\nexport EDITOR=vi\n')

    done = run(home, "--uninstall")
    assert done.returncode == 0, done.stderr
    assert not program.exists() and not launcher.exists()
    assert (data / "maria.db").read_text() == "her memories"                 # her data is never touched
    assert (home / ".profile").read_text() == "umask 022\nexport EDITOR=vi\n"  # only the installer's line goes


def test_uninstall_leaves_alone_what_it_did_not_make(tmp_path):
    home = tmp_path / "home"
    stranger = tmp_path / "important"                       # a mistaken MARIA_INSTALL_DIR must not be deleted
    stranger.mkdir()
    (stranger / "thesis.tex").write_text("years of work")
    foreign = home / ".local/bin/maria"
    foreign.parent.mkdir(parents=True)
    foreign.write_text("#!/bin/sh\necho some other maria\n")
    done = run(home, "--uninstall", MARIA_INSTALL_DIR=str(stranger))
    assert done.returncode == 0
    assert (stranger / "thesis.tex").exists() and foreign.exists()
    assert "left alone" in done.stderr


def test_windows_installer_files_keep_their_shape():
    ps1 = (ROOT / "install.ps1").read_bytes()
    assert ps1.isascii()                                    # Windows PowerShell 5.1 reads BOM-less files as ANSI
    assert b"\r\n" in ps1 and b"\n'@" in ps1.replace(b"\r\n", b"\n")
    bat = (ROOT / "Install Maria.bat").read_bytes()
    assert bat.count(b"\r\n") == bat.count(b"\n") and b"install.ps1" in bat
    assert os.access(ROOT / "Install Maria.command", os.X_OK) and os.access(INSTALL_SH, os.X_OK)


def test_windows_installer_passes_no_double_quotes_to_programs():
    # Windows PowerShell 5.1 strips double quotes from arguments on their way to a program, which once broke the
    # Python one-liner that finds her icon. Code given to `python -c` must use single quotes only.
    import re
    text = (ROOT / "install.ps1").read_text()
    snippets = re.findall(r"'-c',\s*'((?:[^']|'')*)'", text)
    assert snippets and all('"' not in code for code in snippets), snippets


def test_running_an_installer_again_really_replaces_maria():
    # pip skips a web address whose version is already installed, so both installers must force Maria herself to be
    # reinstalled; otherwise an update silently changes nothing (as a user found).
    assert "--force-reinstall --no-deps" in INSTALL_SH.read_text()
    assert "'--force-reinstall', '--no-deps'" in (ROOT / "install.ps1").read_text()
