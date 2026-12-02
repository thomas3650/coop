"""Tests for the Antigravity PreToolUse guard hook and its configuration."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_GUARD_PATH = _ROOT / ".agents" / "hooks" / "guard.py"
_HOOKS_JSON_PATH = _ROOT / ".agents" / "hooks.json"


def _load_guard() -> ModuleType:
    assert _GUARD_PATH.is_file(), f"Missing guard hook at {_GUARD_PATH}"
    spec = importlib.util.spec_from_file_location("agent_guard", _GUARD_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _read_payload(
    path: str,
    *,
    tool: str = "read_file",
    key: str = "Path",
    cwd: Path | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"toolCall": {"name": tool, "args": {key: path}}}
    if cwd is not None:
        payload["cwd"] = str(cwd)
    return payload


def _cmd_payload(command: str, *, key: str = "CommandLine") -> dict[str, Any]:
    return {"toolCall": {"name": "run_command", "args": {key: command}}}


@pytest.mark.parametrize("tool", ["read_file", "view_file"])
@pytest.mark.parametrize(
    "path",
    [
        ".env",
        ".env.local",
        "config/.dev-credentials",
        "config/.storage/core.config_entries",
        "config/.storage",
        "sub/../.env",
        "config/sub/../.storage/core.config_entries",
    ],
)
def test_denies_forbidden_reads(tool: str, path: str) -> None:
    guard = _load_guard()
    result = guard.evaluate(_read_payload(path, tool=tool, cwd=_ROOT))
    assert result["decision"] == "deny"
    assert result.get("reason")


@pytest.mark.parametrize("tool", ["read_file", "view_file"])
def test_denies_symlink_to_env(tmp_path: Path, tool: str) -> None:
    guard = _load_guard()
    env_file = tmp_path / ".env"
    env_file.write_text("SECRET=1\n", encoding="utf-8")
    link = tmp_path / "innocent.txt"
    link.symlink_to(env_file)

    result = guard.evaluate(_read_payload(str(link), tool=tool, cwd=tmp_path))
    assert result["decision"] == "deny"


def test_denies_symlink_to_config_storage(tmp_path: Path) -> None:
    guard = _load_guard()
    storage_dir = tmp_path / "config" / ".storage"
    storage_dir.mkdir(parents=True)
    target = storage_dir / "core.config_entries"
    target.write_text("{}\n", encoding="utf-8")
    link = tmp_path / "entries.json"
    link.symlink_to(target)

    result = guard.evaluate(_read_payload(str(link), cwd=tmp_path))
    assert result["decision"] == "deny"


@pytest.mark.parametrize(
    "path",
    [
        ".env.example",
        ".captures/x.flows",
        "captures/x.flows",
        "local/note.txt",
        "decompiled/Foo.java",
        "config/configuration.yaml",
        "config/home-assistant.log",
        "README.md",
    ],
)
def test_allows_permitted_reads(path: str) -> None:
    guard = _load_guard()
    result = guard.evaluate(_read_payload(path, cwd=_ROOT))
    assert result == {"decision": "allow"}


@pytest.mark.parametrize(
    "command",
    [
        "git commit --no-verify -m x",
        "git commit -nm x",
        "git push --no-verify",
        "SKIP=gitleaks git commit -m x",
        "git -c core.hooksPath=/dev/null commit -m x",
        "echo ok && SKIP=a git commit -m x",
    ],
)
def test_denies_hook_bypass_commands(command: str) -> None:
    guard = _load_guard()
    result = guard.evaluate(_cmd_payload(command))
    assert result["decision"] == "deny"
    assert result.get("reason")


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m x",
        "git push origin feat",
        "git push origin main",
        "uv run pytest",
    ],
)
def test_allows_normal_commands(command: str) -> None:
    guard = _load_guard()
    result = guard.evaluate(_cmd_payload(command))
    assert result == {"decision": "allow"}


def test_cli_reads_stdin_and_outputs_decision() -> None:
    assert _GUARD_PATH.is_file(), f"Missing guard hook at {_GUARD_PATH}"
    payload = json.dumps(_read_payload(".env", cwd=_ROOT))
    proc = subprocess.run(  # noqa: S603 -- fixed argv invoking repo guard script
        [sys.executable, str(_GUARD_PATH)],
        input=payload,
        text=True,
        capture_output=True,
        check=True,
    )
    output = json.loads(proc.stdout)
    assert output["decision"] == "deny"


def test_hooks_json_invokes_guard() -> None:
    assert _HOOKS_JSON_PATH.is_file(), f"Missing hooks config at {_HOOKS_JSON_PATH}"
    data = json.loads(_HOOKS_JSON_PATH.read_text(encoding="utf-8"))
    pre_tool_use = data["repo-guards"]["PreToolUse"]
    assert isinstance(pre_tool_use, list)
    assert any(
        entry.get("matcher") == "run_command|read_file|view_file"
        and any(
            hook.get("command") == "python3 ./hooks/guard.py" for hook in entry.get("hooks", [])
        )
        for entry in pre_tool_use
    )
