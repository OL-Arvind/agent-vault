import re
import sqlite3
import math
from pathlib import Path
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

from agent_vault.config import get_default_vault_dir

# Process-local connection cache
_DB_CONN: Optional[sqlite3.Connection] = None
_DB_PATH: Optional[Path] = None

DEVELOPER_SHORT_TOKENS = {
    "go", "c", "c#", "c++", "ts", "js", "py", "rs", "rb", "db", "s3",
    "ui", "ux", "ai", "ml", "ip", "os", "pr", "id", "ci", "cd", "io",
    "sh", "vm", "k8", "k8s"
}

ENGLISH_STOPWORDS = {
    "an", "at", "by", "do", "in", "is", "it", "my", "no", "of", "on",
    "or", "so", "to", "up", "we", "the", "and", "for", "with", "this", "that"
}

def get_db_path(vault_dir: Optional[Path] = None) -> Path:
    if vault_dir is None:
        vault_dir = get_default_vault_dir()
    return vault_dir / "vault.db"

def get_db_connection(vault_dir: Optional[Path] = None) -> sqlite3.Connection:
    global _DB_CONN, _DB_PATH
    db_file = get_db_path(vault_dir)
    if _DB_CONN is not None and _DB_PATH == db_file:
        try:
            _DB_CONN.execute("SELECT 1")
            return _DB_CONN
        except Exception:
            _DB_CONN = None

    db_file.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_file), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    init_db(conn)
    _DB_CONN = conn
    _DB_PATH = db_file
    return conn

def init_db(conn: sqlite3.Connection) -> None:
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                date TEXT NOT NULL,
                timestamp REAL,
                source TEXT,
                file_name TEXT,
                files TEXT,
                commands TEXT,
                artifacts TEXT,
                t1_prompt TEXT,
                solution_snippet TEXT,
                updated_at REAL
            );
        """)
        # FTS5 Virtual Table for full-text search with Porter stemming
        conn.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS vault_fts USING fts5(
                id UNINDEXED,
                title,
                files,
                commands,
                artifacts,
                body,
                tokenize = 'porter unicode61'
            );
        """)

def parse_card_for_db(fpath: Path) -> Optional[Dict[str, Any]]:
    try:
        content = fpath.read_text(encoding="utf-8", errors="ignore")
        mtime = fpath.stat().st_mtime

        title_match = re.search(r'^#\s+(.+)$', content, re.MULTILINE)
        title = title_match.group(1).strip() if title_match else fpath.stem

        date_match = re.search(r'\*\*Date:\*\*\s*(.+)$', content, re.MULTILINE)
        date_val = date_match.group(1).strip() if date_match else "Unknown"

        # Compute UTC epoch timestamp
        ts = 0.0
        try:
            clean_iso = date_val.replace('Z', '+00:00')
            dt = datetime.fromisoformat(clean_iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            ts = dt.timestamp()
        except Exception:
            m = re.search(r'(\d{4})-(\d{2})-(\d{2})', date_val)
            if m:
                try:
                    dt = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=timezone.utc)
                    ts = dt.timestamp()
                except Exception:
                    pass

        source_match = re.search(r'\*\*Source:\*\*\s*`([^`]+)`', content)
        source = source_match.group(1).strip() if source_match else "antigravity"

        files_match = re.search(r'### Key Files & Modules Referenced\n(.*?)(?=\n###|\n---|\n##)', content, re.DOTALL)
        files_text = files_match.group(1).strip() if files_match else ""

        commands_match = re.search(r'### Key Commands Executed\n(.*?)(?=\n###|\n---|\n##)', content, re.DOTALL)
        commands_text = commands_match.group(1).strip() if commands_match else ""

        artifacts_match = re.search(r'### Generated Media & Artifacts\n(.*?)(?=\n###|\n---|\n##)', content, re.DOTALL)
        artifacts_text = artifacts_match.group(1).strip() if artifacts_match else ""

        t1_match = re.search(r'## Turn 1\s*\([^)]*\)\s*\n### User Request\n(.*?)(?=\n### Solution|\n## Turn|\n---|\Z)', content, re.DOTALL)
        t1_prompt = t1_match.group(1).strip() if t1_match else ""

        turns = list(re.finditer(r'### Solution & Analysis\n(.*?)(?=\n---|\n## Turn|\Z)', content, re.DOTALL))
        final_sol = turns[-1].group(1).strip()[:1000] if turns else ""

        conv_id = fpath.stem.replace("conv_", "")
        return {
            "id": conv_id,
            "title": title,
            "date": date_val,
            "timestamp": ts,
            "source": source,
            "file_name": fpath.name,
            "files": files_text,
            "commands": commands_text,
            "artifacts": artifacts_text,
            "t1_prompt": t1_prompt,
            "solution_snippet": final_sol,
            "body": content,
            "updated_at": mtime
        }
    except Exception:
        return None

def sync_vault_to_db(vault_dir: Optional[Path] = None, force: bool = False) -> int:
    """Syncs markdown dev cards to SQLite FTS5 database incrementally."""
    if vault_dir is None:
        vault_dir = get_default_vault_dir()
    conn = get_db_connection(vault_dir)

    existing_mtimes = {}
    if not force:
        for row in conn.execute("SELECT id, updated_at FROM conversations;"):
            existing_mtimes[row["id"]] = row["updated_at"]

    cards_to_sync = []
    seen_ids = set()

    for fpath in vault_dir.glob("conv_*.md"):
        conv_id = fpath.stem.replace("conv_", "")
        seen_ids.add(conv_id)
        mtime = fpath.stat().st_mtime
        if not force and conv_id in existing_mtimes and existing_mtimes[conv_id] >= mtime:
            continue
        parsed = parse_card_for_db(fpath)
        if parsed:
            cards_to_sync.append(parsed)

    if not cards_to_sync and not force:
        return 0

    with conn:
        for card in cards_to_sync:
            # Delete old FTS row if exists
            conn.execute("DELETE FROM vault_fts WHERE id = ?;", (card["id"],))
            conn.execute("""
                INSERT OR REPLACE INTO conversations(
                    id, title, date, timestamp, source, file_name, files, commands, artifacts, t1_prompt, solution_snippet, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, (
                card["id"], card["title"], card["date"], card["timestamp"], card["source"], card["file_name"],
                card["files"], card["commands"], card["artifacts"], card["t1_prompt"], card["solution_snippet"], card["updated_at"]
            ))
            conn.execute("""
                INSERT INTO vault_fts(id, title, files, commands, artifacts, body)
                VALUES (?, ?, ?, ?, ?, ?);
            """, (
                card["id"], card["title"], card["files"], card["commands"], card["artifacts"], card["body"]
            ))

        # Cleanup deleted files
        if existing_mtimes:
            deleted_ids = set(existing_mtimes.keys()) - seen_ids
            for did in deleted_ids:
                conn.execute("DELETE FROM conversations WHERE id = ?;", (did,))
                conn.execute("DELETE FROM vault_fts WHERE id = ?;", (did,))

    return len(cards_to_sync)

def build_fts_query(query: str) -> str:
    """Transforms raw user queries into safe, developer-aware SQLite FTS5 match expressions."""
    raw_tokens = [t.lower().strip(",.;:!?()[]{}'\"") for t in query.split()]
    tokens = []
    for t in raw_tokens:
        if not t:
            continue
        if len(t) > 2 and t not in ENGLISH_STOPWORDS:
            tokens.append(t)
        elif t in DEVELOPER_SHORT_TOKENS:
            tokens.append(t)

    if not tokens:
        tokens = [query.lower().strip()]

    # Wrap each token in double quotes to prevent FTS5 syntax breakages (e.g. hyphens or colons)
    safe_terms = []
    for tok in tokens:
        cleaned = tok.replace('"', '')
        if cleaned:
            safe_terms.append(f'"{cleaned}"')

    return " OR ".join(safe_terms) if safe_terms else '""'

def search_vault_fts(query: str, vault_dir: Optional[Path] = None, limit: int = 5, recency_boost: bool = True) -> List[Dict[str, Any]]:
    """Sub-millisecond full-text search across dev cards using SQLite FTS5 with native BM25 & recency weighting."""
    if vault_dir is None:
        vault_dir = get_default_vault_dir()

    db_path = get_db_path(vault_dir)
    needs_sync = not db_path.exists()
    if not needs_sync:
        try:
            db_mtime = db_path.stat().st_mtime
            for card in vault_dir.glob("conv_*.md"):
                if card.stat().st_mtime > db_mtime:
                    needs_sync = True
                    break
        except Exception:
            needs_sync = True

    if needs_sync:
        sync_vault_to_db(vault_dir)

    conn = get_db_connection(vault_dir)
    fts_match = build_fts_query(query)
    if not fts_match or fts_match == '""':
        return []

    # Columns: id (0), title (1), files (2), commands (3), artifacts (4), body (5)
    # Weights: id=0.0, title=10.0, files=5.0, commands=5.0, artifacts=5.0, body=1.0
    sql = """
        SELECT
            c.id, c.title, c.date, c.timestamp, c.file_name, c.solution_snippet,
            bm25(vault_fts, 0.0, 10.0, 5.0, 5.0, 5.0, 1.0) AS bm25_rank,
            snippet(vault_fts, 5, '', '', '...', 25) AS excerpt
        FROM vault_fts
        JOIN conversations c ON c.id = vault_fts.id
        WHERE vault_fts MATCH ?
        ORDER BY bm25_rank ASC
        LIMIT ?;
    """

    results = []
    now_ts = datetime.now(timezone.utc).timestamp()

    try:
        rows = conn.execute(sql, (fts_match, limit * 3)).fetchall()
    except Exception:
        # Fallback if FTS index corrupt/outdated
        sync_vault_to_db(vault_dir, force=True)
        try:
            rows = conn.execute(sql, (fts_match, limit * 3)).fetchall()
        except Exception:
            return []

    for row in rows:
        # In FTS5, bm25 rank is negative where more negative is better match
        base_score = abs(float(row["bm25_rank"])) * 100.0

        final_score = base_score
        if recency_boost and row["timestamp"] and row["timestamp"] > 0:
            delta_days = max(0.0, (now_ts - row["timestamp"]) / 86400.0)
            decay = math.exp(-0.0231 * delta_days)
            bonus = 0.8 if delta_days <= 2.0 else (0.35 if delta_days <= 7.0 else 0.0)
            mult = (0.35 + 0.65 * decay) + bonus
            final_score = base_score * mult

        score_val = round(final_score, 2)
        if score_val == 0.0 and final_score > 0.0:
            score_val = round(final_score, 6)

        base_val = round(base_score, 2)
        if base_val == 0.0 and base_score > 0.0:
            base_val = round(base_score, 6)

        snippet_text = row["excerpt"] or row["solution_snippet"] or "Session discussion"
        snippet_clean = snippet_text.replace('\n', ' ').strip()

        card_path = vault_dir / row["file_name"]
        results.append({
            "conversation_id": row["id"],
            "title": row["title"],
            "date": row["date"],
            "score": score_val,
            "base_score": base_val,
            "snippet": f"...{snippet_clean}...",
            "file_path": str(card_path.resolve())
        })

    results.sort(key=lambda x: x["score"], reverse=True)
    return results[:limit]

def find_file_context_fts(file_path: str, vault_dir: Optional[Path] = None, limit: int = 5) -> str:
    """Finds past conversations that referenced or modified a file using SQLite FTS5."""
    if vault_dir is None:
        vault_dir = get_default_vault_dir()

    conn = get_db_connection(vault_dir)
    clean_path = file_path.replace('\\', '/').strip('\"\'').lower()
    file_name = Path(clean_path).name.lower()
    is_bare = ('/' not in clean_path)

    # Search in files or body
    sql = """
        SELECT id, title, date, files, commands, t1_prompt
        FROM conversations
        WHERE lower(files) LIKE ? OR lower(commands) LIKE ? OR lower(t1_prompt) LIKE ?
        ORDER BY date DESC
        LIMIT 50;
    """
    pattern = f"%{file_name}%"
    rows = conn.execute(sql, (pattern, pattern, pattern)).fetchall()

    matches = []
    for row in rows:
        files_low = (row["files"] or "").lower()
        cmds_low = (row["commands"] or "").lower()

        score = 0
        if clean_path in files_low:
            score += 25
        elif is_bare and file_name in files_low:
            score += 10
        elif file_name in files_low:
            score += 2

        if clean_path in cmds_low:
            score += 15
        elif is_bare and file_name in cmds_low:
            score += 5

        if score <= 0:
            continue

        commits = []
        if row["commands"]:
            for line in row["commands"].splitlines():
                if "commit" in line.lower() or file_name in line.lower():
                    commits.append(line.strip('- `').strip('`'))

        prompt_snip = (row["t1_prompt"] or "Session discussion")[:200]
        matches.append({
            "date": row["date"],
            "id": row["id"],
            "title": row["title"],
            "prompt": prompt_snip,
            "commits": commits[:3],
            "score": score
        })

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

def find_commits_fts(query: str, vault_dir: Optional[Path] = None, limit: int = 5) -> str:
    """Searches Git commit messages executed by agents using SQLite FTS5."""
    if vault_dir is None:
        vault_dir = get_default_vault_dir()

    conn = get_db_connection(vault_dir)
    fts_expr = build_fts_query(query)
    tokens = [t.lower().strip(",.;:!?()[]{}'\"") for t in query.split()]

    sql = """
        SELECT c.id, c.title, c.date, c.commands
        FROM vault_fts
        JOIN conversations c ON c.id = vault_fts.id
        WHERE vault_fts MATCH ?
        ORDER BY c.date DESC
        LIMIT 30;
    """

    matches = []
    try:
        rows = conn.execute(sql, (f"commands: ({fts_expr})",)).fetchall()
    except Exception:
        rows = conn.execute("SELECT id, title, date, commands FROM conversations WHERE commands != '' ORDER BY date DESC LIMIT 50;").fetchall()

    for row in rows:
        cmds = row["commands"] or ""
        matching_commits = []
        for line in cmds.splitlines():
            cleaned = line.strip('- `').strip('`')
            if any(tok in cleaned.lower() for tok in tokens):
                matching_commits.append(cleaned)
        if matching_commits:
            matches.append({
                "date": row["date"],
                "id": row["id"],
                "title": row["title"],
                "commits": matching_commits
            })

    if not matches:
        return f"No past commits found matching: '{query}'"

    out = [f"## Past Git Commits Matching `{query}`\n"]
    for m in matches[:limit]:
        out.append(f"### [{m['date'][:10]}] {m['title']} (`{m['id'][:8]}`)")
        for c in m["commits"]:
            out.append(f"- `{c}`")
        out.append("")

    return "\n".join(out)

def find_artifacts_fts(query: str, vault_dir: Optional[Path] = None, limit: int = 5) -> str:
    """Searches media, diagrams, and artifacts using SQLite FTS5."""
    if vault_dir is None:
        vault_dir = get_default_vault_dir()

    conn = get_db_connection(vault_dir)
    fts_expr = build_fts_query(query)
    tokens = [t.lower().strip(",.;:!?()[]{}'\"") for t in query.split()]

    sql = """
        SELECT c.id, c.title, c.date, c.artifacts
        FROM vault_fts
        JOIN conversations c ON c.id = vault_fts.id
        WHERE vault_fts MATCH ?
        ORDER BY c.date DESC
        LIMIT 30;
    """

    matches = []
    try:
        rows = conn.execute(sql, (f"artifacts: ({fts_expr}) OR title: ({fts_expr})",)).fetchall()
    except Exception:
        rows = conn.execute("SELECT id, title, date, artifacts FROM conversations WHERE artifacts != '' ORDER BY date DESC LIMIT 50;").fetchall()

    for row in rows:
        arts = row["artifacts"] or ""
        matching_arts = []
        for line in arts.splitlines():
            cleaned = line.strip('- `').strip('`')
            if any(tok in cleaned.lower() for tok in tokens) or (any(tok in row["title"].lower() for tok in tokens) and any(ext in cleaned.lower() for ext in ('.png', '.jpg', '.webp', '.svg', '.pdf'))):
                matching_arts.append(cleaned)
        if matching_arts:
            matches.append({
                "date": row["date"],
                "id": row["id"],
                "title": row["title"],
                "artifacts": matching_arts
            })

    if not matches:
        return f"No past media or artifacts found matching: '{query}'"

    out = [f"## Past Media & Artifacts Matching `{query}`\n"]
    for m in matches[:limit]:
        out.append(f"### [{m['date'][:10]}] {m['title']} (`{m['id'][:8]}`)")
        for a in m["artifacts"]:
            out.append(f"- {a}")
        out.append("")

    return "\n".join(out)

def run_vault_lookup_fts(query: str, vault_dir: Optional[Path] = None, limit: int = 3) -> str:
    """Sub-millisecond unified lookup across solutions, commits, and artifacts powered by SQLite FTS5."""
    if vault_dir is None:
        vault_dir = get_default_vault_dir()

    solutions = search_vault_fts(query, vault_dir=vault_dir, limit=limit, recency_boost=True)
    commits_text = find_commits_fts(query, vault_dir=vault_dir, limit=limit)
    artifacts_text = find_artifacts_fts(query, vault_dir=vault_dir, limit=limit)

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
