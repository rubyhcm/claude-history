# Claude Code History Viewer & Terminal

```bash
lsof -ti:1111 | xargs -r kill -9

pkill -f "python3.*server.py"

python3 server.py

http://localhost:1111/claude-history-viewer.html
```

A beautiful Vue 3 web application to visualize, explore your Claude Code conversation history, and interact with Claude Code via an integrated terminal.

![Vue 3](https://img.shields.io/badge/Vue-3.x-4FC08D?style=flat&logo=vue.js)
![Python](https://img.shields.io/badge/Python-3.x-3776AB?style=flat&logo=python)

## Features

### Terminal
- **Integrated Terminal**: Execute commands directly from your browser
- **Real-time Execution**: Run any shell command with live output
- **Command History**: View all executed commands and their outputs
- **Error Handling**: Clear error messages for failed commands
- **Terminal UI**: Beautiful terminal emulator with syntax highlighting
- **Auto-focus**: Input field automatically refocuses after each command for continuous typing

### History Viewer
- **Auto-loading**: Automatically loads history from `~/.claude/history.jsonl`
- **Search & Filter**: Search messages by keywords with real-time filtering
- **Statistics Dashboard**: View total messages, sessions, projects, and date range
- **Sorting**: Sort by newest or oldest first
- **Pagination**: Navigate through your history with 20 messages per page
- **Beautiful UI**: Modern gradient design with smooth animations
- **Metadata Display**: Shows timestamp, project path, and session ID for each message
- **Resume Sessions**: Click "Resume Session" on any conversation to continue it in the terminal

## Security Warning

⚠️ **Important**: The terminal feature executes commands directly on your system with the same privileges as the user running the server.

- Only use this on your local machine
- Do NOT expose this server to the internet
- Be careful when running commands you don't understand
- The server runs commands from your home directory
- Commands have a 30-second timeout to prevent hanging

**Recommendation**: Only run this tool on localhost (127.0.0.1) and never expose it publicly.

## Prerequisites

- Python 3.x (usually pre-installed on Linux/WSL)
- A web browser (Chrome, Firefox, Edge, etc.)
- Claude Code installed with history file at `~/.claude/history.jsonl`

## Project Structure

```
claude-history-viewer/
├── server.py                    # Python HTTP server with API endpoint
├── claude-history-viewer.html   # Vue 3 frontend application
└── README.md                    # This file
```

## Quick Start

### Step 1: Start the Server

```bash
cd ~/agrios/claude-history-viewer
python3 server.py
```

You should see output like:
```
Server running at http://localhost:9999/
Open http://localhost:9999/claude-history-viewer.html in your browser
Reading history from: /home/loinguyen/.claude/history.jsonl
Press Ctrl+C to stop the server
```

### Step 2: Open in Browser

Open your web browser and navigate to:

```
http://localhost:9999/claude-history-viewer.html
```

The application will automatically load your Claude Code history!

### Step 3: Stop the Server

When you're done, press `Ctrl+C` in the terminal where the server is running.

## Usage Guide

### Tabs

The application has two main tabs:
- **Terminal**: Interactive command-line interface for executing commands
- **History**: View and search your Claude Code conversation history

### Terminal Tab

The terminal allows you to execute commands directly from your browser.

**How to use:**
1. Click on the "Terminal" tab
2. Type your command in the input field at the bottom
3. Press `Enter` or click "Send" to execute
4. View the output in the terminal display area
5. Click "🗑️ Clear" button in the header to clear terminal history

**What Works (✅):**
```bash
# File operations
ls
ls -la
pwd
cat file.txt
mkdir newdir

# Git commands
git status
git log --oneline -5
git branch

# System commands
whoami
date
python3 --version
echo "Hello World"

# Claude Code with arguments (see below)
claude "your question here"
claude --model opus "write hello world"
```

**What Doesn't Work (❌):**
```bash
# Interactive programs (require TTY)
claude          # Error: needs interactive mode
vim             # Won't work - needs TTY
nano            # Won't work - needs TTY
top             # Won't work - interactive

# Terminal control commands
clear           # Shows ANSI codes instead of clearing
                # Use the "Clear" button in terminal header instead
```

#### Using Claude Code in the Terminal

⚠️ **Important Limitation**: The web terminal does NOT support interactive mode (TTY). This means you cannot simply type `claude` and have an interactive chat session.

**❌ This WON'T work:**
```bash
$ claude
Error: Input must be provided either through stdin or as a prompt argument when using --print
```

**✅ This WILL work:**
```bash
# Provide your prompt as an argument
$ claude "what is the weather today"

# Use with model selection
$ claude --model opus "explain quantum computing"

# Multi-line prompts using quotes
$ claude "write a python function that
calculates fibonacci numbers"

# Use with files
$ claude "explain this code: $(cat script.py)"

# Get help
$ claude --help
$ claude --version
```

#### Terminal Limitations

The terminal executes commands using Python's `subprocess` module, which has these limitations:

1. **No Interactive Input**: Programs requiring keyboard input won't work
   - `claude` (without arguments)
   - `vim`, `nano`, text editors
   - `ssh` (interactive mode)
   - `top`, `htop`

2. **No Real-time Streaming**: Output appears after command completes
   - Long-running commands may seem frozen
   - Progress bars won't update in real-time

3. **30-Second Timeout**: Commands are killed after 30 seconds
   - Prevents hanging processes
   - Use for quick commands only

4. **Working Directory**: All commands run from your home directory (`~`)

#### Workarounds

**For Claude Code Interactive Chat:**
- Use your regular terminal: `claude chat`
- Or use the History tab to view past conversations
- Or provide prompts as arguments: `claude "your question"`

**For Long Commands:**
- Run them in a real terminal
- Or increase timeout in `server.py` (line with `timeout=30`)

**For Text Editing:**
- Use your local text editor or IDE
- Or use `echo` for simple file creation: `echo "content" > file.txt`

**Important Notes:**
- Commands execute with a 30-second timeout
- Commands run from your home directory (`~`)
- Use caution when running destructive commands
- Standard output (stdout) and errors (stderr) are both displayed
- Command history is preserved during your browser session
- The terminal is best for quick command execution, not interactive sessions

### Statistics Dashboard

At the top of the page, you'll see:
- **Total Messages**: Total number of conversation entries
- **Sessions**: Number of unique Claude Code sessions
- **Projects**: Number of unique project directories you've worked in
- **Date Range**: How many days your history spans

### Search & Filter

1. **Search Box**: Type any keyword to filter messages in real-time
2. **Sort Options**:
   - **Newest First**: Shows most recent messages first (default)
   - **Oldest First**: Shows oldest messages first
3. **Quick Filters**:
   - **Show /clear**: Filter to only show `/clear` commands
   - **Show Git**: Filter to only show git-related messages
   - **Clear Filter**: Remove all filters

### Message Display

Each history entry shows:
- **Timestamp**: When the message was sent (formatted as `MMM DD, YYYY HH:MM:SS`)
- **Message**: The actual command or text you sent to Claude Code
- **Project Path**: Which directory you were working in
- **Session ID**: Unique identifier for that session (first 8 characters)

### Pagination

- Navigate through pages using **Previous** and **Next** buttons
- Click page numbers to jump to specific pages
- 20 messages displayed per page

### Resume Sessions

You can continue any previous conversation directly from the History tab:

**How to use:**
1. Go to the **History** tab
2. Find the conversation you want to continue
3. Click the **🔄 Resume Session** button
4. You'll be switched to the Terminal tab in **Session Mode**
5. Simply type your message (e.g., "tương tự hãy sync area-hub-service")
6. Press Enter - your message will automatically be sent to that session!

**Example:**
```bash
# After clicking Resume Session, the terminal enters Session Mode
# Just type your message naturally:
tương tự hãy sync area-hub-service

# Behind the scenes, it automatically sends:
# claude --resume e440708d-85ee-4926-bd1b-ab742c67a494 "tương tự hãy sync area-hub-service"

# Then you can continue the conversation:
what was the last thing we discussed?
# Automatically becomes: claude --resume <session-id> "what was the last thing we discussed?"
```

**Session Mode Benefits:**
- ✅ Just type your message naturally
- ✅ Supports any language (Vietnamese, English, etc.)
- ✅ No need to manually format the resume command
- ✅ Maintains full conversation context
- ✅ Clear visual indicator you're in session mode

**Session Context Banner:**
- A blue banner shows which session you're resuming
- Displays: Session ID, Project path, and last message
- Click the **×** to clear the session context

**For Interactive Chat:**
The web terminal doesn't support interactive mode. For a full interactive chat session:
1. Copy the session ID from the banner
2. Open your regular terminal
3. Run: `claude --resume <session-id>`

This allows you to have a continuous conversation with full context from that previous session.

## Troubleshooting

### Terminal: Claude Code Error "Input must be provided"

**Error Message:**
```
$ claude
Error: Input must be provided either through stdin or as a prompt argument when using --print
```

**Explanation**: The web terminal doesn't support interactive TTY mode, which Claude Code needs for chat sessions.

**Solutions**:
1. **Use Claude with arguments** (recommended for web terminal):
   ```bash
   claude "your question here"
   claude --model opus "write python code"
   ```

2. **Use a real terminal** for interactive chat:
   ```bash
   # In your WSL/Linux terminal (not web terminal)
   claude chat
   ```

3. **View past conversations** in the History tab

### Terminal: Command Not Found

**Error Message:**
```
$ hi
/bin/sh: 1: hi: not found
```

**Explanation**: The command doesn't exist in your system PATH.

**Solution**: Check if the command is installed:
```bash
which hi
ls /usr/bin | grep hi
```

### Terminal: Command Times Out

**Error Message:**
```
Command timed out (30 seconds)
```

**Solution**: The command took too long to execute. Either:
1. Run the command in a real terminal
2. Increase timeout in `server.py` (change `timeout=30` to a higher value)

### Terminal: No Output Shown

**Issue**: Command executes but shows `<IDLE>` or nothing.

**Explanation**: Some commands produce output that's hard to display in the terminal.

**Solution**:
- Try adding verbose flags: `ls -la` instead of `ls`
- Use `echo` to verify: `echo "test" && your-command`
- Check if the command actually produces output

### Terminal: Clear Command Shows Weird Characters

**Issue**: Running `clear` shows `[H[2J[3J` instead of clearing the screen.

**Explanation**: The `clear` command outputs ANSI escape sequences to control the terminal. The web terminal displays the raw output as text, it doesn't interpret terminal control codes.

**Solution**:
- **Use the Clear button**: Click the "🗑️ Clear" button in the terminal header
- This properly clears the terminal history in the web UI

**Other commands that won't work:**
- `reset` - terminal reset
- `tput clear` - same issue
- Any command that uses terminal control sequences

### Terminal: Permission Prompts Don't Show

**Issue**: Command is stuck at "Executing..." when Claude Code asks for permission.

**Explanation**: The web terminal cannot display interactive prompts or accept keyboard input (y/n responses).

**Solution**:
1. **Use a real terminal** for commands requiring permissions:
   ```bash
   claude --resume <session-id>
   ```
2. **Pre-approve permissions** in a real terminal first, then use the web terminal
3. **Kill the hanging command** by restarting the server:
   ```bash
   pkill -f "python3.*server.py"
   python3 ~/agrios/claude-history-viewer/server.py
   ```

### Error: "Cannot connect to server"

**Solution**: Make sure the Python server is running
```bash
python3 ~/agrios/claude-history-viewer/server.py
```

### Error: "Port already in use"

**Solution**: Another service is using port 9999. Either:
1. Stop the other service
2. Or edit `server.py` and change `PORT = 9999` to another port (e.g., `8081` or `3000`)

### History file not found

**Solution**: Check if your Claude Code history file exists:
```bash
ls -lh ~/.claude/history.jsonl
```

If it doesn't exist, you may need to use Claude Code first to generate history.

### Browser shows blank page

**Solutions**:
1. Check browser console for errors (Press `F12`)
2. Make sure you're accessing via `http://localhost:9999/claude-history-viewer.html`
3. Clear browser cache and refresh

## Technical Details

### Backend (server.py)

- Built with Python's `http.server` module
- Provides REST API endpoint at `/api/history`
- Reads and parses JSONL format history file
- Handles CORS for local development
- Returns JSON response with history data

### Frontend (claude-history-viewer.html)

- Built with Vue 3 (CDN version)
- Single-file HTML application (no build required)
- Reactive data binding for instant search/filter
- Computed properties for efficient pagination
- Modern CSS with gradients and animations

### API Endpoints

**GET** `/api/history`

Returns conversation history:
```json
{
  "success": true,
  "data": [
    {
      "display": "message text",
      "timestamp": 1768370778771,
      "project": "/home/loinguyen",
      "sessionId": "466a500f-9797-4273-99fe-d93c03e7f8c1",
      "pastedContents": {}
    }
  ],
  "total": 184
}
```

**POST** `/api/execute`

Executes a shell command:

Request:
```json
{
  "command": "ls -la"
}
```

Response (success):
```json
{
  "success": true,
  "output": "total 48\ndrwxr-xr-x 3 user user 4096 ...",
  "exit_code": 0
}
```

Response (error):
```json
{
  "success": false,
  "error": "Command timed out (30 seconds)"
}
```

## Customization

### Change Port

Edit `server.py` line 9:
```python
PORT = 9999  # Change to your desired port
```

### Change Items Per Page

Edit `claude-history-viewer.html` in the Vue data section:
```javascript
itemsPerPage: 20  // Change to your desired number
```

### Change Color Scheme

Edit the CSS gradient in `claude-history-viewer.html`:
```css
background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
```

## Advanced Usage

### Run Server in Background

```bash
cd ~/agrios/claude-history-viewer
python3 server.py &
```

To stop:
```bash
pkill -f server.py
```

### Access from Other Devices on Network

Edit `server.py` line 44 to bind to all interfaces:
```python
with socketserver.TCPServer(("0.0.0.0", PORT), HistoryHandler) as httpd:
```

Then access via: `http://<your-ip>:8080/claude-history-viewer.html`

### Export Filtered Results

Open browser console (`F12`) and run:
```javascript
// Copy filtered history to clipboard
copy(JSON.stringify(app.filteredHistory, null, 2))
```

## Quick Reference

### Terminal Commands Cheat Sheet

**✅ Commands that work well:**
```bash
# Navigation & Files
ls, ls -la, pwd, cd, cat, head, tail, mkdir, touch, rm, cp, mv

# Git
git status, git log, git branch, git diff, git add, git commit

# System Info
whoami, date, hostname, uname -a, df -h, du -sh

# Text Processing
echo, grep, find, wc, sort, uniq

# Programming
python3 --version, node --version, go version
python3 script.py, node app.js

# Claude Code (with arguments)
claude "question", claude --help, claude --version
```

**❌ Commands that won't work:**
```bash
# Interactive programs (no TTY support)
claude          # Use: claude "question" instead
vim, nano       # Use: cat, echo, or local editor
ssh             # Use: regular terminal
top, htop       # Use: ps aux instead

# Terminal control commands
clear           # Use: Click "Clear" button in terminal header
reset, tput     # Not supported - use Clear button
```

### Common Issues Quick Fix

| Issue | Quick Fix |
|-------|-----------|
| `claude` error | Use `claude "your question"` with arguments |
| Command not found | Check if installed: `which commandname` |
| Command timeout | Run in regular terminal or increase timeout in `server.py` |
| No output | Add verbose flags or check if command produces output |
| Port in use | Kill existing server: `pkill -f "python3.*server.py"` |
| 404 error | Make sure you're at `/claude-history-viewer.html` |
| `clear` shows codes | Click "🗑️ Clear" button in terminal header |
| Permission prompts | Use real terminal for interactive permissions |

### Starting/Stopping Server

```bash
# Start
cd ~/agrios/claude-history-viewer
python3 server.py

# Stop
Ctrl+C (in server terminal)
# OR
pkill -f "python3.*server.py"

# Restart
pkill -f "python3.*server.py" && python3 server.py
```

### URLs to Remember

- **Web UI**: `http://localhost:9999/claude-history-viewer.html`
- **History API**: `http://localhost:9999/api/history`
- **Execute API**: `http://localhost:9999/api/execute` (POST)

## License

This is a utility tool for personal use with Claude Code.

## Support

For issues or questions about Claude Code itself, visit:
- GitHub: https://github.com/anthropics/claude-code/issues
- Documentation: Run `/help` in Claude Code

---

**Created for**: Agrios Project
**Last Updated**: 2026-01-14
