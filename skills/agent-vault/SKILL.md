---
name: agent-vault
description: "Consult past engineering solutions, architectural decisions, past file edits (AI Git Blame), and recovered media assets from the local Agent-Vault Second Brain before building or debugging."
---

# Agent-Vault Intelligence Skill

Use the `agent-vault` MCP tools to recall historical engineering solutions, avoid repeating past mistakes, understand why existing code was written, and defeat cross-session agent amnesia.

## 🎯 When to Consult the Vault
- **Before implementing major features or tricky configurations** (e.g. Docker networks, database connection pools, auth flows, Tailwind v4 setups, CI workflows).
- **When encountering recurring or obscure errors** (compiler panics, hydration mismatches, port collisions, type conflicts).
- **Before modifying unfamiliar or complex files** to understand the constraints and past discussions ("AI Git Blame").
- **When recovering forgotten media, mockups, or diagrams** that were generated in earlier sessions but not committed to git.
- **When starting a new chat session** to synchronize state and design decisions made in earlier phases.

---

## 🛠️ Tool Selection Guide (The Retrieval Ladder)

The `agent-vault` MCP server provides specialized tools. Choose the right tool based on your objective:

| Objective | Primary Tool | Key Arguments | Guidance |
| :--- | :--- | :--- | :--- |
| **Broad initial search** | `vault_lookup` | `query`, `limit=3` | One-stop triage across solutions, commits, files, and artifacts. |
| **Specific bug or task** | `search_past_solutions` | `query`, `limit=5` | Section-weighted search (Title 10x, Files 5x, Commits 5x). |
| **Read a past solution** | `get_past_solution_details` | `conversation_id`, `section='summary'` | **ALWAYS** start with `section='summary'` (~50 lines) to save tokens. Only fetch `'full'`, `'files'`, or `'commits'` if summary is insufficient. |
| **Inspect why a file was modified** | `get_file_past_context` | `file_path`, `limit=5` | **AI Git Blame**: Chronological timeline of past sessions, prompts, test errors, and commits that touched the file. |
| **Find specific commit or command** | `search_past_commits` | `query`, `limit=5` | Search git commit messages and CLI commands executed in past sessions. |
| **Find lost media, images, diagrams** | `search_past_artifacts` | `query`, `limit=5` | Scans generated SVGs, PNGs, and markdown artifacts. |
| **Explore architectural relationships** | `query_knowledge_graph` | `query`, `mode='neighbors'`, `limit=10` | Explores Graphify 3D Knowledge Graph clusters and connections. |

---

## ⚡ Query Formulation (SQLite FTS5 Porter Stemming)

`agent-vault` uses an offline SQLite FTS5 engine with Porter stemming.
- **DO NOT** pass conversational sentences (e.g., *"how did we configure the database pool in express two weeks ago?"*).
- **DO** extract 2 to 4 high-signal technical keywords, error names, or file stems:
  - *Bad:* `"why is docker failing with port already allocated"`
  - *Good:* `"docker port collision 5432 postgres"`
  - *Bad:* `"check if we ever built an attendance component"`
  - *Good:* `"AttendanceRosterCard modal react"`

---

## 📋 Standard Workflows (Recipes)

### Recipe 1: Debugging an Error That May Have Been Solved Before
1. Extract the core error string or compiler message.
2. Call `search_past_solutions(query="<error_message_or_concept>")`.
3. If matches are found, call `get_past_solution_details(conversation_id="<id>", section="summary")`.
4. Review the `Problem`, `Solution`, and `Code Diff` sections.
5. Apply the verified fix, citing the historical session ID.

### Recipe 2: AI Git Blame ("Why does this code look like this?")
1. Before refactoring or deleting unusual logic in a file, identify its relative path (e.g. `src/auth/session.ts`).
2. Call `get_file_past_context(file_path="src/auth/session.ts")`.
3. Inspect the chronological timeline of previous agent sessions that edited this file.
4. Note the original user prompts, test failure logs, and architectural constraints that caused that code to be written.
5. Avoid re-introducing subtle bugs that were previously diagnosed and resolved.

### Recipe 3: Defeating Cross-Session "Agent Amnesia"
1. At the start of a new phase (e.g. moving from Backend to Frontend UI), call `vault_lookup(query="<project_or_feature_name>")`.
2. Inspect the past sessions to inherit:
   - Data models and API contract shapes.
   - Design system tokens and styling conventions.
   - Rejected approaches and dead ends to avoid.

### Recipe 4: Recovering "Git-Forgot" Media or Mockups
1. When a user asks for an asset or mockup generated in a prior session that was not added to git:
2. Call `search_past_artifacts(query="<keyword_or_filename>")`.
3. Retrieve the exact disk path (e.g. `~/.gemini/antigravity/brain/<id>/...`) and provide it to the user.

---

## 🛡️ Token Economy & Citation Rules
1. **Never default to `section='full'`**: Always read `section='summary'`. Only request individual turns (`section='turn_2'`) or `'full'` when deep code diff inspection is strictly required.
2. **Transparent Citation**: When reusing a past solution, briefly credit the vault:
   > *"Retrieved verified solution from Agent-Vault (Session `<conv_id>`): [summary of approach]"*
