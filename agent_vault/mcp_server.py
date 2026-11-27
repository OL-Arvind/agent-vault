import json
import re
import math
from datetime import datetime, timezone
from pathlib import Path
from collections import Counter
from typing import List, Dict, Any, Optional

from agent_vault.config import get_default_vault_dir

# Standard MCP tool annotations declaring behavior hints for AI clients
READ_ONLY_TOOL_ANNOTATIONS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}

_GRAPH_CACHE: Optional[Dict[str, Any]] = None

def parse_iso_date(date_str: str) -> Optional[datetime]:
    """Parses various date/timestamp formats into a timezone-aware UTC datetime."""
    if not date_str or date_str == "Unknown":
        return None
    clean = date_str.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(clean[:19], fmt[:len(clean[:19])])
            return dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
    m = re.search(r'(\d{4})-(\d{2})-(\d{2})', clean)
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=timezone.utc)
        except Exception:
            pass
    return None

def compute_recency_multiplier(session_dt: Optional[datetime], now_dt: Optional[datetime] = None) -> float:
    """
    Computes an exponential decay multiplier based on session age.
    Recent sessions (< 3 days) receive a significant relevance boost.
    Older sessions smoothly decay toward baseline, preventing ancient verbose sessions from drowning out fresh fixes.
    """
    if not session_dt:
        return 0.75
    if now_dt is None:
        now_dt = datetime.now(timezone.utc)

    delta_days = max(0.0, (now_dt - session_dt).total_seconds() / 86400.0)
    # Exponential half-life of 30 days
    decay = math.exp(-0.0231 * delta_days)
    recent_bonus = 0.8 if delta_days <= 2.0 else (0.35 if delta_days <= 7.0 else 0.0)
    multiplier = (0.35 + 0.65 * decay) + recent_bonus
    return max(0.2, min(2.5, multiplier))

def get_cached_graph(vault_dir: Path) -> Optional[Dict[str, Any]]:
    """Loads and caches graph.json in memory for rapid repeated graph queries."""
    global _GRAPH_CACHE
    if _GRAPH_CACHE is not None:
        return _GRAPH_CACHE
    graph_path = vault_dir / "graphify-out" / "graph.json"
    if not graph_path.exists():
        return None
    try:
        with open(graph_path, "r", encoding="utf-8") as f:
            _GRAPH_CACHE = json.load(f)
        return _GRAPH_CACHE
    except Exception:
        return None


def search_vault(query: str, vault_dir: Path = None, limit: int = 5, recency_boost: bool = True) -> List[Dict[str, Any]]:
    """Searches past sessions with section-weighted ranking and recency decay."""
    if vault_dir is None:
        vault_dir = get_default_vault_dir()

    results = []
    tokens = [t.lower() for t in query.split() if len(t) > 2]
    if not tokens:
        tokens = [query.lower()]

    for fpath in vault_dir.glob("conv_*.md"):
        try:
            content = fpath.read_text(encoding="utf-8", errors="ignore")
            lower_content = content.lower()

            # Fast preliminary filter
            if not any(tok in lower_content for tok in tokens):
                continue

            # Extract sections for weighted scoring
            title_match = re.search(r'^#\s+(.+)$', content, re.MULTILINE)
            title = title_match.group(1).strip() if title_match else fpath.stem
            lower_title = title.lower()

            date_match = re.search(r'\*\*Date:\*\*\s*(.+)$', content, re.MULTILINE)
            date_val = date_match.group(1).strip() if date_match else "Unknown"

            files_section = ""
            files_match = re.search(r'### Key Files & Modules Referenced\n(.*?)(?=\n###|\n---|\n##)', content, re.DOTALL)
            if files_match:
                files_section = files_match.group(1).lower()

            commands_section = ""
            commands_match = re.search(r'### Key Commands Executed\n(.*?)(?=\n###|\n---|\n##)', content, re.DOTALL)
            if commands_match:
                commands_section = commands_match.group(1).lower()

            artifacts_section = ""
            artifacts_match = re.search(r'### Generated Media & Artifacts\n(.*?)(?=\n###|\n---|\n##)', content, re.DOTALL)
            if artifacts_match:
                artifacts_section = artifacts_match.group(1).lower()

            # Weighted scoring: Title (10x), Files (5x), Commands (5x), Artifacts (5x), Body (1x)
            base_score = 0.0
            for tok in tokens:
                title_hits = lower_title.count(tok)
                files_hits = files_section.count(tok)
                commands_hits = commands_section.count(tok)
                artifacts_hits = artifacts_section.count(tok)
                body_hits = lower_content.count(tok)
                base_score += (10.0 * title_hits) + (5.0 * files_hits) + (5.0 * commands_hits) + (5.0 * artifacts_hits) + (1.0 * body_hits)

            if base_score > 0:
                final_score = base_score
                if recency_boost:
                    dt = parse_iso_date(date_val)
                    mult = compute_recency_multiplier(dt)
                    final_score = round(base_score * mult, 2)

                # Extract clean excerpt around first token match
                idx = min((lower_content.find(tok) for tok in tokens if tok in lower_content), default=0)
                start = max(0, idx - 100)
                end = min(len(content), idx + 300)
                snippet = content[start:end].replace('\n', ' ')

                results.append({
                    "conversation_id": fpath.stem.replace("conv_", ""),
                    "title": title,
                    "date": date_val,
                    "score": round(final_score, 2),
                    "base_score": round(base_score, 2),
                    "snippet": f"...{snippet}...",
                    "file_path": str(fpath.resolve())
                })
        except Exception:
            continue

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:limit]


def extract_card_section(content: str, section: str = "summary") -> str:
    """Extracts targeted sections from a Markdown dev card to protect agent context window."""
    sec = section.strip().lower() if section else "summary"

    if sec == "full":
        return content

    title_match = re.search(r'^#\s+(.+)$', content, re.MULTILINE)
    title = title_match.group(1).strip() if title_match else "Conversation Card"

    date_match = re.search(r'\*\*Date:\*\*\s*(.+)$', content, re.MULTILINE)
    date_val = date_match.group(1).strip() if date_match else "Unknown"

    files_match = re.search(r'### Key Files & Modules Referenced\n(.*?)(?=\n###|\n---|\n##)', content, re.DOTALL)
    files_text = files_match.group(1).strip() if files_match else ""

    commands_match = re.search(r'### Key Commands Executed\n(.*?)(?=\n###|\n---|\n##)', content, re.DOTALL)
    commands_text = commands_match.group(1).strip() if commands_match else ""

    if sec == "files":
        return f"# Files Referenced: {title} ({date_val})\n\n{files_text if files_text else 'No specific files recorded.'}"

    if sec in ("commits", "commands"):
        return f"# Key Commands / Commits: {title} ({date_val})\n\n{commands_text if commands_text else 'No commands recorded.'}"

    if sec in ("artifacts", "media"):
        artifacts_match = re.search(r'### Generated Media & Artifacts\n(.*?)(?=\n###|\n---|\n##)', content, re.DOTALL)
        artifacts_text = artifacts_match.group(1).strip() if artifacts_match else ""
        return f"# Generated Media & Artifacts: {title} ({date_val})\n\n{artifacts_text if artifacts_text else 'No media or artifacts recorded in this session.'}"

    if sec.startswith("turn_"):
        turn_num = sec.replace("turn_", "").strip()
        turn_pattern = re.compile(rf'## Turn {turn_num}\s*\([^)]*\)(.*?)(?=\n## Turn|\Z)', re.DOTALL)
        t_match = turn_pattern.search(content)
        if t_match:
            return f"# {title} - Turn {turn_num}\n\n{t_match.group(0).strip()}"
        return f"Turn {turn_num} not found in conversation."

    # Default: "summary"
    t1_match = re.search(r'## Turn 1\s*\([^)]*\)\s*\n### User Request\n(.*?)(?=\n### Solution|\n## Turn|\n---|\Z)', content, re.DOTALL)
    t1_req = t1_match.group(1).strip() if t1_match else ""
    if len(t1_req) > 500:
        t1_req = t1_req[:500] + "..."

    turns = list(re.finditer(r'### Solution & Analysis\n(.*?)(?=\n---|\n## Turn|\Z)', content, re.DOTALL))
    final_sol = ""
    if turns:
        final_sol = turns[-1].group(1).strip()
        if len(final_sol) > 1200:
            final_sol = final_sol[:1200] + "\n...[truncated for brevity. Pass section='full' for unabridged text]..."

    # If document has non-standard turn structure (e.g. short mock files), return full text
    if not t1_req and not final_sol and len(content) < 3000:
        return content

    summary_lines = [
        f"# {title}",
        f"- **Date:** {date_val}",
        "- **Mode:** Compact Executive Digest (Pass section='full' for complete transcript)",
        "",
        "### Initial Problem / Request",
        t1_req if t1_req else "*No prompt recorded.*",
        ""
    ]

    if files_text:
        flist = [line for line in files_text.splitlines() if line.strip()][:10]
        summary_lines.append("### Key Files Touched")
        summary_lines.extend(flist)
        if len(files_text.splitlines()) > 10:
            summary_lines.append(f"- *...and {len(files_text.splitlines()) - 10} more files*")
        summary_lines.append("")

    if commands_text:
        commits = [c for c in commands_text.splitlines() if "commit" in c.lower() or "git" in c.lower()][:6]
        if commits:
            summary_lines.append("### Key Commits Executed")
            summary_lines.extend(commits)
            summary_lines.append("")

    if final_sol:
        summary_lines.append("### Final Solution & Outcome")
        summary_lines.append(final_sol)

    return "\n".join(summary_lines)


def find_file_context(file_path: str, vault_dir: Path = None, limit: int = 5) -> str:
    """Finds past conversations that referenced or modified a given file path."""
    if vault_dir is None:
        vault_dir = get_default_vault_dir()

    clean_path = file_path.replace('\\', '/').strip('\"\'')
    file_name = Path(clean_path).name.lower()
    norm_path = clean_path.lower()

    matches = []
    for fpath in vault_dir.glob("conv_*.md"):
        try:
            content = fpath.read_text(encoding="utf-8", errors="ignore")
            lower_content = content.lower()

            files_match = re.search(r'### Key Files & Modules Referenced\n(.*?)(?=\n###|\n---|\n##)', content, re.DOTALL)
            in_key_files = False
            if files_match and (file_name in files_match.group(1).lower() or norm_path in files_match.group(1).lower()):
                in_key_files = True

            commands_match = re.search(r'### Key Commands Executed\n(.*?)(?=\n###|\n---|\n##)', content, re.DOTALL)
            in_commands = False
            if commands_match and (file_name in commands_match.group(1).lower() or norm_path in commands_match.group(1).lower()):
                in_commands = True

            if in_key_files or in_commands or norm_path in lower_content or file_name in lower_content:
                title_match = re.search(r'^#\s+(.+)$', content, re.MULTILINE)
                title = title_match.group(1).strip() if title_match else fpath.stem

                date_match = re.search(r'\*\*Date:\*\*\s*(.+)$', content, re.MULTILINE)
                date_val = date_match.group(1).strip() if date_match else "Unknown"

                commits = []
                if commands_match:
                    for line in commands_match.group(1).splitlines():
                        if "commit" in line.lower() or file_name in line.lower():
                            commits.append(line.strip('- `').strip('`'))

                t1_match = re.search(r'## Turn 1\s*\([^)]*\)\s*\n### User Request\n(.*?)(?=\n### Solution|\n## Turn|\n---|\Z)', content, re.DOTALL)
                prompt_snippet = t1_match.group(1).strip()[:200] if t1_match else "Session discussion"

                score = (10 if in_key_files else 0) + (5 if in_commands else 0) + (1 if file_name in lower_content else 0)

                matches.append({
                    "date": date_val,
                    "id": fpath.stem.replace("conv_", ""),
                    "title": title,
                    "prompt": prompt_snippet,
                    "commits": commits[:3],
                    "score": score
                })
        except Exception:
            continue

    if not matches:
        return f"No past agent sessions found referencing file: '{file_path}'"

    matches.sort(key=lambda x: (x["score"], x["date"]), reverse=True)
    out = [f"## Past Agent Context for `{file_path}` ({len(matches)} sessions found)\n"]
    for m in matches[:limit]:
        out.append(f"### [{m['date'][:10]}] {m['title']}")
        out.append(f"- **Conversation ID:** `{m['id']}`")
        out.append(f"- **Intent / Prompt:** {m['prompt']}...")
        if m["commits"]:
            out.append("- **Relevant Commits:**")
            for c in m["commits"]:
                out.append(f"  - `{c}`")
        out.append("")

    return "\n".join(out)


def find_commits(query: str, vault_dir: Path = None, limit: int = 5) -> str:
    """Searches specifically through past Git commit messages executed by agents."""
    if vault_dir is None:
        vault_dir = get_default_vault_dir()

    tokens = [t.lower() for t in query.split() if len(t) > 2]
    if not tokens:
        tokens = [query.lower()]

    matches = []
    for fpath in vault_dir.glob("conv_*.md"):
        try:
            content = fpath.read_text(encoding="utf-8", errors="ignore")
            commands_match = re.search(r'### Key Commands Executed\n(.*?)(?=\n###|\n---|\n##)', content, re.DOTALL)
            if not commands_match:
                continue

            commands_text = commands_match.group(1)
            lower_commands = commands_text.lower()

            if any(tok in lower_commands for tok in tokens):
                title_match = re.search(r'^#\s+(.+)$', content, re.MULTILINE)
                title = title_match.group(1).strip() if title_match else fpath.stem
                date_match = re.search(r'\*\*Date:\*\*\s*(.+)$', content, re.MULTILINE)
                date_val = date_match.group(1).strip() if date_match else "Unknown"

                matching_commits = []
                for line in commands_text.splitlines():
                    cleaned = line.strip('- `').strip('`')
                    if any(tok in cleaned.lower() for tok in tokens):
                        matching_commits.append(cleaned)

                if matching_commits:
                    matches.append({
                        "date": date_val,
                        "id": fpath.stem.replace("conv_", ""),
                        "title": title,
                        "commits": matching_commits
                    })
        except Exception:
            continue

    if not matches:
        return f"No past commits found matching: '{query}'"

    matches.sort(key=lambda x: x["date"], reverse=True)
    out = [f"## Past Git Commits Matching `{query}`\n"]
    for m in matches[:limit]:
        out.append(f"### [{m['date'][:10]}] {m['title']} (`{m['id'][:8]}`)")
        for c in m["commits"]:
            out.append(f"- `{c}`")
        out.append("")

    return "\n".join(out)


def find_artifacts(query: str, vault_dir: Path = None, limit: int = 5) -> str:
    """Searches specifically through generated media, images, mockups, and artifacts across past sessions."""
    if vault_dir is None:
        vault_dir = get_default_vault_dir()

    tokens = [t.lower() for t in query.split() if len(t) > 2]
    if not tokens:
        tokens = [query.lower()]

    matches = []
    for fpath in vault_dir.glob("conv_*.md"):
        try:
            content = fpath.read_text(encoding="utf-8", errors="ignore")
            artifacts_match = re.search(r'### Generated Media & Artifacts\n(.*?)(?=\n###|\n---|\n##)', content, re.DOTALL)
            if not artifacts_match:
                continue

            artifacts_text = artifacts_match.group(1)
            lower_artifacts = artifacts_text.lower()

            title_match = re.search(r'^#\s+(.+)$', content, re.MULTILINE)
            title = title_match.group(1).strip() if title_match else fpath.stem
            date_match = re.search(r'\*\*Date:\*\*\s*(.+)$', content, re.MULTILINE)
            date_val = date_match.group(1).strip() if date_match else "Unknown"

            matching_artifacts = []
            for line in artifacts_text.splitlines():
                cleaned = line.strip('- `').strip('`')
                if any(tok in cleaned.lower() for tok in tokens) or any(tok in title.lower() for tok in tokens):
                    matching_artifacts.append(cleaned)

            if matching_artifacts:
                matches.append({
                    "date": date_val,
                    "id": fpath.stem.replace("conv_", ""),
                    "title": title,
                    "artifacts": matching_artifacts
                })
        except Exception:
            continue

    if not matches:
        return f"No past media or artifacts found matching: '{query}'"

    matches.sort(key=lambda x: x["date"], reverse=True)
    out = [f"## Past Media & Artifacts Matching `{query}`\n"]
    for m in matches[:limit]:
        out.append(f"### [{m['date'][:10]}] {m['title']} (`{m['id'][:8]}`)")
        for a in m["artifacts"]:
            out.append(f"- {a}")
        out.append("")

    return "\n".join(out)


def run_vault_lookup(query: str, vault_dir: Path = None, limit: int = 3) -> str:
    """Unified one-stop lookup across solutions, commits, and media/artifacts to eliminate agent query fatigue."""
    if vault_dir is None:
        vault_dir = get_default_vault_dir()

    solutions = search_vault(query, vault_dir=vault_dir, limit=limit, recency_boost=True)
    commits_text = find_commits(query, vault_dir=vault_dir, limit=limit)
    artifacts_text = find_artifacts(query, vault_dir=vault_dir, limit=limit)

    out = [f"# Unified Vault Lookup for `{query}`\n"]

    out.append("### 1. Top Past Solutions")
    if solutions:
        for s in solutions:
            out.append(f"- **[{s['date'][:10]}] {s['title']}** (`{s['conversation_id'][:8]}`) [Score: {s['score']}]")
            out.append(f"  *Snippet:* {s['snippet']}")
    else:
        out.append("- *No direct solution matches found.*")
    out.append("")

    out.append("### 2. Relevant Commits & Commands")
    if "No past commits found" not in commits_text:
        out.append(commits_text)
    else:
        out.append("- *No direct commit matches found.*")
    out.append("")

    out.append("### 3. Relevant Media & Artifacts")
    if "No past media or artifacts found" not in artifacts_text:
        out.append(artifacts_text)
    else:
        out.append("- *No direct media or artifact matches found.*")

    return "\n".join(out)


def query_graph(query: str, mode: str = "neighbors", vault_dir: Path = None, limit: int = 10) -> str:
    """Queries the Graphify 3D Knowledge Graph (nodes, edges, communities) directly via MCP."""
    if vault_dir is None:
        vault_dir = get_default_vault_dir()

    data = get_cached_graph(vault_dir)
    if not data:
        return "Knowledge Graph (graph.json) not found in vault. Run 'agent-vault build' first."

    nodes = data.get("nodes", [])
    links = data.get("links") or data.get("edges") or []
    q_lower = query.strip().lower()
    mode_clean = mode.strip().lower()

    if mode_clean in ("stats", "summary"):
        in_degree = Counter()
        for link in links:
            in_degree[link.get("target")] += 1
            in_degree[link.get("source")] += 1
        top_hubs = in_degree.most_common(10)

        node_map = {n["id"]: n.get("label", n["id"]) for n in nodes}
        out = [
            "# Agent-Vault Knowledge Graph Summary",
            f"- **Total Nodes:** {len(nodes):,}",
            f"- **Total Links (Edges):** {len(links):,}",
            "",
            "### Top Connected Hub Nodes (God Nodes)",
        ]
        for nid, count in top_hubs:
            lbl = node_map.get(nid, nid)
            out.append(f"- `{lbl}`: {count} connections")
        return "\n".join(out)

    if mode_clean in ("communities", "clusters"):
        comm_map = {}
        for n in nodes:
            c_name = n.get("community_name") or f"Community {n.get('community', 0)}"
            if q_lower in c_name.lower() or q_lower in n.get("label", "").lower():
                comm_map.setdefault(c_name, []).append(n.get("label", n["id"]))

        if not comm_map:
            return f"No communities found matching: '{query}'"

        out = [f"# Knowledge Graph Communities Matching `{query}`\n"]
        for c_name, members in list(comm_map.items())[:limit]:
            out.append(f"### {c_name} ({len(members)} nodes)")
            for m in members[:8]:
                out.append(f"- {m}")
            if len(members) > 8:
                out.append(f"- *...and {len(members)-8} more*")
            out.append("")
        return "\n".join(out)

    # Default: "neighbors"
    matched_nodes = []
    for n in nodes:
        nid = n.get("id", "").lower()
        lbl = n.get("label", "").lower()
        src = str(n.get("source_file", "")).lower()
        if q_lower in nid or q_lower in lbl or q_lower in src:
            matched_nodes.append(n)

    if not matched_nodes:
        return f"No graph nodes found matching: '{query}'. Try searching by file name, concept, or conversation title."

    node_labels = {n["id"]: n.get("label", n["id"]) for n in nodes}
    out = [f"# Graph Connections for `{query}` ({len(matched_nodes)} nodes matched)\n"]
    for n in matched_nodes[:limit]:
        nid = n["id"]
        lbl = n.get("label", nid)
        ftype = n.get("file_type", "node")
        comm = n.get("community_name", "")
        out.append(f"### [{ftype.upper()}] {lbl} ({comm})")

        connected = []
        for l in links:
            if l.get("source") == nid:
                target_lbl = node_labels.get(l.get("target"), l.get("target"))
                connected.append(f"--[{l.get('relation', 'connected_to')}]--> `{target_lbl}`")
            elif l.get("target") == nid:
                src_lbl = node_labels.get(l.get("source"), l.get("source"))
                connected.append(f"<--[{l.get('relation', 'connected_to')}]-- `{src_lbl}`")

        if connected:
            for edge_str in connected[:10]:
                out.append(f"- {edge_str}")
            if len(connected) > 10:
                out.append(f"- *...and {len(connected) - 10} more connections*")
        else:
            out.append("- *No direct connections in graph.*")
        out.append("")

    return "\n".join(out)


def create_mcp_server():
    """Initializes and configures the FastMCP server with annotated tools."""
    FastMCP = None
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError:
        try:
            from fastmcp import FastMCP
        except ImportError:
            pass

    if FastMCP is None:
        return None

    mcp = FastMCP("agent-vault")

    @mcp.tool(annotations=READ_ONLY_TOOL_ANNOTATIONS)
    def search_past_solutions(query: str, limit: int = 5) -> str:
        """Search your past engineering conversations and agent solutions by keyword, concept, or topic."""
        res = search_vault(query, limit=limit)
        if not res:
            return f"No past sessions found matching: '{query}'"
        out = []
        for r in res:
            out.append(f"### [{r['date'][:10]}] {r['title']}\nID: `{r['conversation_id']}`\nSnippet: {r['snippet']}\nPath: {r['file_path']}\n")
        return "\n---\n".join(out)

    @mcp.tool(annotations=READ_ONLY_TOOL_ANNOTATIONS)
    def get_past_solution_details(conversation_id: str, section: str = "summary") -> str:
        """Retrieve solutions for a past conversation ID. Use section='summary' (default, token-efficient), 'full' (unabridged transcript), 'files', 'commits', or 'turn_N'."""
        vault_dir = get_default_vault_dir()
        clean_id = conversation_id.replace("conv_", "").strip().lower()
        fpath = vault_dir / f"conv_{clean_id}.md"
        if not fpath.exists():
            matches = [f for f in vault_dir.glob("conv_*.md") if clean_id in f.stem.lower()]
            if matches:
                fpath = matches[0]
            else:
                return f"Conversation '{conversation_id}' not found in vault."
        content = fpath.read_text(encoding="utf-8", errors="ignore")
        return extract_card_section(content, section=section)

    @mcp.tool(annotations=READ_ONLY_TOOL_ANNOTATIONS)
    def get_file_past_context(file_path: str, limit: int = 5) -> str:
        """AI Git Blame: Find past agent conversations and git commits that modified or referenced a specific file."""
        return find_file_context(file_path, limit=limit)

    @mcp.tool(annotations=READ_ONLY_TOOL_ANNOTATIONS)
    def search_past_commits(query: str, limit: int = 5) -> str:
        """Search specifically through Git commit messages and terminal commands executed across past agent sessions."""
        return find_commits(query, limit=limit)

    @mcp.tool(annotations=READ_ONLY_TOOL_ANNOTATIONS)
    def search_past_artifacts(query: str, limit: int = 5) -> str:
        """Search specifically through generated media, images, diagrams, mockups, and artifacts across past sessions."""
        return find_artifacts(query, limit=limit)

    @mcp.tool(annotations=READ_ONLY_TOOL_ANNOTATIONS)
    def vault_lookup(query: str, limit: int = 3) -> str:
        """Unified one-stop lookup across solutions, commits, files, and artifacts in a single call to eliminate agent query fatigue."""
        return run_vault_lookup(query, limit=limit)

    @mcp.tool(annotations=READ_ONLY_TOOL_ANNOTATIONS)
    def query_knowledge_graph(query: str, mode: str = "neighbors", limit: int = 10) -> str:
        """Query the Graphify 3D Knowledge Graph. Modes: 'neighbors' (connected nodes/edges), 'communities' (cluster members), 'stats' (top hubs and metrics)."""
        return query_graph(query, mode=mode, limit=limit)

    return mcp


import sys

def run_mcp_server():
    """Runs standard input/output MCP server for AI agents."""
    mcp = create_mcp_server()

    if mcp is None:
        sys.stderr.write(
            "Error: MCP Python SDK (v1.x) is not installed.\n"
            "Install with: pip install 'agent-vault[mcp]' or pip install 'mcp>=1.0.0,<2.0.0'\n"
        )
        sys.stderr.flush()
        sys.exit(1)

    try:
        mcp.run()
    except Exception as e:
        sys.stderr.write(f"MCP server runtime error: {e}\n")
        sys.stderr.flush()
        sys.exit(1)
