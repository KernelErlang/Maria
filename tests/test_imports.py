"""Every module imports on its own, in a fresh interpreter: an import loop that only works in one order fails here."""

import pkgutil
import subprocess
import sys

import maria

SCRIPT = """
import importlib, sys
failed = []
for name in sys.argv[1:]:
    for loaded in [m for m in sys.modules if m == "maria" or m.startswith("maria.")]:
        del sys.modules[loaded]
    try:
        importlib.import_module(name)
    except Exception as exc:
        failed.append(f"{name}: {exc.__class__.__name__}: {exc}")
print("\\n".join(failed))
sys.exit(1 if failed else 0)
"""


def test_every_module_imports_first():
    names = sorted(info.name for info in pkgutil.walk_packages(maria.__path__, "maria.")
                   if not info.name.endswith("__main__"))
    assert "maria.agent.crafts" in names and len(names) > 30
    done = subprocess.run([sys.executable, "-c", SCRIPT, *names], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout + done.stderr
