import json
import re
from pathlib import Path
from typing import List, Dict, Any, Optional

from agent_vault.extractors.base import BaseExtractor, redact_secrets
from agent_vault.extractors.antigravity import is_valid_artifact_path, get_file_type_badge, normalize_path

def discover_claude_code_sessions() -> List[tuple[str, Path]]:
    """Discovers Claude Code session transcripts stored in ~/.claude/projects/."""
    claude_home = Path.home() / ".claude" / "projects"
    if not claude_home.exists():
        return []

    results = []
    for project_dir in claude_home.iterdir():
        if project_dir.is_dir() and not project_dir.name.startswith('.'):
            # Each project directory has session jsonl files (e.g. <uuid>.jsonl)
            for fpath in project_dir.glob("*.jsonl"):
                if fpath.is_file() and fpath.stat().st_size > 100:
                    results.append(("claude-code", fpath))
    return results

class ClaudeCodeExtractor(BaseExtractor):
    """Extractor for Anthropic Claude Code CLI session transcripts."""

    def name(self) -> str:
        return "claude-code"

    def discover_sessions(self) -> List[tuple[str, Path]]:
        return discover_claude_code_sessions()

    def parse_session(self, session_path: Path) -> Optional[Dict[str, Any]]:
        """Parses a Claude Code .jsonl session log into normalized turns."""
        if not session_path.exists():
            return None

        turns = []
        current_turn = None
        all_files_touched = set()
        all_commands_run = set()
        all_artifacts = set()
        convo_title = None

        try:
            with open(session_path, 'r', encoding='utf-8', errors='ignore') as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except Exception:
                        continue

                    entry_type = entry.get('type')
                    timestamp = entry.get('timestamp', '')
                    msg = entry.get('message', {})
                    if not isinstance(msg, dict):
                        continue

                    content = msg.get('content')

                    if entry_type == 'user':
                        user_text = ""
                        if isinstance(content, str):
                            user_text = content
                        elif isinstance(content, list):
                            text_parts = []
                            for block in content:
                                if isinstance(block, dict) and block.get('type') == 'text':
                                    t = block.get('text', '')
                                    if not t.startswith('<ide_opened_file>') and not t.startswith('<command_output>'):
                                        text_parts.append(t)
                            user_text = "\n".join(text_parts)

                        user_text = redact_secrets(user_text.strip())
                        if not user_text or user_text.startswith('[Message]') or len(user_text) < 3:
                            continue

                        if not convo_title:
                            first_line = user_text.split('\n')[0].strip()
                            first_line = re.sub(r'^[#*\-`\s]+', '', first_line)
                            convo_title = first_line[:100]

                        if current_turn:
                            turns.append(current_turn)

                        current_turn = {
                            'timestamp': timestamp,
                            'prompt': user_text,
                            'responses': [],
                            'files': set(),
                            'commands': set()
                        }

                    elif entry_type == 'assistant' and current_turn:
                        resp_texts = []
                        if isinstance(content, str):
                            resp_texts.append(content)
                        elif isinstance(content, list):
                            for block in content:
                                if not isinstance(block, dict):
                                    continue
                                b_type = block.get('type')
                                if b_type == 'text':
                                    t = block.get('text', '').strip()
                                    if t:
                                        resp_texts.append(t)
                                elif b_type == 'tool_use':
                                    tool_name = block.get('name', '')
                                    inp = block.get('input', {})
                                    if not isinstance(inp, dict):
                                        continue

                                    # File operations (FileEdit, FileRead, Write, etc.)
                                    for key in ('file_path', 'path', 'target', 'filePath'):
                                        if key in inp:
                                            val = str(inp[key]).strip('\"\'')
                                            if val and len(val) < 250:
                                                all_files_touched.add(val)
                                                if is_valid_artifact_path(val):
                                                    all_artifacts.add(val)

                                    # Shell commands (Bash)
                                    if tool_name in ('Bash', 'execute_command', 'run_command'):
                                        cmd = str(inp.get('command') or inp.get('CommandLine') or '').strip()
                                        if cmd and len(cmd) < 200:
                                            all_commands_run.add(redact_secrets(cmd))

                        if resp_texts:
                            clean_resp = redact_secrets("\n\n".join(resp_texts))
                            current_turn['responses'].append(clean_resp)

            if current_turn:
                turns.append(current_turn)

        except Exception:
            return None

        if not turns:
            return None

        return {
            'title': convo_title or 'Claude Code Session',
            'turns': turns,
            'all_files': sorted(list(all_files_touched)),
            'all_commands': sorted(list(all_commands_run)),
            'all_artifacts': sorted(list(all_artifacts))
        }

    def render_markdown(self, conv_id: str, source_label: str, data: Dict[str, Any]) -> str:
        title = data['title']
        first_ts = data['turns'][0]['timestamp'] if data['turns'] else 'Unknown'

        md_lines = [
            f"# {title}",
            "",
            f"- **Conversation ID:** `{conv_id}`",
            f"- **Source:** `{source_label}`",
            f"- **Date:** {first_ts}",
        ]

        if data.get('all_artifacts'):
            md_lines.append("\n### Generated Media & Artifacts")
            for art in data['all_artifacts']:
                norm_art = normalize_path(art)
                badge = get_file_type_badge(norm_art)
                md_lines.append(f"- `{badge}` `{norm_art}`")

        if data['all_files']:
            md_lines.append("\n### Key Files & Modules Referenced")
            for f in data['all_files']:
                norm_f = normalize_path(f)
                md_lines.append(f"- `{norm_f}`")

        if data['all_commands']:
            md_lines.append("\n### Key Commands Executed")
            for c in data['all_commands']:
                md_lines.append(f"- `{c}`")

        md_lines.append("\n---\n")

        for i, turn in enumerate(data['turns'], 1):
            md_lines.append(f"## Turn {i} ({turn['timestamp']})")
            md_lines.append("\n### User Request")
            md_lines.append(turn['prompt'])

            md_lines.append("\n### Solution & Analysis")
            resp_text = "\n\n".join(turn['responses']) if turn['responses'] else "*No textual response recorded.*"
            md_lines.append(resp_text)
            md_lines.append("\n---\n")

        return "\n".join(md_lines)
