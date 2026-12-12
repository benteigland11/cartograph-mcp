import json
import os
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from mcp import types

from cartograph_mcp.server import bridge, handle_call_tool, handle_list_tools


async def _assert_command(tool_name, arguments, expected_cmd):
    with patch.object(bridge, "_run_json_cli", return_value={"status": "success"}) as mock_run:
        await handle_call_tool(tool_name, arguments)
    assert mock_run.call_args.args[0] == expected_cmd


@pytest.mark.asyncio
async def test_list_tools():
    result = await handle_list_tools()
    assert isinstance(result, types.ListToolsResult)
    assert result.next_cursor is None
    assert len(result.tools) == 12
    assert [t.name for t in result.tools] == [
        "cg_dept",
        "cg_registry",
        "cg_installed",
        "cg_status",
        "cg_create",
        "cg_validate",
        "cg_checkin",
        "cg_blueprint",
        "cg_trail",
        "cg_config",
        "cg_rules",
        "cg_help",
    ]


@pytest.mark.asyncio
async def test_registered_list_tools_handler_returns_mcp_result_envelope():
    handler_entry = bridge.server.get_request_handler("tools/list")
    assert handler_entry is not None

    result = await handler_entry.handler(None, None)

    assert isinstance(result, types.ListToolsResult)
    assert [tool.name for tool in result.tools] == [
        "cg_dept",
        "cg_registry",
        "cg_installed",
        "cg_status",
        "cg_create",
        "cg_validate",
        "cg_checkin",
        "cg_blueprint",
        "cg_trail",
        "cg_config",
        "cg_rules",
        "cg_help",
    ]


def test_server_instructions_explain_cli_fallback():
    assert bridge.server.instructions
    assert "cartograph --help" in bridge.server.instructions
    assert "not the full Cartograph CLI" in bridge.server.instructions


@pytest.mark.asyncio
async def test_registry_schema_excludes_search_action():
    result = await handle_list_tools()
    reg_tool = next(t for t in result.tools if t.name == "cg_registry")
    assert reg_tool.input_schema["properties"]["action"]["enum"] == [
        "inspect",
        "install",
        "rate",
    ]
    assert "query" not in reg_tool.input_schema["properties"]


@pytest.mark.asyncio
async def test_registry_inspect_supports_all_versions_flag():
    await _assert_command(
        "cg_registry",
        {"action": "inspect", "widget_id": "backend-retry-python", "all_versions": True},
        [
        "cartograph",
        "inspect",
        "backend-retry-python",
        "--all-versions",
        ],
    )


@pytest.mark.asyncio
async def test_checkin_widget_accepts_widget_dir_alias():
    await _assert_command(
        "cg_checkin",
        {"widget_dir": "cg/backend_retry_python", "reason": "tighten docs"},
        [
        "cartograph",
        "checkin",
        "cg/backend_retry_python",
        "--reason",
        "tighten docs",
        ],
    )


@pytest.mark.asyncio
async def test_installed_widget_rejects_missing_widget_dir():
    result = await handle_call_tool("cg_installed", {"action": "upgrade"})
    assert result["status"] == "error"
    assert "widget_dir" in result["message"]


@pytest.mark.asyncio
async def test_registry_widget_rate_builds_expected_command():
    await _assert_command(
        "cg_registry",
        {"action": "rate", "widget_ref": "@owner/backend-retry-python", "score": 4.5, "comment": "Solid"},
        [
        "cartograph",
        "rate",
        "@owner/backend-retry-python",
        "4.5",
        "--comment",
        "Solid",
        ],
    )


@pytest.mark.asyncio
async def test_cartograph_config_reads_current_value():
    await _assert_command("cg_config", {"key": "auto-publish"}, ["cartograph", "config", "--json", "auto-publish"])


@pytest.mark.asyncio
async def test_cartograph_config_updates_value():
    await _assert_command(
        "cg_config",
        {"key": "visibility", "value": "private"},
        ["cartograph", "config", "--json", "visibility", "private"],
    )


@pytest.mark.asyncio
async def test_registered_mcp_handler_uses_custom_dispatcher():
    handler_entry = bridge.server.get_request_handler("tools/call")
    assert handler_entry is not None
    params = types.CallToolRequestParams(
        name="cg_config",
        arguments={"key": "auto-publish"},
    )

    with patch.object(bridge, "_run_json_cli", return_value={"status": "success", "key": "auto-publish"}) as mock_run:
        result = await handler_entry.handler(None, params)

    assert mock_run.call_args.args[0] == ["cartograph", "config", "--json", "auto-publish"]
    assert result.structured_content == {"status": "success", "key": "auto-publish"}
    assert json.loads(result.content[0].text) == {"status": "success", "key": "auto-publish"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool_name", "arguments", "expected_cmd"),
    [
        (
            "cg_dept",
            {"action": "link", "target": "/tmp/proj"},
            ["cartograph", "link", "--target", "/tmp/proj"],
        ),
        (
            "cg_dept",
            {"action": "list"},
            ["cartograph", "dept", "list"],
        ),
        (
            "cg_dept",
            {"action": "fork", "name": "music", "target": "/tmp/proj", "force": True},
            ["cartograph", "dept", "fork", "music", "--target", "/tmp/proj", "--force"],
        ),
        (
            "cg_dept",
            {"action": "diff", "path": "departments/music", "name": "music"},
            ["cartograph", "dept", "diff", "departments/music", "--name", "music"],
        ),
        (
            "cg_dept",
            {"action": "checkin", "path": "departments/music", "reason": "tuneup", "skip_doctor": True},
            ["cartograph", "dept", "checkin", "departments/music", "--reason", "tuneup", "--skip-doctor"],
        ),
        (
            "cg_registry",
            {"action": "install", "widget_ids": ["w1", "w2"], "target": "/tmp/proj"},
            ["cartograph", "install", "w1", "w2", "--target", "/tmp/proj"],
        ),
        (
            "cg_registry",
            {
                "action": "inspect",
                "widget_id": "backend-retry-python",
                "source": True,
                "reviews": True,
                "version": "1.2.3",
            },
            ["cartograph", "inspect", "backend-retry-python", "--source", "--reviews", "--version", "1.2.3"],
        ),
        (
            "cg_registry",
            {"action": "install", "widget_id": "backend-retry-python", "target": "/tmp/demo", "version": "2.0.0"},
            ["cartograph", "install", "backend-retry-python", "--target", "/tmp/demo", "--version", "2.0.0"],
        ),
        (
            "cg_installed",
            {"action": "upgrade", "widget_dir": "cg/backend_retry_python"},
            ["cartograph", "upgrade", "cg/backend_retry_python"],
        ),
        (
            "cg_installed",
            {"action": "upgrade", "widget_dir": "cg/backend_retry_python", "version": "3.1.0"},
            ["cartograph", "upgrade", "cg/backend_retry_python", "--version", "3.1.0"],
        ),
        (
            "cg_installed",
            {"action": "uninstall", "widget_dir": "cg/backend_retry_python"},
            ["cartograph", "uninstall", "cg/backend_retry_python"],
        ),
        (
            "cg_status",
            {},
            ["cartograph", "status"],
        ),
        (
            "cg_status",
            {"widget_dir": "cg/backend_retry_python", "page": 2, "size": 50, "all": True},
            ["cartograph", "status", "cg/backend_retry_python", "--page", "2", "--size", "50", "--all"],
        ),
        (
            "cg_create",
            {"name": "retry-backoff", "domain": "backend", "language": "python"},
            ["cartograph", "create", "retry-backoff", "--language", "python", "--domain", "backend"],
        ),
        (
            "cg_create",
            {"name": "my-bp", "is_blueprint": True, "target": "/tmp/bp"},
            ["cartograph", "blueprint", "create", "my-bp", "--target", "/tmp/bp"],
        ),
        (
            "cg_create",
            {
                "name": "retry-backoff",
                "domain": "backend",
                "language": "python",
                "display_name": "Retry With Backoff",
                "target": "/tmp/project",
            },
            [
                "cartograph",
                "create",
                "retry-backoff",
                "--language",
                "python",
                "--domain",
                "backend",
                "--name",
                "Retry With Backoff",
                "--target",
                "/tmp/project",
            ],
        ),
        (
            "cg_validate",
            {},
            ["cartograph", "validate"],
        ),
        (
            "cg_validate",
            {"path": "cg/backend-retry-python", "lib": True},
            ["cartograph", "validate", "cg/backend-retry-python", "--lib"],
        ),
        (
            "cg_checkin",
            {"path": "cg/backend_retry_python", "reason": "improve retries"},
            ["cartograph", "checkin", "cg/backend_retry_python", "--reason", "improve retries"],
        ),
        (
            "cg_checkin",
            {
                "path": "cg/backend_retry_python",
                "reason": "improve retries",
                "bump": "major",
                "publish": True,
                "override_warnings": True,
                "override_reason": "known warning",
            },
            [
                "cartograph",
                "checkin",
                "cg/backend_retry_python",
                "--reason",
                "improve retries",
                "--bump",
                "major",
                "--publish",
                "--override-warnings",
                "--override-reason",
                "known warning",
            ],
        ),
        (
            "cg_blueprint",
            {"action": "add-dep", "widget_id": "backend-retry-python", "blueprint_path": "cg/my-bp", "no_validate": True},
            ["cartograph", "blueprint", "add-dep", "backend-retry-python", "--path", "cg/my-bp", "--no-validate"],
        ),
        (
            "cg_config",
            {},
            ["cartograph", "config", "--json"],
        ),
        (
            "cg_rules",
            {"action": "list"},
            ["cartograph", "rules", "--json"],
        ),
        (
            "cg_trail",
            {"action": "search", "query": "oauth login"},
            ["cartograph", "trail", "search", "oauth login"],
        ),
        (
            "cg_trail",
            {"action": "search", "query": "oauth login", "limit": 5},
            ["cartograph", "trail", "search", "oauth login", "--limit", "5"],
        ),
        (
            "cg_trail",
            {"action": "begin", "intent": "add jwt auth"},
            ["cartograph", "trail", "begin", "add jwt auth"],
        ),
        (
            "cg_trail",
            {"action": "begin", "intent": "add jwt auth", "from_id": "auth-flow-a1b2"},
            ["cartograph", "trail", "begin", "add jwt auth", "--from", "auth-flow-a1b2"],
        ),
        (
            "cg_trail",
            {"action": "open", "trail_id": "auth-flow-a1b2"},
            ["cartograph", "trail", "open", "auth-flow-a1b2"],
        ),
        (
            "cg_trail",
            {"action": "open", "trail_id": "auth-flow-a1b2", "install": True},
            ["cartograph", "trail", "open", "auth-flow-a1b2", "--install"],
        ),
        (
            "cg_trail",
            {"action": "install"},
            ["cartograph", "trail", "install"],
        ),
        (
            "cg_trail",
            {"action": "install", "trail_id": "auth-flow-a1b2"},
            ["cartograph", "trail", "install", "auth-flow-a1b2"],
        ),
        (
            "cg_trail",
            {"action": "link", "widget_id": "backend-retry-python"},
            ["cartograph", "trail", "link", "backend-retry-python"],
        ),
        (
            "cg_trail",
            {"action": "link", "widget_id": "backend-retry-python", "note": "handles 429 retries"},
            ["cartograph", "trail", "link", "backend-retry-python", "--note", "handles 429 retries"],
        ),
        (
            "cg_trail",
            {"action": "unlink", "widget_id": "backend-retry-python"},
            ["cartograph", "trail", "unlink", "backend-retry-python"],
        ),
        (
            "cg_trail",
            {"action": "status"},
            ["cartograph", "trail", "status"],
        ),
        (
            "cg_trail",
            {"action": "end"},
            ["cartograph", "trail", "end"],
        ),
        (
            "cg_trail",
            {"action": "end", "summary": "Completed auth setup"},
            ["cartograph", "trail", "end", "--summary", "Completed auth setup"],
        ),
        (
            "cg_trail",
            {"action": "end", "summary": "Split into SSO", "fork": "enterprise sso login"},
            ["cartograph", "trail", "end", "--summary", "Split into SSO", "--fork", "enterprise sso login"],
        ),
        (
            "cg_trail",
            {"action": "end", "pause": True},
            ["cartograph", "trail", "end", "--pause"],
        ),
        (
            "cg_trail",
            {"action": "end", "abandon": True},
            ["cartograph", "trail", "end", "--abandon"],
        ),
        (
            "cg_trail",
            {"action": "erase", "trail_id": "auth-flow-a1b2"},
            ["cartograph", "trail", "erase", "auth-flow-a1b2"],
        ),
        (
            "cg_trail",
            {"action": "erase", "all": True},
            ["cartograph", "trail", "erase", "--all"],
        ),
    ],
)
async def test_command_shapes_are_fully_expected(tool_name, arguments, expected_cmd):
    await _assert_command(tool_name, arguments, expected_cmd)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool_name", "arguments", "message_fragment"),
    [
        ("cg_dept", {"action": "fork"}, "requires name"),
        ("cg_dept", {"action": "diff"}, "requires path"),
        ("cg_dept", {"action": "checkin"}, "requires path"),
        ("cg_dept", {"action": "unknown"}, "must be one of"),
        ("cg_registry", {"action": "search", "query": "retry"}, "must be one of"),
        ("cg_registry", {"action": "inspect"}, "requires widget_id"),
        ("cg_registry", {"action": "install"}, "requires widget_id"),
        ("cg_registry", {"action": "rate", "widget_ref": "@owner/widget"}, "requires score"),
        ("cg_registry", {"action": "publish"}, "must be one of"),
        ("cg_installed", {"action": "upgrade"}, "requires widget_dir"),
        ("cg_installed", {"action": "delete", "widget_dir": "cg/x"}, "must be one of"),
        ("cg_rules", {"action": "publish"}, "must be one of"),
        ("cg_rules", {"action": "init"}, "requires language"),
        ("cg_rules", {"action": "reset", "language": "python"}, "requires confirm=true"),
        ("cg_blueprint", {"action": "add-dep"}, "requires widget_id"),
        ("cg_trail", {"action": "unknown"}, "must be one of"),
        ("cg_trail", {"action": "search"}, "requires query"),
        ("cg_trail", {"action": "search", "query": "   "}, "requires query"),
        ("cg_trail", {"action": "begin"}, "requires intent"),
        ("cg_trail", {"action": "begin", "intent": ""}, "requires intent"),
        ("cg_trail", {"action": "open"}, "requires trail_id"),
        ("cg_trail", {"action": "link"}, "requires widget_id"),
        ("cg_trail", {"action": "unlink"}, "requires widget_id"),
        ("cg_trail", {"action": "end", "fork": "   "}, "non-empty intent"),
        ("cg_trail", {"action": "end", "fork": "new intent", "pause": True}, "mutually exclusive"),
        ("cg_trail", {"action": "end", "fork": "new intent", "abandon": True}, "mutually exclusive"),
        ("cg_trail", {"action": "end", "pause": True, "abandon": True}, "mutually exclusive"),
        ("cg_trail", {"action": "end", "fork": "new intent", "pause": True, "abandon": True}, "mutually exclusive"),
        ("cg_trail", {"action": "erase"}, "requires either 'trail_id' or all=true"),
        ("cg_trail", {"action": "erase", "trail_id": "auth-1", "all": True}, "cannot combine"),
    ],
)
async def test_invalid_argument_combinations_return_clear_errors(tool_name, arguments, message_fragment):
    result = await handle_call_tool(tool_name, arguments)
    assert result["status"] == "error"
    assert message_fragment in result["message"]


@pytest.mark.asyncio
async def test_cg_help_list_returns_topics_from_faq():
    result = await handle_call_tool("cg_help", {"action": "list"})
    assert result["status"] == "success"
    assert isinstance(result["topics"], list)
    assert all("topic" in t and "summary" in t for t in result["topics"])
    assert any(t["topic"] == "local_out_of_sync_with_cloud" for t in result["topics"])


@pytest.mark.asyncio
async def test_cg_help_get_returns_full_entry():
    result = await handle_call_tool("cg_help", {"action": "get", "topic": "local_out_of_sync_with_cloud"})
    assert result["status"] == "success"
    assert result["topic"] == "local_out_of_sync_with_cloud"
    assert "cartograph cloud sync" in result["body"]


@pytest.mark.asyncio
async def test_cg_help_get_unknown_topic_errors():
    result = await handle_call_tool("cg_help", {"action": "get", "topic": "does-not-exist"})
    assert result["status"] == "error"
    assert "Unknown topic" in result["message"]


@pytest.mark.asyncio
async def test_cg_help_get_without_topic_errors():
    result = await handle_call_tool("cg_help", {"action": "get"})
    assert result["status"] == "error"
    assert "requires topic" in result["message"]


# ---------------------------------------------------------------------------
# Enum derivation — MCP enums must come FROM the CLI, never a manual copy
# ---------------------------------------------------------------------------

def test_enums_come_from_cli_not_fallback():
    """The hardcoded fallbacks must never silently take over when the CLI
    is installed (which it always is - it's a hard dependency)."""
    from cartograph_mcp.server import ENUM_SOURCE
    assert ENUM_SOURCE == "cli"


def test_enums_match_fresh_cli_derivation():
    """Server enums equal what the installed CLI reports right now."""
    from cartograph_mcp.server import _cli_enums, DOMAINS, LANGUAGES, CONFIG_KEYS
    fresh = _cli_enums()
    assert DOMAINS == fresh["domains"]
    assert LANGUAGES == fresh["languages"]
    assert CONFIG_KEYS == fresh["config_keys"]


@pytest.mark.asyncio
async def test_cg_trail_schema_exposes_all_nine_actions():
    result = await handle_list_tools()
    trail_tool = next(t for t in result.tools if t.name == "cg_trail")
    assert trail_tool.input_schema["required"] == ["action"]
    assert trail_tool.input_schema["properties"]["action"]["enum"] == [
        "search",
        "begin",
        "open",
        "install",
        "link",
        "unlink",
        "status",
        "end",
        "erase",
    ]


@pytest.mark.asyncio
async def test_cg_trail_propagates_cli_json_errors_and_warnings():
    handler_entry = bridge.server.get_request_handler("tools/call")
    assert handler_entry is not None

    error_payload = {
        "error": "Trail 'auth-flow-a1b2' is already active in this repo.",
        "active_trail_id": "auth-flow-a1b2",
    }
    params = types.CallToolRequestParams(
        name="cg_trail",
        arguments={"action": "begin", "intent": "another task"},
    )
    with patch("subprocess.run") as mock_sub:
        mock_sub.return_value.returncode = 1
        mock_sub.return_value.stdout = json.dumps(error_payload)
        mock_sub.return_value.stderr = ""
        res = await handler_entry.handler(None, params)

    assert res.structured_content == error_payload
    assert json.loads(res.content[0].text) == error_payload

    warning_payload = {
        "status": "success",
        "action": "committed",
        "trail": {"id": "auth-flow-a1b2", "intent": "add auth"},
        "warnings": ["No widget edits were recorded during this walk."],
    }
    end_params = types.CallToolRequestParams(
        name="cg_trail",
        arguments={"action": "end", "summary": "done"},
    )
    with patch("subprocess.run") as mock_sub:
        mock_sub.return_value.returncode = 0
        mock_sub.return_value.stdout = json.dumps(warning_payload)
        mock_sub.return_value.stderr = ""
        res = await handler_entry.handler(None, end_params)

    assert res.structured_content == warning_payload
    assert json.loads(res.content[0].text)["warnings"] == warning_payload["warnings"]

    with patch("subprocess.run") as mock_sub:
        mock_sub.return_value.returncode = 2
        mock_sub.return_value.stdout = ""
        mock_sub.return_value.stderr = "unrecognized arguments: --bad"
        err_res = await handle_call_tool("cg_trail", {"action": "status"})

    assert err_res == {"status": "error", "message": "unrecognized arguments: --bad"}


def test_server_instructions_surface_live_languages_and_domains():
    import cartograph_mcp.server as srv

    assert srv.ENUM_SOURCE == "cli"
    for lang in srv.LANGUAGES:
        assert lang in srv.SERVER_INSTRUCTIONS
    for domain in srv.DOMAINS:
        assert domain in srv.SERVER_INSTRUCTIONS
