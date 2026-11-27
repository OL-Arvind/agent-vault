import json
from pathlib import Path
from agent_vault.extractors.base import redact_secrets
from agent_vault.extractors.antigravity import AntigravityExtractor
from agent_vault.extractors.claude_code import ClaudeCodeExtractor
from agent_vault.db import sync_vault_to_db, search_vault_fts, find_file_context_fts

def test_secret_redaction_patterns():
    # OpenAI
    assert redact_secrets("sk-proj-1234567890abcdef1234567890") == "[REDACTED_API_KEY]"
    # Google AI
    assert redact_secrets("AIzaSyAbcd1234Efgh5678Ijkl9012Mnop3456Qr") == "[REDACTED_GOOGLE_KEY]"
    # GitHub Token
    assert redact_secrets("ghp_1234567890abcdefghijklmnopqrstuvwx") == "[REDACTED_GITHUB_TOKEN]"
    # AWS Key
    assert redact_secrets("AKIAIOSFODNN7EXAMPLE") == "[REDACTED_AWS_KEY]"
    # Bearer
    assert "[REDACTED_BEARER_TOKEN]" in redact_secrets("Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.abcdef1234567890")
    # Private Key
    priv_key = "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA0...\n-----END RSA PRIVATE KEY-----"
    assert redact_secrets(priv_key) == "[REDACTED_PRIVATE_KEY]"

def test_antigravity_extractor_parsing(tmp_path: Path):
    session_dir = tmp_path / "conv_session_1"
    logs_dir = session_dir / ".system_generated" / "logs"
    logs_dir.mkdir(parents=True)

    transcript = logs_dir / "transcript.jsonl"
    lines = [
        json.dumps({
            "type": "USER_INPUT",
            "created_at": "2026-11-20T10:00:00Z",
            "content": "<USER_REQUEST>Fix Docker port binding with API_KEY=\"sk-proj-secretkey1234567890abcdef\"</USER_REQUEST>"
        }),
        json.dumps({
            "type": "PLANNER_RESPONSE",
            "content": "Configured port binding in docker-compose.yml",
            "tool_calls": [
                {
                    "name": "edit_file",
                    "args": {"Path": "src/docker-compose.yml"}
                },
                {
                    "name": "run_command",
                    "args": {"CommandLine": "git commit -m \"fix(docker): expose port 8080\""}
                }
            ]
        })
    ]
    transcript.write_text("\n".join(lines), encoding="utf-8")

    extractor = AntigravityExtractor()
    parsed = extractor.parse_session(session_dir)

    assert parsed is not None
    assert "Fix Docker port binding" in parsed["title"]
    # Secret must be masked
    assert "sk-proj-secretkey" not in parsed["turns"][0]["prompt"]
    assert "[REDACTED_SECRET]" in parsed["turns"][0]["prompt"]
    assert "src/docker-compose.yml" in parsed["all_files"]
    assert any("git commit" in c for c in parsed["all_commands"])

    # Render card
    card_md = extractor.render_markdown("session_1", "desktop", parsed)
    assert "# Fix Docker port binding" in card_md
    assert "src/docker-compose.yml" in card_md
    assert "[REDACTED_SECRET]" in card_md

def test_claude_code_extractor_parsing(tmp_path: Path):
    session_file = tmp_path / "claude_session_1.jsonl"
    lines = [
        json.dumps({
            "type": "user",
            "timestamp": "2026-11-21T12:00:00Z",
            "message": {
                "role": "user",
                "content": [{"type": "text", "text": "Build a responsive navbar using Tailwind and export diagram to public/brand/navbar.svg"}]
            }
        }),
        json.dumps({
            "type": "assistant",
            "timestamp": "2026-11-21T12:01:00Z",
            "message": {
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "I have created the Navbar component in src/Navbar.tsx."},
                    {
                        "type": "tool_use",
                        "name": "FileEdit",
                        "input": {"file_path": "src/Navbar.tsx"}
                    },
                    {
                        "type": "tool_use",
                        "name": "Bash",
                        "input": {"command": "git commit -m \"feat: add responsive navbar\""}
                    },
                    {
                        "type": "tool_use",
                        "name": "FileEdit",
                        "input": {"file_path": "public/brand/navbar.svg"}
                    }
                ]
            }
        })
    ]
    session_file.write_text("\n".join(lines), encoding="utf-8")

    extractor = ClaudeCodeExtractor()
    parsed = extractor.parse_session(session_file)

    assert parsed is not None
    assert "Build a responsive navbar" in parsed["title"]
    assert "src/Navbar.tsx" in parsed["all_files"]
    assert "public/brand/navbar.svg" in parsed["all_artifacts"]
    assert any("feat: add responsive navbar" in c for c in parsed["all_commands"])

    card_md = extractor.render_markdown("claude_session_1", "claude-code", parsed)
    assert "# Build a responsive navbar" in card_md
    assert "public/brand/navbar.svg" in card_md
    assert "`[media]`" in card_md

def test_sqlite_fts5_indexing_and_search(tmp_path: Path):
    # Create two dev cards
    doc1 = tmp_path / "conv_card1.md"
    doc1.write_text(
        "# Fast Docker Deployment\n\n**Date:** 2026-11-20\n\n"
        "### Key Files & Modules Referenced\n- `deploy/Dockerfile`\n\n"
        "### Generated Media & Artifacts\n- `[media]` `assets/arch.png`\n\n"
        "### Key Commands Executed\n- `git commit -m \"deploy: fast docker\"`\n\n"
        "---\n## Turn 1\n### User Request\nDeploy using Docker container.\n### Solution & Analysis\nDeployed successfully.\n",
        encoding="utf-8"
    )

    doc2 = tmp_path / "conv_card2.md"
    doc2.write_text(
        "# SQLite Migration Guide\n\n**Date:** 2026-11-21\n\n"
        "### Key Files & Modules Referenced\n- `db/schema.sql`\n\n"
        "### Key Commands Executed\n- `git commit -m \"db: add fts5 index\"`\n\n"
        "---\n## Turn 1\n### User Request\nAdd SQLite migration script.\n### Solution & Analysis\nCreated schema migration.\n",
        encoding="utf-8"
    )

    synced = sync_vault_to_db(tmp_path)
    assert synced == 2

    # Query docker
    res = search_vault_fts("docker container", vault_dir=tmp_path, limit=2)
    assert len(res) == 1
    assert res[0]["conversation_id"] == "card1"
    assert "Docker" in res[0]["title"]

    # Query file context
    f_ctx = find_file_context_fts("deploy/Dockerfile", vault_dir=tmp_path, limit=2)
    assert "Fast Docker Deployment" in f_ctx
