"""The client loads from inside the integration, where Home Assistant has no `coop_client` package.

The release zip ships the client as a subpackage of the integration and the manifest lists no
requirement, so the client's modules must reach each other relatively.
"""

import shutil
import subprocess
import sys
from pathlib import Path

CLIENT = Path(__file__).resolve().parent.parent / "packages" / "coop-client" / "src" / "coop_client"

_IMPORT_WITHOUT_TOP_LEVEL = """
import sys

class _NoTopLevelClient:
    def find_spec(self, name, path=None, target=None):
        if name == "coop_client" or name.startswith("coop_client."):
            raise ModuleNotFoundError(name)
        return None

sys.meta_path.insert(0, _NoTopLevelClient())
sys.path.insert(0, sys.argv[1])
import importlib
import vendoring.coop_client as client
for module in ("config", "errors", "login", "receipt_parser", "receipts", "session", "shopping",
               "tokens", "scrub"):
    importlib.import_module("vendoring.coop_client." + module)
assert "coop_client" not in sys.modules
print(client.CoopSession.__module__)
"""


def test_the_client_imports_as_a_subpackage(tmp_path: Path) -> None:
    package = tmp_path / "vendoring"
    package.mkdir()
    (package / "__init__.py").write_text("")
    shutil.copytree(CLIENT, package / "coop_client")
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [sys.executable, "-I", "-c", _IMPORT_WITHOUT_TOP_LEVEL, str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "vendoring.coop_client.session"
