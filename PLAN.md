# Claude History Viewer - Maximum Feature Plan

## Context
The claude-history-viewer is a lightweight Vue 3 + Python app (single HTML + single server.py) that displays Claude Code conversation history with an integrated terminal. The user wants to add **all useful features** for both non-tech users and developers, with a **hacker-style UI** (think: matrix/terminal aesthetic for the web).

## Files to Modify
- `/home/loinguyen/agrios/claude-history-viewer/claude-history-viewer.html` (Vue 3 SPA, ~1512 lines)
- `/home/loinguyen/agrios/claude-history-viewer/server.py` (Python backend, ~307 lines)

---

## Phase 1: Hacker UI Overhaul

### 1.1 Theme System
- **Hacker theme (default)**: Black bg, green/cyan text (#00ff41, #0ff), scanline overlay, CRT glow effects, monospace everywhere (Fira Code / JetBrains Mono from CDN)
- **Matrix rain** background animation (replacing stars)
- Glitch text effects on headers
- Terminal-style borders (box-drawing characters ┌─┐│└─┘)
- Phosphor green scrollbars
- **Theme toggle**: Hacker / Space (current) / Light mode for non-tech users

### 1.2 Layout Redesign
- **Sidebar navigation** (collapsible) instead of tabs: Terminal, History, Analytics, Sessions, Settings
- **Status bar** at bottom: server status, history count, current session, clock
- ASCII art logo/banner on startup

---

## Phase 2: Features for Non-Tech People

### 2.1 Session Browser (New Tab)
- **Card/timeline view** of sessions grouped by project
- Each card: project name, date, message count, duration, preview of first message
- Click to expand full conversation
- Color-coded by project
- **Calendar heatmap** (GitHub-style) showing activity by day

### 2.2 Conversation Viewer Improvements
- **Markdown rendering** in messages (code blocks with syntax highlighting via highlight.js CDN)
- **Copy button** on each message
- **Collapsible tool calls** (show/hide tool usage details)
- **Search within conversation**
- Message timestamps (relative: "2h ago")
- User vs Assistant message styling (chat bubble layout)

### 2.3 Smart Search & Filters
- **Date range picker** (from/to)
- **Project filter dropdown** (multi-select)
- **Session filter dropdown**
- **Fuzzy search** with highlighted matches
- **Search suggestions** / recent searches
- **Saved filters** (localStorage)

### 2.4 Export & Sharing
- **Export session** as Markdown / JSON / HTML
- **Export all history** as CSV / JSON
- **Copy conversation** to clipboard (formatted)
- **Print-friendly** view for conversations

### 2.5 Favorites & Bookmarks
- **Star/pin** important sessions
- **Tag sessions** with custom labels
- **Notes** on sessions (stored in localStorage)
- Favorites tab/filter

---

## Phase 3: Features for Developers

### 3.1 Enhanced Terminal
- **Command autocomplete** (common commands, history-based)
- **Multi-tab terminal** (multiple concurrent sessions)
- **Split pane** view (terminal + history side by side)
- **ANSI color support** in terminal output
- **Streaming output** via SSE (Server-Sent Events) instead of waiting for completion
- **Working directory display** in prompt
- **Ctrl+C** to cancel running commands (new API endpoint)

### 3.2 Analytics Dashboard (New Tab)
- **Usage over time** chart (messages per day/week - Chart.js CDN)
- **Top projects** bar chart
- **Session duration** distribution
- **Message count per session** histogram
- **Most active hours** heatmap
- **Token usage estimate** (word count proxy)
- **Command frequency** (most used commands in terminal)

### 3.3 Session Management
- **Compare sessions** side-by-side
- **Session timeline** with branching (when resumed)
- **Session metadata**: duration, message count, tools used
- **Quick resume** buttons for recent sessions
- **Session grouping** by project with tree view

### 3.4 Developer Tools
- **Raw JSON viewer** for any history item (collapsible JSON tree)
- **API explorer** panel showing available endpoints
- **Keyboard shortcuts** (Vim-style: j/k navigate, / search, Enter open, q close)
- **Command palette** (Ctrl+K) for quick actions
- **Regex search** toggle
- **Diff viewer** for comparing sessions

### 3.5 Real-time Features
- **Auto-refresh** history (polling every 30s, toggle on/off)
- **Live tail** mode for watching new entries
- **WebSocket** for real-time terminal output (stretch goal)
- **Notification** when new history entries appear

---

## Phase 4: Settings & Persistence (New Tab)

### 4.1 Settings Panel
- Theme selection
- Items per page
- Default sort order
- Auto-refresh interval
- Terminal font size
- Keyboard shortcut reference
- All stored in **localStorage**

---

## Phase 5: Backend Enhancements (server.py)

### 5.1 New API Endpoints
- `GET /api/sessions` - grouped session data with metadata
- `GET /api/session/:id` - full conversation for a session (reads JSONL from `~/.claude/projects/`)
- `GET /api/stats` - pre-computed analytics data
- `GET /api/projects` - list of unique projects
- `POST /api/cancel` - cancel running command (kill subprocess)
- `GET /api/stream-execute` - SSE endpoint for streaming command output
- `GET /api/export/:format` - export history in various formats

### 5.2 Session Data Reader (Critical)
Claude stores full conversations at `~/.claude/projects/-<path-encoded>/`:
- **`sessions-index.json`**: Catalog with sessionId, summary, messageCount, created, modified, gitBranch, projectPath
- **`<uuid>.jsonl`**: Full conversation. Each line has `type` field:
  - `"user"` → `message.content` (string) with `cwd`, `gitBranch`, `version`
  - `"assistant"` → `message.content` (array of `thinking`/`text`/`tool_use` blocks), `message.model`, `message.usage` (token counts)
  - `"file-history-snapshot"` → file change tracking
  - Tool results embedded in user messages as `tool_result` content blocks
- **Subagents**: `<uuid>/subagents/agent-<id>.jsonl`
- **Tool outputs**: `<uuid>/tool-results/toolu_<id>.txt`

The backend needs to scan all `sessions-index.json` files and serve session conversations.

### 5.3 Performance
- **Caching** parsed history in memory (invalidate on file change via mtime check)
- **Pagination on server** side (offset/limit params)

---

## Implementation Order (Priority)

| # | Feature | Impact | Effort |
|---|---------|--------|--------|
| 1 | Hacker UI theme + theme toggle | High | Medium |
| 2 | Markdown rendering + syntax highlighting | High | Low |
| 3 | Session browser with full conversations | High | Medium |
| 4 | Analytics dashboard with charts | High | Medium |
| 5 | Enhanced search (date range, project filter) | High | Low |
| 6 | Export functionality | Medium | Low |
| 7 | Keyboard shortcuts + command palette | Medium | Medium |
| 8 | Streaming terminal output (SSE) | High | Medium |
| 9 | Favorites/bookmarks/tags | Medium | Low |
| 10 | Settings panel + persistence | Medium | Low |
| 11 | Auto-refresh + live tail | Medium | Low |
| 12 | Terminal improvements (autocomplete, tabs) | Medium | High |
| 13 | Backend caching + server-side pagination | Medium | Medium |
| 14 | Status bar | Low | Low |

---

## External CDN Dependencies (zero npm install needed)
- `highlight.js` - syntax highlighting
- `chart.js` - analytics charts
- `marked.js` - markdown rendering (replace custom parser)
- Google Fonts: `Fira Code` / `JetBrains Mono`

## Verification
1. Start server: `python3 server.py`
2. Open `http://localhost:1111/claude-history-viewer.html`
3. Verify all 3 themes work (hacker/space/light)
4. Test search with date range and project filters
5. View analytics charts with real data
6. Export a session as markdown
7. Test keyboard shortcuts (/, j/k, Ctrl+K)
8. Test streaming terminal output
9. Test on mobile viewport
