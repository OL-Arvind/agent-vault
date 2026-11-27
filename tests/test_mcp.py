import pytest
import asyncio
import json
from pathlib import Path
from unittest.mock import patch
from agent_vault.mcp_server import create_mcp_server, READ_ONLY_TOOL_ANNOTATIONS

def test_read_only_tool_annotations_constant():
    """Ensure standard MCP security hints are defined with required boolean values."""
    assert READ_ONLY_TOOL_ANNOTATIONS["readOnlyHint"] is True
    assert READ_ONLY_TOOL_ANNOTATIONS["destructiveHint"] is False
    assert READ_ONLY_TOOL_ANNOTATIONS["idempotentHint"] is True
    assert READ_ONLY_TOOL_ANNOTATIONS["openWorldHint"] is False

def test_create_mcp_server_and_tool_annotations():
    """Verify FastMCP server initializes and exposes all declared tools with annotations."""
    server = create_mcp_server()
    assert server is not None

    async def verify_tools():
        tools = await server.list_tools()
        tool_map = {t.name: t for t in tools}

        expected_tools = [
            "search_past_solutions",
            "get_past_solution_details",
            "get_file_past_context",
            "search_past_commits",
            "search_past_artifacts",
            "vault_lookup",
            "query_knowledge_graph",
        ]

        for t_name in expected_tools:
            assert t_name in tool_map, f"Missing tool: {t_name}"
            tool = tool_map[t_name]
            assert tool.annotations is not None
            assert tool.annotations.readOnlyHint is True
            assert tool.annotations.destructiveHint is False
            assert tool.annotations.idempotentHint is True
            assert tool.annotations.openWorldHint is False

    asyncio.run(verify_tools())

def test_mcp_tool_execution(tmp_path: Path):
    """Test invoking the declared MCP tools with mock knowledge vault files."""
    doc = tmp_path / "conv_deploy99.md"
    doc_content = (
        "# Docker Production Setup\n\n"
        "- **Conversation ID:** `deploy99`\n"
        "- **Date:** 2026-10-15\n\n"
        "### Key Files & Modules Referenced\n"
        "- `src/docker-compose.yml`\n"
        "- `src/server.ts`\n\n"
        "### Generated Media & Artifacts\n"
        "- `[media]` `public/assets/brand/docker_architecture.png`\n\n"
        "### Key Commands Executed\n"
        "- `git commit -m \"fix(docker): configure production ports\"`\n\n"
        "---\n\n"
        "## Turn 1 (2026-10-15T10:00:00Z)\n"
        "### User Request\n"
        "How do I setup production Docker ports?\n\n"
        "### Solution & Analysis\n"
        "Full deployment configuration details for production."
    )
    doc.write_text(doc_content, encoding="utf-8")

    # Mock graph.json
    graph_dir = tmp_path / "graphify-out"
    graph_dir.mkdir()
    graph_json = {
        "nodes": [
            {"id": "conv_deploy99", "label": "Docker Production Setup", "file_type": "document", "community_name": "DevOps"},
            {"id": "file_docker_compose_yml", "label": "docker-compose.yml", "file_type": "code", "community_name": "DevOps"}
        ],
        "links": [
            {"source": "conv_deploy99", "target": "file_docker_compose_yml", "relation": "references"}
        ]
    }
    (graph_dir / "graph.json").write_text(json.dumps(graph_json), encoding="utf-8")

    with patch("agent_vault.mcp_server.get_default_vault_dir", return_value=tmp_path):
        server = create_mcp_server()
        assert server is not None

        # 1. Test search_past_solutions
        search_tool = server._tool_manager.get_tool("search_past_solutions")
        search_res = search_tool.fn(query="Docker", limit=5)
        assert "Docker Production Setup" in search_res
        assert "deploy99" in search_res

        # 2. Test get_past_solution_details (summary vs full vs files vs commits)
        detail_tool = server._tool_manager.get_tool("get_past_solution_details")
        sum_res = detail_tool.fn(conversation_id="deploy99", section="summary")
        assert "Docker Production Setup" in sum_res
        assert "Initial Problem / Request" in sum_res

        full_res = detail_tool.fn(conversation_id="deploy99", section="full")
        assert "Full deployment configuration details" in full_res

        files_res = detail_tool.fn(conversation_id="deploy99", section="files")
        assert "docker-compose.yml" in files_res

        commits_res = detail_tool.fn(conversation_id="deploy99", section="commits")
        assert "fix(docker): configure production ports" in commits_res

        art_res = detail_tool.fn(conversation_id="deploy99", section="artifacts")
        assert "docker_architecture.png" in art_res

        # 3. Test get_file_past_context
        file_ctx_tool = server._tool_manager.get_tool("get_file_past_context")
        f_res = file_ctx_tool.fn(file_path="src/docker-compose.yml")
        assert "Docker Production Setup" in f_res
        assert "fix(docker): configure production ports" in f_res

        f_res_none = file_ctx_tool.fn(file_path="nonexistent.txt")
        assert "No past agent sessions found" in f_res_none

        # 4. Test search_past_commits
        commit_tool = server._tool_manager.get_tool("search_past_commits")
        c_res = commit_tool.fn(query="production ports")
        assert "fix(docker): configure production ports" in c_res

        # 5. Test search_past_artifacts
        art_tool = server._tool_manager.get_tool("search_past_artifacts")
        a_res = art_tool.fn(query="architecture")
        assert "docker_architecture.png" in a_res

        # 6. Test vault_lookup
        lookup_tool = server._tool_manager.get_tool("vault_lookup")
        l_res = lookup_tool.fn(query="docker")
        assert "Docker Production Setup" in l_res
        assert "Relevant Commits" in l_res
        assert "Relevant Media & Artifacts" in l_res

        # 7. Test query_knowledge_graph
        graph_tool = server._tool_manager.get_tool("query_knowledge_graph")
        g_neighbors = graph_tool.fn(query="docker", mode="neighbors")
        assert "Docker Production Setup" in g_neighbors
        assert "docker-compose.yml" in g_neighbors

        g_stats = graph_tool.fn(query="", mode="stats")
        assert "Total Nodes" in g_stats

        g_comm = graph_tool.fn(query="DevOps", mode="communities")
        assert "DevOps" in g_comm
