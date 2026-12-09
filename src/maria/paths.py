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
    """Create a directory readable only by the current user (POSIX 0700)."""
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            mode = stat.S_IMODE(path.stat().st_mode)
            if mode & 0o077:
                path.chmod(0o700)
        except OSError:
            pass
    return path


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
