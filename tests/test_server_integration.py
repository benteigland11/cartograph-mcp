import json
import os
import shutil
import site
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from cartograph_mcp.server import handle_call_tool


def _ensure_cartograph_available() -> None:
    try:
        subprocess.run(
            ["cartograph", "--help"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        pytest.skip(f"cartograph CLI unavailable for integration tests: {exc}")


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    _ensure_cartograph_available()

    home_dir = tmp_path / "home"
    config_dir = tmp_path / "xdg-config"
    data_dir = tmp_path / "xdg-data"
    cache_dir = tmp_path / "xdg-cache"
    library_dir = tmp_path / "widget-library"
    project_dir = tmp_path / "project"

    for path in [home_dir, config_dir, data_dir, cache_dir, library_dir, project_dir]:
        path.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("HOME", str(home_dir))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_dir))
    monkeypatch.setenv("XDG_DATA_HOME", str(data_dir))
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache_dir))
    monkeypatch.setenv("WIDGET_LIBRARY_PATH", str(library_dir))
    monkeypatch.setenv("CARTOGRAPH_TRAILS", str(tmp_path / "trails"))
    monkeypatch.setenv("PYTHONUSERBASE", site.getuserbase())
    monkeypatch.chdir(project_dir)

    return {
        "home_dir": home_dir,
        "config_dir": config_dir,
        "data_dir": data_dir,
        "cache_dir": cache_dir,
        "library_dir": library_dir,
        "project_dir": project_dir,
    }


async def _call_and_parse(tool_name: str, arguments: dict):
    result = await handle_call_tool(tool_name, arguments)
    assert isinstance(result, dict)
    return result


def _find_created_widget_dir(project_dir: Path) -> Path:
    cg_dir = project_dir / "cg"
    matches = list(cg_dir.iterdir())
    assert len(matches) == 1
    return matches[0]


def _make_scaffold_valid(widget_dir: Path) -> None:
    widget_json_path = widget_dir / "widget.json"
    widget_data = json.loads(widget_json_path.read_text())
    widget_data["meta"]["tags"] = ["mcp", "smoke", "backend"]
    widget_data["description"] = "Integration smoke-test widget for the Cartograph MCP server."
    widget_json_path.write_text(json.dumps(widget_data, indent=2))

    example_path = widget_dir / "examples" / "example_usage.py"
    if example_path.exists():
        example_path.write_text(
            'import sys, os\n'
            "sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))\n"
            "from src.mcp_smoke import mcp_smoke\n\n"
            'result = mcp_smoke("hello")\n'
            'print(f"Result: {result}")\n'
        )

    test_path = widget_dir / "tests" / "test_mcp_smoke.py"
    if test_path.exists():
        test_path.write_text(
            "import sys, os\n"
            "sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))\n"
            "from src.mcp_smoke import mcp_smoke\n\n"
            "def test_mcp_smoke():\n"
            '    assert mcp_smoke("hello") == "hello"\n'
        )


@pytest.mark.asyncio
async def test_end_to_end_daily_workflow(isolated_env):
    project_dir = isolated_env["project_dir"]

    create_data = await _call_and_parse(
        "cg_create",
        {
            "name": "mcp-smoke",
            "domain": "backend",
            "language": "python",
            "display_name": "MCP Smoke",
        },
    )
    assert create_data["status"] == "success"

    created_widget_dir = _find_created_widget_dir(project_dir)
    _make_scaffold_valid(created_widget_dir)

    validate_data = await _call_and_parse(
        "cg_validate",
        {"path": str(created_widget_dir)},
    )
    assert validate_data["status"] == "success"

    checkin_data = await _call_and_parse(
        "cg_checkin",
        {"path": str(created_widget_dir), "reason": "initial mcp integration smoke"},
    )
    assert checkin_data["status"] == "success"

    search_data = await _call_and_parse(
        "cg_registry",
        {"action": "search", "query": "mcp-smoke"},
    )
    # Search payload separates local and registry pools (each: count + widgets)
    assert "local" in search_data and "registry" in search_data
    assert any(widget["id"] == "backend-mcp-smoke-python"
               for widget in search_data["local"]["widgets"])

    inspect_data = await _call_and_parse(
        "cg_registry",
        {"action": "inspect", "widget_id": "backend-mcp-smoke-python"},
    )
    assert inspect_data["id"] == "backend-mcp-smoke-python"

    shutil.rmtree(created_widget_dir)

    status_before_install = await _call_and_parse("cg_status", {})
    assert "widgets" in status_before_install
    assert status_before_install["widgets"] == []

    install_data = await _call_and_parse(
        "cg_registry",
        {"action": "install", "widget_id": "backend-mcp-smoke-python"},
    )
    assert install_data["status"] == "success"

    installed_widget_dir = project_dir / "cg" / "backend_mcp_smoke_python"
    assert installed_widget_dir.is_dir()

    widget_status_data = await _call_and_parse(
        "cg_status",
        {"widget_dir": str(installed_widget_dir)},
    )
    assert widget_status_data["widget_id"] == "backend-mcp-smoke-python"

    upgrade_data = await _call_and_parse(
        "cg_installed",
        {"action": "upgrade", "widget_dir": str(installed_widget_dir)},
    )
    assert upgrade_data["status"] == "success"

    uninstall_data = await _call_and_parse(
        "cg_installed",
        {"action": "uninstall", "widget_dir": str(installed_widget_dir)},
    )
    assert uninstall_data["status"] == "success"
    assert not installed_widget_dir.exists()


@pytest.mark.asyncio
async def test_cartograph_config_round_trip(isolated_env):
    read_default = await _call_and_parse("cg_config", {"key": "auto-publish"})
    assert read_default["status"] == "success"
    assert read_default["key"] == "auto-publish"

    write_value = await _call_and_parse(
        "cg_config",
        {"key": "auto-publish", "value": "False"},
    )
    assert write_value["status"] == "success"

    read_updated = await _call_and_parse("cg_config", {"key": "auto-publish"})
    assert read_updated["status"] == "success"
    assert read_updated["value"] is False


def _seed_library_widget(library_dir: Path, widget_id: str = "backend-trail-smoke-python") -> None:
    widget_dir = library_dir / widget_id
    src_dir = widget_dir / "src"
    tests_dir = widget_dir / "tests"
    examples_dir = widget_dir / "examples"
    for directory in (src_dir, tests_dir, examples_dir):
        directory.mkdir(parents=True, exist_ok=True)
    manifest = {
        "meta": {
            "id": widget_id,
            "name": "Trail Smoke",
            "version": "1.0.0",
            "domain": "backend",
            "tags": ["trail", "smoke", "backend"],
        },
        "description": "Offline smoke-test widget for cg_trail integration tests.",
        "tech_stack": {"language": "python", "dependencies": []},
    }
    (widget_dir / "widget.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (src_dir / "__init__.py").write_text("", encoding="utf-8")
    (src_dir / "trail_smoke.py").write_text("def run(x):\n    return x\n", encoding="utf-8")
    (tests_dir / "test_trail_smoke.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    (examples_dir / "example_usage.py").write_text("print('ok')\n", encoding="utf-8")
    stamp_code = (
        "import os, sys\n"
        "sys.path = [p for p in sys.path if not os.path.isfile(os.path.join(p, 'cg', '__init__.py'))]\n"
        "from cartograph.languages import get_engine\n"
        "from cartograph.validation_stamp import write_stamp\n"
        "write_stamp(sys.argv[1], 'python', get_engine('python'))\n"
    )
    subprocess.run([sys.executable, "-P", "-c", stamp_code, str(widget_dir)], check=True)


@pytest.mark.asyncio
async def test_cg_trail_end_to_end_lifecycle(isolated_env):
    project_dir = isolated_env["project_dir"]
    library_dir = isolated_env["library_dir"]

    # Seed two widgets directly in the isolated library and install them offline.
    widget_id = "backend-trail-smoke-python"
    extra_widget_id = "backend-trail-extra-python"
    _seed_library_widget(library_dir, widget_id)
    _seed_library_widget(library_dir, extra_widget_id)
    for wid in (widget_id, extra_widget_id):
        install_initial = await _call_and_parse(
            "cg_registry",
            {"action": "install", "widget_id": wid},
        )
        assert install_initial["status"] == "success"
    installed_widget_dir = project_dir / "cg" / "backend_trail_smoke_python"
    assert installed_widget_dir.is_dir()

    # Initial status: no active or paused trails.
    initial_status = await _call_and_parse("cg_trail", {"action": "status"})
    assert initial_status["status"] == "success"
    assert initial_status["active"] is None
    assert initial_status["paused"] == []

    # Begin a new trail.
    begin_data = await _call_and_parse(
        "cg_trail",
        {"action": "begin", "intent": "add smoke test backend helper"},
    )
    assert begin_data["status"] == "success"
    trail_id = begin_data["trail"]["id"]
    assert trail_id

    # Starting a second trail while one is active must error and name active_trail_id.
    conflict_data = await _call_and_parse(
        "cg_trail",
        {"action": "begin", "intent": "conflicting intent"},
    )
    assert "error" in conflict_data
    assert conflict_data.get("active_trail_id") == trail_id

    # Link the installed widget with a note.
    link_data = await _call_and_parse(
        "cg_trail",
        {"action": "link", "widget_id": widget_id, "note": "core smoke helper"},
    )
    assert link_data["status"] == "success"
    assert link_data["widget"]["widget_id"] == widget_id

    # Pause and verify status.
    pause_data = await _call_and_parse("cg_trail", {"action": "end", "pause": True})
    assert pause_data["status"] == "success"
    assert pause_data["action"] == "paused"

    paused_status = await _call_and_parse("cg_trail", {"action": "status"})
    assert paused_status["active"] is None
    assert any(p["id"] == trail_id for p in paused_status["paused"])

    # Resume paused trail and commit it.
    resume_data = await _call_and_parse("cg_trail", {"action": "open", "trail_id": trail_id})
    assert resume_data["status"] == "success"
    assert resume_data["resumed"] is True

    commit_data = await _call_and_parse(
        "cg_trail",
        {"action": "end", "summary": "Committed smoke trail"},
    )
    assert commit_data["status"] == "success"
    assert commit_data["action"] == "committed"

    # Search finds the committed trail.
    search_data = await _call_and_parse(
        "cg_trail",
        {"action": "search", "query": "smoke test backend", "limit": 5},
    )
    assert search_data["status"] == "success"
    assert any(t["id"] == trail_id for t in search_data["trails"])

    # Re-open and commit with zero edits -> emits warnings.
    reopen_data = await _call_and_parse("cg_trail", {"action": "open", "trail_id": trail_id})
    assert reopen_data["status"] == "success"
    noop_end = await _call_and_parse("cg_trail", {"action": "end"})
    assert noop_end["status"] == "success"
    assert noop_end.get("warnings")

    # Open, unlink original widget, link second widget, and fork into a new trail.
    await _call_and_parse("cg_trail", {"action": "open", "trail_id": trail_id})
    unlink_data = await _call_and_parse("cg_trail", {"action": "unlink", "widget_id": widget_id})
    assert unlink_data["status"] == "success"
    link_extra = await _call_and_parse(
        "cg_trail",
        {"action": "link", "widget_id": extra_widget_id, "note": "replacement helper"},
    )
    assert link_extra["status"] == "success"
    fork_data = await _call_and_parse(
        "cg_trail",
        {"action": "end", "fork": "forked smoke trail", "summary": "Forked"},
    )
    assert fork_data["status"] == "success"
    assert fork_data["action"] == "forked"
    assert fork_data["forked_from"] == trail_id
    forked_id = fork_data["trail"]["id"]

    # Remove installed widget and reinstall via trail install.
    shutil.rmtree(installed_widget_dir)
    install_data = await _call_and_parse("cg_trail", {"action": "install", "trail_id": trail_id})
    assert install_data["status"] == "success"
    assert any(item["widget_id"] == widget_id for item in install_data["installed"])
    assert installed_widget_dir.is_dir()

    # Remove installed widget again and reinstall via trail open with install=True.
    shutil.rmtree(installed_widget_dir)
    open_install_data = await _call_and_parse(
        "cg_trail",
        {"action": "open", "trail_id": trail_id, "install": True},
    )
    assert open_install_data["status"] == "success"
    assert any(
        item["widget_id"] == widget_id
        for item in open_install_data["install_results"]["installed"]
    )
    assert installed_widget_dir.is_dir()
    await _call_and_parse("cg_trail", {"action": "end", "abandon": True})

    # Begin and abandon a walk.
    await _call_and_parse("cg_trail", {"action": "begin", "intent": "throwaway walk", "from_id": trail_id})
    abandon_data = await _call_and_parse("cg_trail", {"action": "end", "abandon": True})
    assert abandon_data["status"] == "success"
    assert abandon_data["action"] == "abandoned"

    # Erase one trail, then erase all remaining.
    erase_one = await _call_and_parse("cg_trail", {"action": "erase", "trail_id": forked_id})
    assert erase_one["status"] == "success"
    assert erase_one["removed"] == 1

    erase_all = await _call_and_parse("cg_trail", {"action": "erase", "all": True})
    assert erase_all["status"] == "success"
    assert erase_all["kept"] == 0
