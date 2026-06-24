import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from agent.config import reset_settings
from agent.mcp.adapter import MCPToolAdapter
from agent.mcp.config import (
    MCPConfigFile,
    mcp_tool_name,
    parse_mcp_tool_name,
    save_mcp_config,
)
from agent.mcp.manager import MCPToolInfo


class TestMcpConfig(unittest.TestCase):
    def setUp(self):
        reset_settings()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name)
        patcher = patch("agent.config.get_settings")
        self.mock_settings = patcher.start()
        self.addCleanup(patcher.stop)
        settings = MagicMock()
        settings.resolve_workspace.return_value = self.workspace
        self.mock_settings.return_value = settings

    def test_tool_name_roundtrip(self):
        name = mcp_tool_name("filesystem", "read_file")
        self.assertEqual(name, "mcp_filesystem__read_file")
        parsed = parse_mcp_tool_name(name)
        self.assertEqual(parsed, ("filesystem", "read_file"))

    def test_save_and_load_config(self):
        data = {
            "servers": {
                "demo": {
                    "enabled": False,
                    "transport": "stdio",
                    "command": "echo",
                    "args": ["hi"],
                }
            }
        }
        save_mcp_config(data)
        path = self.workspace / ".agent" / "mcp.json"
        self.assertTrue(path.is_file())
        loaded = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn("demo", loaded["servers"])

    def test_streamable_http_transport(self):
        cfg = MCPConfigFile.model_validate(
            {
                "servers": {
                    "remote": {
                        "enabled": True,
                        "transport": "streamable_http",
                        "url": "http://localhost:8080/mcp",
                    }
                }
            }
        )
        servers = cfg.parsed_servers()
        self.assertEqual(servers["remote"].transport, "streamable_http")


class TestMcpAdapter(unittest.TestCase):
    def test_adapter_calls_manager(self):
        info = MCPToolInfo(
            server_id="demo",
            name="ping",
            description="Ping tool",
            input_schema={"type": "object", "properties": {}},
            agent_name="mcp_demo__ping",
        )
        adapter = MCPToolAdapter(info)
        with patch("agent.mcp.adapter.get_mcp_manager") as mock_mgr:
            mock_mgr.return_value.call_tool.return_value = "pong"
            result = adapter.run()
            self.assertTrue(result.success)
            self.assertEqual(result.output, "pong")
            mock_mgr.return_value.call_tool.assert_called_once_with("demo", "ping", {})


class TestMcpApproval(unittest.TestCase):
    def test_mcp_tool_requires_approval(self):
        from agent.approval import requires_approval

        self.assertTrue(
            requires_approval("mcp_demo__ping", require_approval=True)
        )

    def test_mcp_server_override(self):
        from agent.approval import requires_approval

        with patch("agent.mcp.config.load_mcp_config") as mock_cfg:
            server = MagicMock()
            server.require_approval = False
            mock_cfg.return_value.parsed_servers.return_value = {"demo": server}
            self.assertFalse(
                requires_approval("mcp_demo__ping", require_approval=True)
            )


if __name__ == "__main__":
    unittest.main()
