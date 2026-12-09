"""Where Maria keeps her things.

Everything lives in two private folders (configuration and data). ``MARIA_HOME``
puts both under one directory, which is handy for portable installs and tests.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import stat
import tempfile


def _default_config_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
        return base / "Maria"
    return Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "maria"


def _default_data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        return base / "Maria"
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "maria"


@dataclass(frozen=True)
class Paths:
    """Resolved locations. Construct once and pass around (easy to test)."""

    config_dir: Path
    data_dir: Path
    settings_file: Path

    @classmethod
    def resolve(cls, home: str | os.PathLike | None = None, config: str | os.PathLike | None = None) -> "Paths":
        """Precedence: explicit args, then ``MARIA_HOME`` / ``MARIA_CONFIG``, then platform defaults."""
        home = home or os.environ.get("MARIA_HOME")
        if home:
            root = Path(home).expanduser().absolute()
            config_dir, data_dir = root / "config", root / "data"
        else:
            config_dir, data_dir = _default_config_dir(), _default_data_dir()
        config = config or os.environ.get("MARIA_CONFIG")
        settings_file = Path(config).expanduser().absolute() if config else config_dir / "settings.json"
        return cls(config_dir=config_dir, data_dir=data_dir, settings_file=settings_file)

    @property
    def secrets_file(self) -> Path:
        return self.config_dir / "secrets.json"

    @property
    def mcp_file(self) -> Path:
        return self.config_dir / "mcp.json"

    @property
    def db_file(self) -> Path:
        return self.data_dir / "maria.db"

    @property
    def journal_file(self) -> Path:
        return self.data_dir / "MARIA_MEMORY.md"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def index_dir(self) -> Path:
        return self.data_dir / "index"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    def ensure(self) -> "Paths":
        for directory in (self.config_dir, self.data_dir):
            ensure_private_dir(directory)
        return self


def ensure_private_dir(path: Path) -> Path:
    """Create a directory only you can open: mode 0700 on POSIX, a protected private ACL on Windows."""
    if os.name == "nt":
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                from maria import winacl
                winacl.create_private_dir(path)
            except Exception:    # an unusual Windows setup: an ordinary folder, which `maria doctor` then reports
                path.mkdir(parents=True, exist_ok=True)
        return path
    path.mkdir(parents=True, exist_ok=True)
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & 0o077:
            path.chmod(0o700)
    except OSError:
        pass
    return path


def private_targets(paths: "Paths") -> list[tuple[str, Path]]:
    """Maria's own private places, as (label, path)."""
    return [("Configuration folder", paths.config_dir), ("Data folder", paths.data_dir),
            ("Note index", paths.index_dir), ("Note backups", paths.backups_dir), ("API keys", paths.secrets_file),
            ("Archive database", paths.db_file)]


def privacy_problems(paths: "Paths") -> list[str]:
    """Plain-words problems with who can open Maria's files. Empty when everything is private."""
    problems: list[str] = []
    for label, target in private_targets(paths):
        if not target.exists():
            continue
        if os.name == "nt":
            from maria import winacl
            problems += [f"{label} ({target}) {problem}." for problem in winacl.check(target)]
            continue
        try:
            mode = stat.S_IMODE(target.stat().st_mode)
            # A file inside a folder others cannot enter is safe whatever its own mode.
            shielded = target.is_file() and not stat.S_IMODE(target.parent.stat().st_mode) & 0o077
        except OSError:
            continue
        if mode & 0o077 and not shielded:
            problems.append(f"{label} ({target}) can be opened by other users (mode {mode:o}).")
    return problems


def repair_privacy(paths: "Paths") -> list[str]:
    """Make Maria's own folders and files private again. Returns what was changed."""
    changed: list[str] = []
    for label, target in private_targets(paths):
        if not target.exists():
            continue
        if os.name == "nt":
            from maria import winacl
            if target.is_dir() and winacl.check(target):
                winacl.make_private(target)
                changed.append(f"{label}: now only you, SYSTEM and Administrators")
            continue
        mode = stat.S_IMODE(target.stat().st_mode)
        wanted = 0o700 if target.is_dir() else 0o600
        if mode & 0o077:     # files are tightened too, even when their folder already shields them
            target.chmod(wanted)
            changed.append(f"{label}: mode {mode:o} → {wanted:o}")
    return changed


def atomic_write(path: Path, data: bytes | str, mode: int = 0o600) -> None:
    """Write to a temporary sibling, flush, fsync, then atomically replace."""
    payload = data.encode("utf-8") if isinstance(data, str) else data
    ensure_private_dir(path.parent)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix="." + path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if os.name != "nt":
            os.chmod(temporary, mode)
        os.replace(temporary, path)
        temporary = ""
    finally:
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass
