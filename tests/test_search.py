from pathlib import Path
from agent_vault.mcp_server import search_vault, find_artifacts, run_vault_lookup

def test_search_vault_empty(tmp_path: Path):
    results = search_vault("python", vault_dir=tmp_path)
    assert results == []

def test_search_vault_matches(tmp_path: Path):
    doc1 = tmp_path / "conv_abc123.md"
    doc1.write_text(
        "# Fix Docker Compose Network Issue\n\n**Date:** 2026-10-18\n\nSolved container port binding in Docker.\n",
        encoding="utf-8"
    )

    doc2 = tmp_path / "conv_def456.md"
    doc2.write_text(
        "# Optimize PostgreSQL Queries\n\n**Date:** 2026-10-19\n\nAdded indexes to PostgreSQL database.\n",
        encoding="utf-8"
    )

    # Search for docker
    res_docker = search_vault("docker container", vault_dir=tmp_path)
    assert len(res_docker) == 1
    assert res_docker[0]["conversation_id"] == "abc123"
    assert "Docker" in res_docker[0]["title"]
    assert res_docker[0]["date"] == "2026-10-18"

    # Search for postgres
    res_pg = search_vault("postgresql database", vault_dir=tmp_path)
    assert len(res_pg) == 1
    assert res_pg[0]["conversation_id"] == "def456"

def test_search_vault_limits_and_scoring(tmp_path: Path):
    for i in range(10):
        doc = tmp_path / f"conv_session_{i}.md"
        doc.write_text(
            f"# Test Session {i}\n\n**Date:** 2026-10-0{i}\n\nKey term repeated: {'react ' * (i + 1)}\n",
            encoding="utf-8"
        )

    res = search_vault("react", vault_dir=tmp_path, limit=3)
    assert len(res) == 3
    # Highest score should be session 9
    assert res[0]["conversation_id"] == "session_9"

def test_search_vault_recency_boost(tmp_path: Path):
    # Old session from 3 months ago with 5 occurrences
    old_doc = tmp_path / "conv_old.md"
    old_doc.write_text(
        "# Old Auth Architecture\n\n**Date:** 2026-08-01\n\nauth auth auth auth auth\n",
        encoding="utf-8"
    )

    # Fresh session from today with 2 occurrences
    from datetime import datetime, timezone
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    recent_doc = tmp_path / "conv_recent.md"
    recent_doc.write_text(
        f"# Recent Auth Fix\n\n**Date:** {today_str}\n\nauth auth\n",
        encoding="utf-8"
    )

    # With recency boost enabled, recent_doc should be boosted and outrank or compete strongly with old_doc
    res_boosted = search_vault("auth", vault_dir=tmp_path, limit=2, recency_boost=True)
    assert len(res_boosted) == 2
    assert res_boosted[0]["conversation_id"] == "recent"

    # With recency boost disabled, pure lexical count decides (old_doc with 5 hits wins)
    res_raw = search_vault("auth", vault_dir=tmp_path, limit=2, recency_boost=False)
    assert len(res_raw) == 2
    assert res_raw[0]["conversation_id"] == "old"

def test_find_artifacts_and_vault_lookup(tmp_path: Path):
    doc = tmp_path / "conv_navid.md"
    doc.write_text(
        "# Navid Agency Redesign\n\n**Date:** 2026-11-20\n\n"
        "### Key Files & Modules Referenced\n- `src/Hero.tsx`\n\n"
        "### Generated Media & Artifacts\n"
        "- `[media]` `public/assets/brand/starter-dawn-clouds.jpg`\n"
        "- `[document]` `docs/audit_report.pdf`\n\n"
        "### Key Commands Executed\n"
        "- `git commit -m \"feat: add atmospheric clouds\"`\n\n"
        "---\n## Turn 1\n### User Request\nAdd cloud images\n### Solution & Analysis\nAdded clouds.\n",
        encoding="utf-8"
    )

    # Test find_artifacts
    art_res = find_artifacts("clouds", vault_dir=tmp_path)
    assert "starter-dawn-clouds.jpg" in art_res
    assert "navid" in art_res

    # Test vault_lookup
    lookup_res = run_vault_lookup("clouds", vault_dir=tmp_path)
    assert "Navid Agency Redesign" in lookup_res
    assert "starter-dawn-clouds.jpg" in lookup_res
    assert "feat: add atmospheric clouds" in lookup_res

def test_developer_short_tokens(tmp_path: Path):
    from agent_vault.mcp_server import extract_search_tokens

    tokens = extract_search_tokens("go server")
    assert "go" in tokens
    assert "server" in tokens

    tokens_ui = extract_search_tokens("ui bug")
    assert "ui" in tokens_ui
    assert "bug" in tokens_ui

    tokens_s3 = extract_search_tokens("s3 upload bucket")
    assert "s3" in tokens_s3
    assert "upload" in tokens_s3

def test_bm25_saturation_log_dump_dominance(tmp_path: Path):
    from datetime import datetime, timezone
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # Old session from 6 months ago with 300 occurrences of 'error' in body
    old_dump = tmp_path / "conv_dump.md"
    old_dump.write_text(
        "# Ancient Server Crash\n\n**Date:** 2026-05-01\n\n" + ("error " * 300) + "\n",
        encoding="utf-8"
    )

    # Fresh session from today with 'error' in title and 2 in body
    fresh_fix = tmp_path / "conv_fresh.md"
    fresh_fix.write_text(
        f"# Fix Error in Auth Pipeline\n\n**Date:** {today_str}\n\nResolved error in auth handler error.\n",
        encoding="utf-8"
    )

    res = search_vault("error", vault_dir=tmp_path, limit=2, recency_boost=True)
    assert len(res) == 2
    # Fresh concise fix MUST outrank 300-count ancient log dump due to BM25 saturation + recency
    assert res[0]["conversation_id"] == "fresh"

def test_artifact_junk_filtering():
    from agent_vault.extractors.antigravity import is_valid_artifact_path

    assert not is_valid_artifact_path("C:/brain/conv/task.md.metadata.json")
    assert not is_valid_artifact_path("package.json")
    assert not is_valid_artifact_path("tsconfig.json")
    assert not is_valid_artifact_path("C:/brain/.system_generated/tasks/task-34.log")
    assert not is_valid_artifact_path("settings.json")

    assert is_valid_artifact_path("public/brand/hero_banner.webp")
    assert is_valid_artifact_path("docs/architecture_diagram.svg")
    assert is_valid_artifact_path("reports/financial_audit.pdf")
    assert is_valid_artifact_path("C:/brain/conv/scratch/mockup.png")

def test_find_file_context_path_accuracy(tmp_path: Path):
    from agent_vault.mcp_server import find_file_context

    # Doc A touches auth index.ts
    doc_a = tmp_path / "conv_auth.md"
    doc_a.write_text(
        "# Auth Module Refactor\n\n**Date:** 2026-11-25\n\n"
        "### Key Files & Modules Referenced\n- `packages/auth/src/index.ts`\n\n"
        "### Key Commands Executed\n- `git commit -m \"refactor auth\"`\n\n---\n## Turn 1\n### User Request\nRefactor auth\n",
        encoding="utf-8"
    )

    # Doc B touches ui index.ts
    doc_b = tmp_path / "conv_ui.md"
    doc_b.write_text(
        "# UI Button Component\n\n**Date:** 2026-11-26\n\n"
        "### Key Files & Modules Referenced\n- `packages/ui/src/index.ts`\n\n"
        "### Key Commands Executed\n- `git commit -m \"update ui\"`\n\n---\n## Turn 1\n### User Request\nUpdate UI\n",
        encoding="utf-8"
    )

    # When querying packages/auth/src/index.ts, Auth doc must be ranked #1
    auth_ctx = find_file_context("packages/auth/src/index.ts", vault_dir=tmp_path, limit=2)
    assert "Auth Module Refactor" in auth_ctx
    # Make sure Auth is the first listed result
    idx_auth = auth_ctx.find("Auth Module Refactor")
    idx_ui = auth_ctx.find("UI Button Component")
    if idx_ui != -1:
        assert idx_auth < idx_ui

def test_parse_iso_date_timezone_conversion():
    from agent_vault.mcp_server import parse_iso_date
    from datetime import timezone

    # IST +05:30 -> 16:21:40 - 5:30 = 10:51:40 UTC
    dt_ist = parse_iso_date("2026-11-27T16:21:40+05:30")
    assert dt_ist is not None
    assert dt_ist.tzinfo == timezone.utc
    assert dt_ist.hour == 10
    assert dt_ist.minute == 51

    # PST -08:00 -> 01:00:00 + 8:00 = 09:00:00 UTC
    dt_pst = parse_iso_date("2026-11-27T01:00:00-08:00")
    assert dt_pst is not None
    assert dt_pst.tzinfo == timezone.utc
    assert dt_pst.hour == 9
    assert dt_pst.minute == 0
