import os
import sys
import webbrowser
import re
import time
from pathlib import Path
from typing import List, Dict, Any
import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from agent_vault.config import discover_antigravity_sources, get_default_vault_dir, get_home_dir
from agent_vault.extractors.antigravity import AntigravityExtractor
from agent_vault.extractors.claude_code import ClaudeCodeExtractor
from agent_vault.graph import build_knowledge_graph
from agent_vault.db import sync_vault_to_db
from agent_vault.mcp_server import search_vault, find_artifacts, run_mcp_server
from agent_vault import __version__

if sys.platform == "win32":
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

console = Console(highlight=False, legacy_windows=False, width=120)

@click.group()
@click.version_option(__version__, prog_name="agent-vault")
def main():
    """Agent-Vault: Turn local AI coding agent sessions into a queryable knowledge graph."""
    pass

@main.command()
def scan():
    """Discover AI agent session directories on this machine."""
    console.print(Panel.fit("[bold cyan]Agent-Vault Discovery[/bold cyan]\nScanning local system for agent session directories...", border_style="cyan"))

    table = Table(title="Detected Agent Sources", show_header=True, header_style="bold magenta")
    table.add_column("Agent / Surface", style="dim")
    table.add_column("Path")
    table.add_column("Sessions Found", justify="right")

    total_sessions = 0

    # 1. Antigravity Sources
    sources = discover_antigravity_sources()
    for label, path in sources:
        if path.exists():
            count = sum(1 for item in path.iterdir() if item.is_dir() and (item / ".system_generated" / "logs" / "transcript.jsonl").exists())
            total_sessions += count
            table.add_row(label, str(path), str(count))

    # 2. Claude Code Sources
    try:
        claude_sessions = ClaudeCodeExtractor().discover_sessions()
        if claude_sessions:
            claude_path = str(Path.home() / ".claude" / "projects")
            table.add_row("Claude Code CLI", claude_path, str(len(claude_sessions)))
            total_sessions += len(claude_sessions)
    except Exception:
        pass

    if total_sessions == 0:
        console.print("[yellow]No AI agent session transcripts found.[/yellow]")
        console.print("Make sure you have run Antigravity or Claude Code on this machine.")
        return

    console.print(table)
    console.print(f"[green][+] Found {total_sessions} active agent sessions ready to vault.[/green]")

def rebuild_index_file(vault_dir: Path) -> List[Dict[str, Any]]:
    """Compiles INDEX.md from all conv_*.md cards currently in vault_dir."""
    vault_index = []
    for fpath in vault_dir.glob("conv_*.md"):
        try:
            content = fpath.read_text(encoding="utf-8", errors="ignore")
            title_match = re.search(r'^#\s+(.+)$', content, re.MULTILINE)
            date_match = re.search(r'\*\*Date:\*\*\s*(.+)$', content, re.MULTILINE)
            turns_count = len(re.findall(r'^## Turn \d+', content, re.MULTILINE))
            conv_id = fpath.stem.replace("conv_", "")
            vault_index.append({
                "id": conv_id,
                "title": title_match.group(1).strip() if title_match else conv_id,
                "date": date_match.group(1).strip() if date_match else "",
                "file": fpath.name,
                "turns": turns_count or 1
            })
        except Exception:
            continue

    vault_index.sort(key=lambda x: x["date"], reverse=True)
    index_md = [
        "# Antigravity Knowledge Vault Index",
        "",
        f"Total indexed engineering conversations: **{len(vault_index)}**",
        "",
        "| Date | Title | Turns | Conversation ID | File |",
        "| :--- | :--- | :--- | :--- | :--- |"
    ]
    for item in vault_index:
        clean_title = item['title'].replace('|', '-').strip()
        cid_short = item['id'][:8] + "..."
        index_md.append(f"| {item['date'][:10]} | {clean_title} | {item['turns']} | `{cid_short}` | [{item['file']}](./{item['file']}) |")

    (vault_dir / "INDEX.md").write_text("\n".join(index_md), encoding="utf-8")
    return vault_index

@main.command()
@click.option("--output", "-o", type=click.Path(), default=None, help="Custom output directory for the vault.")
@click.option("--force", "-f", is_flag=True, help="Force full rebuild of all conversation cards.")
def build(output, force):
    """Normalize agent transcripts into Markdown dev cards and build the Knowledge Graph."""
    vault_dir = Path(output) if output else get_default_vault_dir()
    vault_dir.mkdir(parents=True, exist_ok=True)

    mode_label = "Full Rebuild" if force else "Incremental Sync"
    console.print(Panel.fit(f"[bold green]Building Agent-Vault[/bold green]\nDestination: [cyan]{vault_dir}[/cyan]\nMode: [bold]{mode_label} (Read-Only on source files)[/bold]", border_style="green"))

    extractors = [AntigravityExtractor(), ClaudeCodeExtractor()]
    all_sessions = []
    for ext in extractors:
        try:
            for label, s_path in ext.discover_sessions():
                all_sessions.append((ext, label, s_path))
        except Exception:
            pass

    if not all_sessions:
        console.print("[red]No sessions found to extract. Run 'agent-vault scan' first.[/red]")
        return

    console.print(f"[*] Checking {len(all_sessions)} sessions across {len(extractors)} agent extractors...")
    seen = set()
    newly_processed = 0

    with console.status("[bold green]Extracting and cleaning session transcripts..."):
        for ext, label, s_path in all_sessions:
            conv_id = s_path.stem if s_path.is_file() else s_path.name
            if conv_id in seen:
                continue

            out_file = vault_dir / f"conv_{conv_id}.md"
            t_file = s_path if s_path.is_file() else (s_path / ".system_generated" / "logs" / "transcript.jsonl")

            # Incremental check: if card exists and is newer than transcript, skip expensive parsing
            if not force and out_file.exists() and t_file.exists():
                try:
                    if out_file.stat().st_mtime >= t_file.stat().st_mtime:
                        seen.add(conv_id)
                        continue
                except Exception:
                    pass

            parsed = ext.parse_session(s_path)
            if not parsed or not parsed.get("turns"):
                continue

            md_content = ext.render_markdown(conv_id, label, parsed)
            out_file.write_text(md_content, encoding="utf-8")

            seen.add(conv_id)
            newly_processed += 1

    if newly_processed == 0 and not force:
        html_file = vault_dir / "graphify-out" / "graph.html"
        graph_json = vault_dir / "graphify-out" / "graph.json"
        db_file = vault_dir / "vault.db"
        if (html_file.exists() or graph_json.exists()) and db_file.exists():
            console.print("[green][+] Vault, SQLite FTS5 index, and Knowledge Graph are already up to date. (Use --force to rebuild)[/green]")
            return

    # Master INDEX.md
    vault_index = rebuild_index_file(vault_dir)
    console.print(f"[green][+] Vault updated: {newly_processed} new/modified cards ({len(vault_index)} total in INDEX.md)[/green]")

    # Sync SQLite FTS5 Database
    synced_db = sync_vault_to_db(vault_dir, force=force)
    console.print(f"[green][+] SQLite FTS5 index synchronized ({synced_db} cards updated in vault.db)[/green]")

    # Build Graph
    with console.status("[bold cyan]Constructing Knowledge Graph & Community Clusters..."):
        graph_res = build_knowledge_graph(vault_dir)

    console.print(f"[bold green][+] Knowledge Graph Compiled![/bold green] ({graph_res.get('nodes', 0)} nodes, {graph_res.get('edges', 0)} edges)")
    html_file = vault_dir / "graphify-out" / "graph.html"
    if html_file.exists():
        console.print(f"[green][+] Interactive 3D visualizer saved:[/green] [cyan]{html_file}[/cyan]")
    else:
        console.print("[yellow][!] Graphify was not detected to compile graph.html.[/yellow]")
        console.print("    Please install Graphify: [bold cyan]uv tool install graphifyy[/bold cyan] (or [bold cyan]pip install graphifyy[/bold cyan])")
        console.print("    Then re-run: [bold]agent-vault build[/bold]")
    console.print("\n[cyan]Tip: Run [bold]agent-vault view[/bold] to open your interactive graph in the browser.[/cyan]")

@main.command()
@click.option("--output", "-o", type=click.Path(), default=None, help="Vault directory.")
@click.option("--interval", "-i", type=int, default=15, help="Polling interval in seconds (default: 15).")
@click.option("--with-graph", is_flag=True, help="Recompile full 3D Knowledge Graph on updates (slower, resource-intensive).")
def watch(output, interval, with_graph):
    """Continuously monitor agent session directories for new chats and auto-update the vault."""
    vault_dir = Path(output) if output else get_default_vault_dir()
    vault_dir.mkdir(parents=True, exist_ok=True)

    mode_note = "Auto-compiling 3D Graph on changes" if with_graph else "Fast Dev-Card & Index sync (Graph untouched)"
    console.print(Panel.fit(
        f"[bold cyan]Agent-Vault Background Watcher[/bold cyan]\n"
        f"Monitoring active agent sources every [green]{interval}s[/green]...\n"
        f"Mode: [bold]{mode_note}[/bold]\n"
        f"Destination Vault: [dim]{vault_dir}[/dim]\n"
        f"Press [bold red]Ctrl+C[/bold red] to stop.",
        border_style="cyan"
    ))

    extractor = AntigravityExtractor()
    known_mtimes = {}

    # Initialize known mtimes from existing vault cards
    sources = discover_antigravity_sources()
    for _, brain_dir in sources:
        if not brain_dir.exists():
            continue
        for conv_dir in brain_dir.iterdir():
            if conv_dir.is_dir():
                t_path = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
                out_card = vault_dir / f"conv_{conv_dir.name}.md"
                if t_path.exists() and out_card.exists() and out_card.stat().st_mtime >= t_path.stat().st_mtime:
                    known_mtimes[str(t_path)] = t_path.stat().st_mtime

    console.print(f"[dim]Tracking {len(known_mtimes)} existing synced sessions. Awaiting updates...[/dim]")

    try:
        while True:
            updated_sessions = []
            sources = discover_antigravity_sources()
            for label, brain_dir in sources:
                if not brain_dir.exists():
                    continue
                for conv_dir in brain_dir.iterdir():
                    if conv_dir.is_dir():
                        t_path = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
                        if t_path.exists():
                            mtime = t_path.stat().st_mtime
                            if str(t_path) not in known_mtimes or mtime > known_mtimes[str(t_path)]:
                                updated_sessions.append((label, conv_dir, t_path, mtime))

            if updated_sessions:
                console.print(f"\n[bold green]Detected {len(updated_sessions)} new/updated agent session(s)![/bold green] Syncing to vault...")
                for label, conv_dir, t_path, mtime in updated_sessions:
                    conv_id = conv_dir.name
                    parsed = extractor.parse_session(conv_dir)
                    if parsed and parsed.get("turns"):
                        md_content = extractor.render_markdown(conv_id, label, parsed)
                        out_file = vault_dir / f"conv_{conv_id}.md"
                        out_file.write_text(md_content, encoding="utf-8")
                        known_mtimes[str(t_path)] = mtime
                        console.print(f"  [cyan]✓[/cyan] Synced: [bold]{parsed['title'][:55]}[/bold] (`{conv_id[:8]}`)")

                # Refresh Index & SQLite FTS5 database
                rebuild_index_file(vault_dir)
                sync_vault_to_db(vault_dir)
                if with_graph:
                    build_knowledge_graph(vault_dir)
                    console.print("[green]✓ Vault cards, SQLite FTS5, and Knowledge Graph updated.[/green]\n")
                else:
                    console.print("[green]✓ Vault cards, SQLite FTS5 & INDEX.md synced. (Run 'agent-vault build' to refresh graph)[/green]\n")

            time.sleep(interval)
    except KeyboardInterrupt:
        console.print("\n[yellow]Watcher stopped.[/yellow]")

@main.command()
@click.option("--dir", "-d", type=click.Path(), default=None, help="Vault directory.")
def view(dir):
    """Open the interactive graph.html visualizer in your default browser."""
    vault_dir = Path(dir) if dir else get_default_vault_dir()
    out_dir = vault_dir / "graphify-out"
    html_file = out_dir / "graph.html"

    if not html_file.exists():
        # Check if vault exists and build visualizer via Graphify
        if (out_dir / "graph.json").exists() or any(vault_dir.glob("conv_*.md")):
            console.print("[yellow]graph.html not found, compiling visualizer with Graphify...[/yellow]")
            build_knowledge_graph(vault_dir, out_dir)
        else:
            console.print(f"[red]No vault data found in {vault_dir}.[/red]")
            console.print("Run 'agent-vault build' first to extract your sessions and compile the graph.")
            return

    if not html_file.exists():
        console.print("[red]Graphify is required to generate the interactive graph visualizer.[/red]")
        console.print("Please install Graphify: [bold cyan]uv tool install graphifyy[/bold cyan] (or [bold cyan]pip install graphifyy[/bold cyan])")
        console.print("Then run: [bold]agent-vault build[/bold]")
        return

    console.print(f"[green]Opening Knowledge Graph in your browser:[/green] [cyan]{html_file}[/cyan]")
    webbrowser.open(html_file.resolve().as_uri())

@main.command()
@click.argument("query", nargs=-1, required=True)
@click.option("--limit", "-l", default=5, help="Number of results to show.")
@click.option("--no-recency", is_flag=True, help="Disable recency decay weighting (pure lexical ranking).")
def search(query, limit, no_recency):
    """Search past agent solutions by keyword or phrase with recency weighting."""
    query_str = " ".join(query).strip()
    results = search_vault(query_str, limit=limit, recency_boost=not no_recency)
    if not results:
        console.print(f"[yellow]No past solutions found matching '{query_str}'.[/yellow]")
        return

    table = Table(title=f"Results for '{query_str}'", show_header=True, header_style="bold green", expand=False)
    table.add_column("ID", style="bold cyan", width=10)
    table.add_column("Date", style="dim", width=12)
    table.add_column("Score", style="bold yellow", justify="right", width=8)
    table.add_column("Topic", width=32)
    table.add_column("Snippet")

    for r in results:
        clean_snip = re.sub(r'\s+', ' ', r["snippet"]).strip()
        table.add_row(r["conversation_id"][:8], r["date"][:10], str(r["score"]), r["title"][:30], clean_snip[:60] + "...")

    console.print(table)
    console.print("\n[dim]Tip: Run [bold cyan]agent-vault show <ID>[/bold cyan] to view the full dev card & code solution.[/dim]")

@main.command()
@click.argument("query", nargs=-1, required=True)
@click.option("--limit", "-l", default=5, help="Number of results to show.")
def artifacts(query, limit):
    """Search specifically through generated media, images, mockups, and artifacts across past sessions."""
    from rich.markdown import Markdown
    query_str = " ".join(query).strip()
    res = find_artifacts(query_str, limit=limit)
    console.print(Markdown(res))

@main.command()
@click.argument("conv_id")
@click.option("--open", "-o", "open_editor", is_flag=True, help="Open dev card file in your default system editor.")
def show(conv_id, open_editor):
    """View the full Markdown dev card and code solution for a conversation ID."""
    vault_dir = get_default_vault_dir()
    clean_id = conv_id.replace("conv_", "").strip().lower()

    # Try exact match or partial match
    target = vault_dir / f"conv_{clean_id}.md"
    if not target.exists():
        matches = [f for f in vault_dir.glob("conv_*.md") if clean_id in f.stem.lower()]
        if matches:
            target = matches[0]
        else:
            console.print(f"[red]No dev card found matching ID '{conv_id}' in {vault_dir}[/red]")
            return

    if open_editor:
        import subprocess
        console.print(f"[green]Opening dev card:[/green] [cyan]{target}[/cyan]")
        if sys.platform == "win32":
            os.startfile(str(target))
        else:
            subprocess.run(["xdg-open" if sys.platform != "darwin" else "open", str(target)])
        return

    from rich.markdown import Markdown
    md_text = target.read_text(encoding="utf-8", errors="ignore")
    console.print(Panel(f"[bold cyan]Dev Card:[/bold cyan] {target.name}\n[dim]Path: {target}[/dim]", border_style="cyan"))
    console.print(Markdown(md_text))

@main.command()
@click.argument("query", nargs=-1, required=True)
@click.option("--provider", "-p", default=None, help="LLM Provider (gemini, groq, openai, anthropic, ollama, deepseek).")
@click.option("--model", "-m", default=None, help="Model name override.")
@click.option("--key", "-k", default=None, help="API key override.")
@click.option("--limit", "-l", default=5, help="Number of session cards to analyze.")
def ask(query, provider, model, key, limit):
    """Ask your vault natural-language questions and synthesize AI insights from past sessions."""
    query_str = " ".join(query).strip()

    from agent_vault.ask import synthesize_vault_answer, detect_provider
    from rich.markdown import Markdown

    # Check if a provider is configured
    det_prov, det_key, det_model = detect_provider()
    active_prov = provider or det_prov
    active_key = key or det_key

    if not active_prov or not active_key:
        console.print(Panel.fit(
            "[bold yellow]Direct Terminal AI: No Provider Key Configured[/bold yellow]\n\n"
            "You have two ways to get AI answers from your vault:\n\n"
            "[bold cyan]Option 1: Use MCP with Your Existing AI Agents (Zero API Cost)[/bold cyan]\n"
            "Agent-Vault works out-of-the-box with any agent (Antigravity, Cursor, Claude Code, Meta Muse).\n"
            "Just add Agent-Vault to your agent's MCP config: [dim]`agent-vault mcp`[/dim]\n"
            "Then ask your agent directly in chat: [italic]'Search my vault for repeated patterns'[/italic]\n\n"
            "[bold cyan]Option 2: Bring Your Own API Key in the Terminal[/bold cyan]\n"
            "Set an environment variable and rerun this command:\n"
            "  • [bold green]Google Gemini (Free tier):[/bold green]  $env:GEMINI_API_KEY = \"AIza...\"\n"
            "  • [bold green]Groq (Free & Ultra Fast):[/bold green]   $env:GROQ_API_KEY = \"gsk_...\"\n"
            "  • [bold green]OpenAI:[/bold green]                    $env:OPENAI_API_KEY = \"sk-...\"\n"
            "  • [bold green]Anthropic:[/bold green]                 $env:ANTHROPIC_API_KEY = \"sk-ant-...\"\n"
            "  • [bold green]Local Ollama (100% Offline):[/bold green] Run 'ollama serve' (http://localhost:11434)",
            border_style="yellow"
        ))
        return

    with console.status(f"[bold cyan]Searching vault & synthesizing insights with {active_prov}...[/bold cyan]"):
        res = synthesize_vault_answer(
            query=query_str,
            limit=limit,
            provider=provider,
            api_key=key,
            model=model
        )

    if res["status"] == "no_matches":
        console.print(f"[yellow]{res['answer']}[/yellow]")
        return
    elif res["status"] == "error":
        console.print(f"[red]Error calling {res.get('provider')}: {res.get('error')}[/red]")
        return

    console.print(Panel(
        f"[bold green]Agent-Vault Synthesis[/bold green] [dim]({res['provider']} &bull; {res['model']})[/dim]",
        border_style="green"
    ))
    console.print(Markdown(res["answer"]))

    if res.get("sources"):
        console.print("\n[dim]Sources Consulted:[/dim]")
        for s in res["sources"]:
            console.print(f"  [dim]&bull; [{s['date'][:10]}] [cyan]{s['title'][:40]}[/cyan] (`agent-vault show {s['id'][:8]}`)[/dim]")

def get_skill_content() -> str:
    """Retrieve the bundled SKILL.md content."""
    res_path = Path(__file__).parent / "resources" / "SKILL.md"
    if res_path.exists():
        return res_path.read_text(encoding="utf-8")
    repo_path = Path(__file__).parent.parent / "skills" / "agent-vault" / "SKILL.md"
    if repo_path.exists():
        return repo_path.read_text(encoding="utf-8")
    try:
        import importlib.resources as pkg_resources
        return pkg_resources.read_text("agent_vault.resources", "SKILL.md", encoding="utf-8")
    except Exception:
        pass
    raise FileNotFoundError("Could not find bundled SKILL.md")

@main.command("install-skill")
@click.option("--local", is_flag=True, help="Install to current project directory (.agent/skills and .claude/skills) instead of global.")
@click.option("--dest", type=click.Path(), help="Custom destination directory to install the SKILL.md file.")
def install_skill(local: bool, dest: str = None):
    """Install the agent-vault intelligence skill for Antigravity, Claude Code, and other AI agents."""
    try:
        content = get_skill_content()
    except Exception as e:
        console.print(f"[bold red]Failed to load SKILL.md:[/bold red] {e}")
        return

    console.print(Panel.fit(
        "[bold cyan]Agent-Vault Skill Installer[/bold cyan]\n"
        "Installing the agent-vault skill playbook so AI agents know how to search and recall past solutions...",
        border_style="cyan"
    ))

    targets = []
    if dest:
        dest_path = Path(dest)
        if dest_path.is_file():
            targets.append(("Custom Target", dest_path))
        else:
            targets.append(("Custom Target", dest_path / "SKILL.md"))
    elif local:
        cwd = Path.cwd()
        targets.append(("Local Project (.agent)", cwd / ".agent" / "skills" / "agent-vault" / "SKILL.md"))
        targets.append(("Local Project (.claude)", cwd / ".claude" / "skills" / "agent-vault" / "SKILL.md"))
    else:
        home = get_home_dir()
        targets.append(("Google Antigravity", home / ".gemini" / "config" / "skills" / "agent-vault" / "SKILL.md"))
        targets.append(("Claude Code", home / ".claude" / "skills" / "agent-vault" / "SKILL.md"))

    installed_count = 0
    for label, target_path in targets:
        try:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(content, encoding="utf-8")
            console.print(f"  [bold green][+][/bold green] Installed for [bold]{label}[/bold]: [dim]{target_path}[/dim]")
            installed_count += 1
        except Exception as e:
            console.print(f"  [bold yellow][!][/bold yellow] Could not write to {label} ({target_path}): {e}")

    if installed_count > 0:
        console.print(Panel.fit(
            "[bold green][✓] Agent Skill successfully installed![/bold green]\n\n"
            "You can now trigger it in your chats with:\n"
            "  • [bold cyan]@agent-vault[/bold cyan] [italic]check how we configured the connection pool before[/italic]\n"
            "  • [bold cyan]@agent-vault[/bold cyan] [italic]why was this file written this way?[/italic]",
            border_style="green"
        ))

@main.command()
def mcp():
    """Start the Model Context Protocol (MCP) server for AI agents."""
    run_mcp_server()

if __name__ == "__main__":
    main()
