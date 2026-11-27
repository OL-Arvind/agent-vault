# ⚡ Agent-Vault

> **Turn your local AI coding agent sessions into an interactive Knowledge Graph and searchable Second Brain.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![CI](https://github.com/OL-Arvind/agent-vault/actions/workflows/ci.yml/badge.svg)](https://github.com/OL-Arvind/agent-vault/actions/workflows/ci.yml)
[![Search: SQLite FTS5](https://img.shields.io/badge/search-SQLite%20FTS5-brightgreen.svg)]()
[![Supports: Antigravity & Claude Code](https://img.shields.io/badge/agents-Antigravity%20%7C%20Claude%20Code-purple.svg)]()
[![Platform: Win | macOS | Linux](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)]()
[![M8ven Score](https://m8ven.ai/badge/mcp/ol-arvind-agent-vault-1761lj?v=4d4f72f612c976be4c50c81c6ab240ba)](https://m8ven.ai/mcp/ol-arvind-agent-vault-1761lj?s=readme)

---

## 📖 Table of Contents
- [The Problem](#-the-problem)
- [The Solution](#-the-solution)
- [Real-World Use Cases (Known & Potential)](#-real-world-use-cases-known--potential)
- [System & Device Prerequisites](#-system--device-prerequisites)
- [Installation](#-installation)
- [Quickstart Guide](#-quickstart-guide)
- [CLI Command Reference](#-cli-command-reference)
- [Connecting to AI Agents (MCP)](#-connecting-to-ai-agents-mcp)
- [Privacy & Data Integrity Guarantees](#-privacy--data-integrity-guarantees)
- [Troubleshooting & FAQ](#-troubleshooting--faq)
- [Roadmap](#-roadmap)
- [Contributing](#-contributing)
- [License](#-license)

---

## 🛑 The Problem

Developers pair with AI coding agents every single day. Over weeks and months of development, your agents solve hundreds of obscure compiler errors, craft complex database queries, and design modular architectures.

**The catch:** That valuable engineering knowledge is trapped in ephemeral chat tabs or buried inside gigabytes of raw, escaped JSON log files (`~/.gemini/antigravity`, `~/.cursor`, etc.). Month after month, you end up re-explaining the exact same bugs, conventions, and database schemas to your agents from scratch.

---

## 💡 The Solution

**Agent-Vault** is an open-source, local-first CLI and MCP server that:
1. **Safely Scans:** Discovers and reads your local agent sessions in strictly read-only mode (supports Google Antigravity & Claude Code; never modifies or deletes original chat logs).
2. **Redacts Secrets:** Automatically scrubs API keys, tokens, and credentials (OpenAI, Google, GitHub, AWS, Bearer, private RSA keys) before indexing.
3. **Normalizes:** Strips terminal noise, compiler dumps, and JSON escapes into clean, structured **Markdown Dev Cards**.
4. **SQLite FTS5 Search Engine:** Builds a high-speed Porter-stemmed virtual table index (`vault.db`) delivering sub-millisecond keyword and file search.
5. **GraphRAG & Community Detection:** Discovers relationships across all your projects and compiles an interactive 2D/3D knowledge graph via Graphify.
6. **Connects Back to Agents:** Exposes a native Model Context Protocol (MCP) server so your agents can automatically recall past solutions when you're coding.

```
                       ┌─────────────────────────┐
                       │  Raw Agent Session Logs │
                       │ (Antigravity / Claude)  │
                       └────────────┬────────────┘
                                    │ (Read-Only)
                                    ▼
                       ┌─────────────────────────┐
                       │  Extractor & Redactor   │
                       │ (Secret Masking sk-, etc│
                       └────────────┬────────────┘
                                    │
                                    ▼
                ┌───────────────────────────────────────────┐
                │    Clean Markdown Dev Cards & Index       │
                │   (Problem -> Solution -> Files Touched)  │
                └───────┬───────────────────┬───────────────┘
                        │                   │
                        ▼                   ▼
         ┌─────────────────────────┐ ┌─────────────────────┐
         │ SQLite FTS5 Index Engine│ │ Interactive 3D/2D   │
         │ (vault.db - Sub-ms FTS) │ │ Knowledge Graph     │
         └──────────────┬──────────┘ └─────────────────────┘
                        │
                        ▼
         ┌─────────────────────────┐
         │    Local MCP Server     │
         │ (Antigravity/Cursor/    │
         │  Claude Integration)    │
         └─────────────────────────┘
```

---

## 🎯 Real-World Use Cases

Agent-Vault bridges the gap between raw, ephemeral coding agent logs and long-term engineering memory. Below are core developer problems solved by Agent-Vault alongside emerging workflows enabled by its architecture:

### 🛡️ Core Developer Use Cases

#### 1. The "Git-Forgot" Asset & Media Rescue
* **The Failure Mode:** An AI coding agent generates approved brand imagery, diagrams, or mockups in its scratch space and edits code to reference them, but forgets to run `git add` on the binary files before committing. In a later session, another agent cleans up the code references. The images exist nowhere in `git log`, `git checkout`, or commit history.
* **How Agent-Vault Solves It:** Calling `agent-vault artifacts <keyword>` or the MCP tool `search_past_artifacts` scans all historical session folders and tool outputs, pinpointing the exact session ID and disk path (`~/.gemini/antigravity/brain/<id>/...`) in under a second. You recover the approved assets without expensive regeneration or re-approval cycles.

#### 2. "AI Git Blame": Discovering *Why* Code Was Written
* **The Failure Mode:** Standard `git blame` tells you *who* touched a line and *when*, but commit messages like `"fix: update regex filter"` or `"refactor auth"` never capture the edge cases, compiler crashes, or user prompts that drove that architectural choice.
* **How Agent-Vault Solves It:** With `get_file_past_context("src/extractors/schedule_iii.py")`, the agent pulls up the original user prompt, test failure logs, and architectural debate that led to that exact code change. Future agents understand the constraints and avoid breaking subtle edge cases.

#### 3. Defeating Cross-Session "Agent Amnesia"
* **The Failure Mode:** When you transition to a fresh chat tab (e.g., advancing from *Phase 1: Backend* to *Phase 2: UI*), the new agent has zero memory of earlier sessions. It often reverts design systems, introduces conflicting database types, or undoes deliberate styling choices.
* **How Agent-Vault Solves It:** At Turn 1, the new agent calls `vault_lookup` or `search_past_solutions`. It instantly absorbs previous database schemas, styling tokens, and rejected approaches with zero token burn and zero manual copy-pasting.

#### 4. Instant Zero-Cost Compiler & Bug Re-Lookup
* **The Failure Mode:** Spending 45 minutes re-debugging the exact same Docker port mapping bug, PostgreSQL connection pool exhaustion, or Next.js hydration mismatch that was already diagnosed and fixed three weeks ago in another project.
* **How Agent-Vault Solves It:** Running `agent-vault search "postgres connection pool leak"` returns the exact code diff, configuration snippet, and files modified across all your past sessions in sub-5ms offline.

#### 5. Multi-Agent Baton Passing & State Synchronization
* **The Failure Mode:** When chaining specialized agents (e.g., an architect agent creating data contracts, followed by an API agent, followed by a frontend engineer), passing intermediate state usually bloats prompts or requires manual human coordination.
* **How Agent-Vault Solves It:** Agents query the shared local Knowledge Graph (`query_knowledge_graph(mode="neighbors")`) to inspect what models, endpoints, or mockups sibling agents just created.

---

### 🚀 Potential & Emerging Frontiers (What You Can Build)

#### 1. Team-Wide Distributed Agent Brain (Vault Sync)
* **The Concept:** Sync normalized Markdown dev cards across an engineering team via a private git repository or S3 bucket.
* **The Impact:** When Engineer A’s agent discovers a workaround for an obscure internal SDK limitation or enterprise SSO edge case, Engineer B’s agent can immediately recall that solution when prompted in their own IDE.

#### 2. Automated "PR Storyteller" & Architecture Decision Records (ADR)
* **The Concept:** A CLI tool or GitHub Action that reads the agent session cards associated with a branch's commits.
* **The Impact:** Automatically generates rich PR descriptions and ADRs that document the *evolution* of the feature: what dead-ends were tried, why specific libraries were rejected, and the full architectural rationale behind the pull request.

#### 3. Local Fine-Tuning & Distillation Dataset Generator
* **The Concept:** Extract thousands of high-scoring problem -> solution pairs from your vault into structured JSONL datasets.
* **The Impact:** Fine-tune local open-source models (such as `Qwen2.5-Coder` or `DeepSeek-Coder`) on your team's real coding conversations, conventions, and problem-solving patterns with zero privacy leaks.

#### 4. Pre-Commit "Anti-Regression" Guardrails
* **The Concept:** A Git pre-commit hook that queries `agent-vault` before allowing a commit:
  ```bash
  agent-vault verify-staged --diff
  ```
* **The Impact:** Checks if an AI agent is deleting or refactoring code that was explicitly added to resolve a documented historical incident or security finding, preventing "vibe coding" regressions.

#### 5. Autonomous Multi-Agent Swarm Memory
* **The Concept:** A shared episodic memory store for multi-agent swarms (coordinators, workers, and verifiers).
* **The Impact:** Agents dynamically check past trajectories before embarking on deep research tasks, preventing redundant web searches, duplicate tool invocations, and circular debugging loops.

---

## 🖥️ System & Device Prerequisites

Before installing Agent-Vault, ensure your system meets the following requirements:

### 1. Operating System
* **Windows:** Windows 10 or Windows 11 (64-bit).
* **macOS:** macOS 12 (Monterey) or later (Apple Silicon M-series or Intel).
* **Linux:** Any modern Linux distribution (Ubuntu 20.04+, Debian 11+, Fedora, Arch, etc.).

### 2. Python Environment
* **Python Version:** **Python 3.10** or higher (Python 3.11 or 3.12 recommended).
* Verify your Python version:
  ```bash
  python --version
  ```

### 3. Graphify CLI (Knowledge Graph & 3D Visualizer Engine)
Agent-Vault uses **Graphify** (`graphifyy`) to detect community clusters, analyze surprising connections, and render the interactive 3D knowledge graph visualizer (`graph.html`):
```bash
# Install Graphify globally via uv (Recommended)
uv tool install graphifyy

# Or install via pip
pip install graphifyy
```

### 4. Package Manager (Recommended)
* **[uv](https://github.com/astral-sh/uv)** (strongly recommended for 10-100x faster execution and automatic venv management):
  ```bash
  # Install uv (Windows)
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

  # Install uv (macOS / Linux)
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```
* Standard `pip` and virtual environments (`venv`) are also fully supported.

### 5. AI Agent Sessions Installed
Agent-Vault requires at least one supported AI agent surface with past conversation history on disk:
* **Google Antigravity:**
  * **Desktop App:** `~/.gemini/antigravity/brain`
  * **CLI Harness:** `~/.gemini/antigravity-cli/brain`
  * **IDE Extension:** `~/.gemini/antigravity-ide/brain`
  *(On Windows, `~` corresponds to `C:\Users\<YourUsername>`)*
* **Claude Code (Anthropic):**
  * **Project Transcripts:** `~/.claude/projects/*/*.jsonl`
* *(Optional)* If your agent sessions are in a non-standard directory, you can set the `ANTIGRAVITY_BRAIN_DIR` environment variable.

### 6. Hardware & Web Browser
* **RAM:** Minimum 2 GB of available RAM.
* **Disk Space:** ~50–100 MB of free storage (vault markdown files and graph artifacts are very compact).
* **Web Browser:** Any modern browser with WebGL enabled (Google Chrome, Microsoft Edge, Brave, Firefox, or Safari) to render the interactive 2D/3D knowledge graph visualizer (`graph.html`).

---

## 📦 Installation

### Option A: Install Globally as a CLI Tool (Recommended)
This makes `agent-vault` available globally in your terminal without needing to activate virtual environments:

```bash
# Install directly from the repository with full MCP support
uv tool install "git+https://github.com/OL-Arvind/agent-vault.git" --with "mcp>=1.0.0,<2.0.0"

# Or install locally after cloning
git clone https://github.com/OL-Arvind/agent-vault.git
cd agent-vault
uv tool install ".[all]" --force
```

### Option B: Run Instantly without Installation
Run any command on-the-fly via `uvx`:
```bash
uvx --from git+https://github.com/OL-Arvind/agent-vault.git agent-vault scan
```

### Option C: Developer / Virtual Environment Install
Clone the repository and set up a local editable environment:
```bash
git clone https://github.com/OL-Arvind/agent-vault.git
cd agent-vault

# 1. Create and install in a local virtual environment (editable mode with all extras)
uv venv
uv pip install -e ".[all]"

# 2. Activate the virtual environment:
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Windows Command Prompt:
.venv\Scripts\activate.bat
# macOS / Linux:
source .venv/bin/activate

# (Alternative) Run without activating by prefixing with 'uv run':
# uv run agent-vault scan
```

### 🔄 Updating to the Latest Version
When you pull new commits from GitHub, ensure the installed package updates:
```bash
git pull origin main

# If you installed globally via 'uv tool install':
uv tool install ".[all]" --force

# If you use a virtual environment (.venv):
uv pip install -e ".[all]"
```

---

## 🚀 Quickstart Guide

> **💡 Note for Virtual Environment Users:** If you used Option C and haven't activated `.venv`, prefix commands with `uv run` (e.g. `uv run agent-vault scan`). If you installed globally via `uv tool install`, you can run `agent-vault` directly anywhere.

### Step 1: Scan Your System
Verify that Agent-Vault detects your agent sessions:
```bash
agent-vault scan
# or: uv run agent-vault scan
```
**Example output:**
```
+--------------------------------------------------------+
| Agent-Vault Discovery                                  |
| Scanning local system for agent session directories... |
+--------------------------------------------------------+
                            Detected Agent Sources                             
+-----------------------------------------------------------------------------+
| Agent / Surface     | Path                                 | Sessions Found |
|---------------------+--------------------------------------+----------------|
| antigravity-desktop | C:\Users\arvin\.gemini\antigravity   |            268 |
| antigravity-cli     | C:\Users\arvin\.gemini\antigravity-cli|             21 |
| antigravity-ide     | C:\Users\arvin\.gemini\antigravity-ide|            326 |
+-----------------------------------------------------------------------------+
[+] Found 615 active agent sessions ready to vault.
```

### Step 2: Build the Vault & Knowledge Graph
Extract all sessions into clean Markdown dev cards and compile the knowledge graph:
```bash
agent-vault build
```
*(Optionally specify a custom folder: `agent-vault build --output ./my-vault`)*

### Step 3: Open the Interactive Graph Visualizer
Open the interactive 2D/3D visualizer in your browser:
```bash
agent-vault view
```

### Step 4: Search Solutions from Your Terminal
Quickly search across past solutions by keyword:
```bash
agent-vault search "postgres connection pool"
```

---

## 🛠️ CLI Command Reference

| Command | Arguments / Flags | Description |
| :--- | :--- | :--- |
| `agent-vault scan` | None | Scans your local machine for agent session directories across Windows, macOS, and Linux. |
| `agent-vault build` | `--output, -o <dir>` | Normalizes raw logs into Markdown cards, builds `INDEX.md`, and compiles knowledge graph via Graphify. |
| `agent-vault view` | `--dir, -d <dir>` | Opens the interactive 3D `graph.html` visualizer in your default browser. |
| `agent-vault search` | `<query> [--limit, -l N]` | Instant offline full-text search across past problems, code diffs, and solutions. |
| `agent-vault show` | `<conv_id> [--open, -o]` | Renders the full unabridged Markdown Dev Card in your terminal, or opens it in your editor. |
| `agent-vault ask` | `<query> [-p provider] [-m model]` | Ask natural-language questions and synthesize AI answers across your vault. |
| `agent-vault mcp` | None | Starts the Model Context Protocol (MCP) stdio server for live AI agent integration. |
| `agent-vault install-skill`| `[--local] [--dest <dir>]` | Installs the Agent-Vault intelligence skill for Google Antigravity, Claude Code, and other AI agents. |

---

## 🧠 Asking Your Vault: Two Flexible AI Paradigms

Agent-Vault offers two complementary ways to query and synthesize insights across your past sessions:

### Option 1: Connect to Your Existing AI Agents via MCP & Skill (Zero API Cost)

If you already use an AI coding agent or personal assistant, you don't need any extra API keys. Agent-Vault combines a native **Model Context Protocol (MCP)** server with an **Agent Skill Playbook**:
* **The MCP Server (The Hands):** Exposes high-performance retrieval tools (`search_past_solutions`, `get_file_past_context`, `vault_lookup`, etc.).
* **The Agent Skill (The Brain):** Teaches the agent **when** to search, **how** to construct sub-millisecond Porter-stemmed FTS5 queries, and **how** to protect your token budget using 50-line summary cards.

Works out of the box with:
* **Google Antigravity** (Desktop, CLI, & IDE)
* **Claude Code** (Anthropic)
* **Cursor & Windsurf**
* **Meta Muse & Personal AI Assistants** (Any assistant supporting MCP stdio connectors)

#### Step 1: Add to your agent's MCP config (`mcp_config.json`)
```json
{
  "mcpServers": {
    "agent-vault": {
      "command": "agent-vault",
      "args": ["mcp"]
    }
  }
}
```

#### Step 2: Install the Agent Skill ("The Playbook")
Run the one-command installer to automatically detect your installed agent platforms (Antigravity & Claude Code) and configure the skill:
```bash
agent-vault install-skill
```
*(Or install locally inside your current workspace: `agent-vault install-skill --local`)*

#### Step 3: Trigger in Chat with `@agent-vault`
Now you can tag `@agent-vault` or ask questions naturally in your IDE:
> *"@agent-vault check how we fixed the Docker postgres port collision in July"*  
> *"@agent-vault why was `src/auth/session.ts` written this way? Check past context."*  
> *"@agent-vault search my vault: what attendance modal components have we built before?"*  
> *"@agent-vault find the lost mockup image we generated for the analytics dashboard"*

#### Native MCP Tools Exposed to AI Agents:
| Tool Name | Key Arguments | Description |
| :--- | :--- | :--- |
| `search_past_solutions` | `query`, `limit=5` | Section-weighted search across past sessions (Title 10x, Files 5x, Commits 5x). |
| `get_past_solution_details` | `conversation_id`, `section='summary'` | Token-efficient dev card reader (`summary` [default, ~50 lines], `full`, `files`, `commits`, `turn_N`). |
| `get_file_past_context` | `file_path`, `limit=5` | **AI Git Blame**: Chronological timeline of past agent sessions and git commits that touched a file. |
| `search_past_commits` | `query`, `limit=5` | Searches specifically through Git commit messages and commands executed across past agent sessions. |
| `search_past_artifacts` | `query`, `limit=5` | Searches specifically through generated media, images, diagrams, mockups, and artifacts across past sessions. |
| `vault_lookup` | `query`, `limit=3` | Unified one-stop lookup across solutions, commits, files, and artifacts in a single call. |
| `query_knowledge_graph` | `query`, `mode='neighbors'`, `limit=10` | Queries the Graphify 3D Knowledge Graph (`neighbors` connections, `communities`, or `stats` hubs). |

---

### Option 2: Direct Terminal AI (`agent-vault ask`) (Bring Your Own Key or Local LLM)

Prefer staying inside your terminal without opening an IDE? Run `agent-vault ask` to synthesize answers directly in PowerShell or Bash.

Agent-Vault auto-detects your environment key with **zero external dependencies**:

| Provider | Environment Variable | Default Model | Notes |
| :--- | :--- | :--- | :--- |
| **Google Gemini** | `$env:GEMINI_API_KEY` | `gemini-2.0-flash` | Free tier via Google AI Studio |
| **Groq** | `$env:GROQ_API_KEY` | `llama-3.3-70b-versatile` | Ultra-fast & free tier |
| **OpenAI** | `$env:OPENAI_API_KEY` | `gpt-4o-mini` | Standard API key |
| **Anthropic** | `$env:ANTHROPIC_API_KEY` | `claude-3-5-haiku` | Standard API key |
| **Local Ollama** | Run `ollama serve` | Any local model | **100% Offline, Private, 0 Cost** |

#### Example Usage:
```bash
# Windows PowerShell
$env:GEMINI_API_KEY = "AIzaSy..."
agent-vault ask "What are the common bug patterns in my React projects?"

# Or specify provider and model on the fly:
agent-vault ask "Summarize my attendance system design" --provider groq
agent-vault ask "Explain my database migration strategy" --provider ollama --model qwen2.5-coder
```

---

## 🔒 Privacy & Data Integrity Guarantees

* **Local-First Core:** Core session extraction, SQLite FTS5 index searches (`vault.db`), Graphify knowledge graph generation, and MCP server all run 100% locally on your machine with zero external network requests.
* **Automated Secret & Credential Redaction:** Scans automatically scrub OpenAI keys (`sk-`), Google API keys (`AIza`), GitHub tokens (`ghp_`, `github_pat_`), AWS credentials (`AKIA`), Slack tokens, Bearer tokens, and private RSA keys before writing dev cards or indexing.
* **Strictly Read-Only on Agent Logs:** Agent-Vault opens original `.gemini`, `.claude`, and agent session files strictly in read-only mode (`r`). Your original chat databases, logs, and IDE sessions are never modified or deleted.
* **Optional Cloud Terminal AI:** If you choose to use the terminal synthesis command `agent-vault ask`, it connects only to the AI provider you explicitly configure (`gemini`, `groq`, `openai`, `anthropic`), or runs 100% locally and offline via Ollama.
* **Deterministic Storage:** Extracted files are saved as standard Markdown files (`~/knowledge_vault/conv_<id>.md`), ensuring you can view, edit, or back them up using Obsidian, VS Code, or Git.

---

## ❓ Troubleshooting & FAQ

#### Q: "agent-vault scan finds 0 sessions."
**A:** Ensure your AI agent has been run on the current user account. If your agent stores data in a non-standard location, define the environment variable:
```bash
# Windows PowerShell
$env:ANTIGRAVITY_BRAIN_DIR = "D:\CustomPath\.gemini\antigravity\brain"

# macOS / Linux
export ANTIGRAVITY_BRAIN_DIR="/custom/path/.gemini/antigravity/brain"
```

#### Q: "Does this slow down my IDE or agent while running?"
**A:** No. Agent-Vault is an offline indexer that runs only when you invoke it or when an agent queries it via MCP. It has zero runtime overhead on your IDE.

#### Q: "Can I open the generated vault in Obsidian?"
**A:** Yes! The generated `knowledge_vault/` folder is a standard Markdown vault containing internal links, YAML frontmatter, and an `INDEX.md` table of contents that works natively in Obsidian.

---

## 🗺️ Roadmap

- [x] Google Antigravity Desktop, CLI, and IDE support
- [x] Claude Code session log support (`~/.claude/projects/*/*.jsonl`)
- [x] High-performance SQLite FTS5 search engine (`vault.db` with sub-ms lookups)
- [x] Automated secret & API credential redaction
- [x] Zero-token local extraction & normalizer
- [x] Graphify knowledge graph & community detection integration
- [x] Standalone interactive HTML visualizer (`graph.html`)
- [x] Fast MCP stdio server integration
- [ ] Cursor chat database (`state.vscdb`) support
- [ ] Aider chat history support
- [ ] Export to Obsidian canvas graphs

---

## 🤝 Contributing

Contributions from the developer community are warmly welcomed!

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/cursor-extractor`)
3. Commit your changes (`git commit -m 'Add Cursor session extractor'`)
4. Push to the branch (`git push origin feature/cursor-extractor`)
5. Open a Pull Request

---

## 📄 License

Distributed under the **MIT License**. See [LICENSE](LICENSE) for more information.

Built with ❤️ for the agent-first developer era.
