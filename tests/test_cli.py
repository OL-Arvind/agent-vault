from pathlib import Path
from click.testing import CliRunner
from agent_vault.cli import main, get_skill_content

def test_get_skill_content():
    """Verify that get_skill_content returns the bundled SKILL.md with valid frontmatter."""
    content = get_skill_content()
    assert "name: agent-vault" in content
    assert "Agent-Vault Intelligence Skill" in content
    assert "vault_lookup" in content

def test_install_skill_custom_dest(tmp_path: Path):
    """Test installing skill to a custom destination."""
    runner = CliRunner()
    dest_dir = tmp_path / "custom_skills"
    result = runner.invoke(main, ["install-skill", "--dest", str(dest_dir)])
    assert result.exit_code == 0
    target_file = dest_dir / "SKILL.md"
    assert target_file.exists()
    assert "name: agent-vault" in target_file.read_text(encoding="utf-8")

def test_install_skill_local(tmp_path: Path, monkeypatch):
    """Test installing skill locally (.agent/skills and .claude/skills)."""
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(main, ["install-skill", "--local"])
    assert result.exit_code == 0
    agent_skill = tmp_path / ".agent" / "skills" / "agent-vault" / "SKILL.md"
    claude_skill = tmp_path / ".claude" / "skills" / "agent-vault" / "SKILL.md"
    assert agent_skill.exists()
    assert claude_skill.exists()
    assert "name: agent-vault" in agent_skill.read_text(encoding="utf-8")

def test_install_skill_global(tmp_path: Path, monkeypatch):
    """Test installing skill to global home directory targets."""
    monkeypatch.setattr("agent_vault.cli.get_home_dir", lambda: tmp_path)
    runner = CliRunner()
    result = runner.invoke(main, ["install-skill"])
    assert result.exit_code == 0
    antigravity_target = tmp_path / ".gemini" / "config" / "skills" / "agent-vault" / "SKILL.md"
    claude_target = tmp_path / ".claude" / "skills" / "agent-vault" / "SKILL.md"
    assert antigravity_target.exists()
    assert claude_target.exists()
    assert "name: agent-vault" in antigravity_target.read_text(encoding="utf-8")
