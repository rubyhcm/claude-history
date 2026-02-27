#!/usr/bin/env python3
import http.server
import socketserver
import json
import os
import subprocess
import shlex
import re
import shutil
import threading
import time
import csv
import io
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from datetime import datetime

PORT = 1111
HISTORY_FILE = Path.home() / '.claude' / 'history.jsonl'
CLAUDE_PROJECTS_DIR = Path.home() / '.claude' / 'projects'

# Global state for running processes
running_processes = {}
running_processes_lock = threading.Lock()

# In-memory caches (invalidate by mtime)
cache_lock = threading.Lock()
history_cache = {
    'mtime': None,
    'data': []
}
sessions_cache = {
    'signature': None,
    'data': []
}
session_messages_cache = {}


def _safe_int(value, default=0, minimum=0, maximum=None):
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    if parsed < minimum:
        parsed = minimum
    if maximum is not None and parsed > maximum:
        parsed = maximum
    return parsed


def _get_history_data():
    """Return parsed history.jsonl using mtime-based cache."""
    mtime = HISTORY_FILE.stat().st_mtime if HISTORY_FILE.exists() else None
    with cache_lock:
        if history_cache['mtime'] == mtime:
            return list(history_cache['data'])

    data = []
    if HISTORY_FILE.exists():
        with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    data.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    with cache_lock:
        history_cache['mtime'] = mtime
        history_cache['data'] = data

    return list(data)


def _decode_project_dir(dir_name: str) -> str:
    """Decode a Claude project dir name to actual filesystem path.

    Claude encodes project paths as: strip leading '/', replace '/' with '-',
    prepend '-'. E.g. /home/user/my-project → -home-user-my-project
    Since '-' appears both as separator and in dir names, we do a greedy
    filesystem walk matching actual directory names at each level.
    """
    if not dir_name.startswith('-'):
        return dir_name
    parts = dir_name[1:].split('-')  # e.g. ['home','user','my','project']
    path = Path('/')
    idx = 0
    while idx < len(parts):
        try:
            children = set(os.listdir(str(path)))
        except OSError:
            children = set()
        matched = False
        # Try longest match first (greedy) by joining consecutive parts with '-'
        for j in range(len(parts), idx, -1):
            candidate = '-'.join(parts[idx:j])
            if candidate in children:
                path = path / candidate
                idx = j
                matched = True
                break
        if not matched:
            # Nothing matched – append remaining joined by '-'
            path = path / '-'.join(parts[idx:])
            break
    return str(path)


def _session_signature():
    """Build a cache signature from sessions-index files and mtimes."""
    if not CLAUDE_PROJECTS_DIR.exists():
        return ()

    signature = []
    for project_dir in CLAUDE_PROJECTS_DIR.iterdir():
        if not project_dir.is_dir():
            continue
        index_file = project_dir / 'sessions-index.json'
        if index_file.exists():
            try:
                signature.append((str(index_file), index_file.stat().st_mtime))
            except OSError:
                pass
        else:
            # Include individual JSONL mtimes for dirs without an index
            for jf in project_dir.glob('*.jsonl'):
                try:
                    signature.append((str(jf), jf.stat().st_mtime))
                except OSError:
                    pass
    signature.sort()
    return tuple(signature)


def _find_session_file(session_id):
    if not CLAUDE_PROJECTS_DIR.exists():
        return None, None

    for project_dir in CLAUDE_PROJECTS_DIR.iterdir():
        if not project_dir.is_dir():
            continue
        jsonl_file = project_dir / f'{session_id}.jsonl'
        if jsonl_file.exists():
            return project_dir, jsonl_file
    return None, None


def _extract_session_metadata(messages):
    tools_used = set()
    token_estimate = 0
    first_ts = None
    last_ts = None

    for entry in messages:
        ts = entry.get('timestamp')
        if isinstance(ts, (int, float)):
            first_ts = ts if first_ts is None else min(first_ts, ts)
            last_ts = ts if last_ts is None else max(last_ts, ts)

        message = entry.get('message', {})
        usage = message.get('usage', {}) if isinstance(message, dict) else {}
        if isinstance(usage, dict):
            token_estimate += sum(v for v in usage.values() if isinstance(v, int))

        content = message.get('content', []) if isinstance(message, dict) else []
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get('type') == 'tool_use' and block.get('name'):
                    tools_used.add(block.get('name'))

    duration_seconds = None
    if first_ts is not None and last_ts is not None and last_ts >= first_ts:
        duration_seconds = int(last_ts - first_ts)

    return {
        'toolsUsed': sorted(tools_used),
        'toolCount': len(tools_used),
        'tokenEstimate': token_estimate,
        'durationSeconds': duration_seconds,
    }


def _read_subagent_files(session_dir):
    subagents_dir = session_dir / 'subagents'
    if not subagents_dir.exists() or not subagents_dir.is_dir():
        return []

    result = []
    for agent_file in sorted(subagents_dir.glob('*.jsonl')):
        messages = []
        try:
            with open(agent_file, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        messages.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        except OSError:
            continue
        result.append({
            'file': agent_file.name,
            'messageCount': len(messages),
            'messages': messages,
        })
    return result


def _read_tool_results(session_dir):
    tool_results_dir = session_dir / 'tool-results'
    if not tool_results_dir.exists() or not tool_results_dir.is_dir():
        return []

    result = []
    for output_file in sorted(tool_results_dir.glob('*.txt')):
        try:
            with open(output_file, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
        except OSError:
            continue
        result.append({
            'file': output_file.name,
            'size': len(content),
            'preview': content[:2000],
        })
    return result

def send_json_response(handler, data, status=200):
    handler.send_response(status)
    handler.send_header('Content-type', 'application/json')
    handler.send_header('Access-Control-Allow-Origin', '*')
    handler.end_headers()
    handler.wfile.write(json.dumps(data).encode())

def get_all_sessions():
    """Scan all sessions-index.json files and return session metadata."""
    signature = _session_signature()
    with cache_lock:
        if sessions_cache['signature'] == signature:
            return list(sessions_cache['data'])

    sessions = []
    if not CLAUDE_PROJECTS_DIR.exists():
        return sessions

    for project_dir in CLAUDE_PROJECTS_DIR.iterdir():
        if not project_dir.is_dir():
            continue
        index_file = project_dir / 'sessions-index.json'
        if not index_file.exists():
            # Fallback: build sessions from raw JSONL files
            for jsonl_file in sorted(project_dir.glob('*.jsonl')):
                session_id = jsonl_file.stem
                try:
                    first_entry = {}
                    last_ts = None
                    msg_count = 0
                    cwd_path = ''
                    with open(jsonl_file, 'r', encoding='utf-8', errors='ignore') as f:
                        for line in f:
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                entry = json.loads(line)
                                msg_count += 1
                                if not first_entry:
                                    first_entry = entry
                                ts = entry.get('timestamp')
                                if ts:
                                    last_ts = ts
                                if not cwd_path and entry.get('cwd'):
                                    cwd_path = entry['cwd']
                            except Exception:
                                pass
                    if cwd_path:
                        project_path = cwd_path
                        project_name = Path(cwd_path).name or cwd_path
                    else:
                        project_path = _decode_project_dir(project_dir.name)
                        project_name = Path(project_path).name or project_path

                    def _ts_to_iso(ts):
                        if isinstance(ts, (int, float)):
                            ts_s = ts / 1000 if ts > 10_000_000_000 else ts
                            try:
                                return datetime.fromtimestamp(ts_s).isoformat() + 'Z'
                            except Exception:
                                pass
                        return ''

                    created_ts = _ts_to_iso(first_entry.get('timestamp'))
                    modified_ts = _ts_to_iso(last_ts) or created_ts

                    sessions.append({
                        'sessionId': session_id,
                        'projectName': project_name,
                        'projectPath': project_path,
                        'messageCount': msg_count,
                        'created': created_ts,
                        'modified': modified_ts,
                        'summary': '',
                        'gitBranch': first_entry.get('gitBranch', ''),
                        '_projectDir': str(project_dir),
                    })
                except Exception:
                    pass
            continue

        try:
            with open(index_file, 'r', encoding='utf-8') as f:
                index_data = json.load(f)

            # Support both formats:
            #   Old: root-level list  [ {...}, {...} ]
            #   New: { "version": 1, "entries": [...], "originalPath": "..." }
            if isinstance(index_data, list):
                entries = index_data
            elif isinstance(index_data, dict):
                entries = index_data.get('entries', [])
            else:
                entries = []

            for session in entries:
                if not isinstance(session, dict):
                    continue
                session['_projectDir'] = str(project_dir)
                # Derive a friendly project name from projectPath or originalPath or dir name
                project_path = session.get('projectPath', '')
                if not project_path and isinstance(index_data, dict):
                    project_path = index_data.get('originalPath', '')
                # Validate path exists; if not, fall back to filesystem-walk decoder
                if project_path and not Path(project_path).exists():
                    decoded = _decode_project_dir(project_dir.name)
                    if Path(decoded).exists():
                        project_path = decoded
                if project_path:
                    session['projectName'] = Path(project_path).name or project_path
                    if not session.get('projectPath'):
                        session['projectPath'] = project_path
                else:
                    decoded = _decode_project_dir(project_dir.name)
                    session['projectName'] = Path(decoded).name or decoded
                    session['projectPath'] = decoded
                sessions.append(session)
        except Exception:
            pass

    # Sort by modified descending
    sessions.sort(key=lambda s: s.get('modified', ''), reverse=True)

    with cache_lock:
        sessions_cache['signature'] = signature
        sessions_cache['data'] = sessions

    return sessions

def get_session_messages(session_id):
    """Find and read JSONL for a session, return parsed messages."""
    if not CLAUDE_PROJECTS_DIR.exists():
        return None, "Projects directory not found"

    project_dir, jsonl_file = _find_session_file(session_id)
    if not jsonl_file:
        return None, f"Session {session_id} not found"

    cache_key = str(jsonl_file)
    try:
        mtime = jsonl_file.stat().st_mtime
    except OSError as e:
        return None, str(e)

    with cache_lock:
        cached = session_messages_cache.get(cache_key)
        if cached and cached.get('mtime') == mtime:
            return dict(cached['payload']), None

    messages = []
    try:
        with open(jsonl_file, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        messages.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    except Exception as e:
        return None, str(e)

    session_dir = project_dir / session_id
    subagents = _read_subagent_files(session_dir)
    tool_results = _read_tool_results(session_dir)
    metadata = _extract_session_metadata(messages)
    payload = {
        'messages': messages,
        'metadata': metadata,
        'subagents': subagents,
        'toolResults': tool_results,
        'projectDir': str(project_dir),
        'sessionFile': str(jsonl_file),
    }

    with cache_lock:
        session_messages_cache[cache_key] = {
            'mtime': mtime,
            'payload': payload,
        }

    return payload, None

def compute_stats():
    """Compute analytics from all sessions and history."""
    sessions = get_all_sessions()

    # Messages per day
    messages_per_day = {}
    top_projects = {}
    hours_activity = [0] * 24
    session_durations = []

    for session in sessions:
        # Project counts
        project_name = session.get('projectName', 'Unknown')
        top_projects[project_name] = top_projects.get(project_name, 0) + session.get('messageCount', 0)

        # Messages per day from created timestamp
        created = session.get('created', '')
        if created:
            try:
                day = created[:10]  # YYYY-MM-DD
                messages_per_day[day] = messages_per_day.get(day, 0) + session.get('messageCount', 0)
                # Hour activity
                hour = int(created[11:13]) if len(created) > 13 else 0
                hours_activity[hour] += session.get('messageCount', 0)
            except Exception:
                pass

        # Session duration
        created_ts = session.get('created', '')
        modified_ts = session.get('modified', '')
        if created_ts and modified_ts:
            try:
                c = datetime.fromisoformat(created_ts.replace('Z', '+00:00').replace('+00:00', ''))
                m = datetime.fromisoformat(modified_ts.replace('Z', '+00:00').replace('+00:00', ''))
                duration_min = (m - c).total_seconds() / 60
                session_durations.append(round(duration_min, 1))
            except Exception:
                pass

    # Sort messages_per_day by date
    sorted_days = sorted(messages_per_day.items())

    # Top 10 projects by message count
    sorted_projects = sorted(top_projects.items(), key=lambda x: x[1], reverse=True)[:10]

    total_messages = sum(s.get('messageCount', 0) for s in sessions)
    avg_messages = round(total_messages / len(sessions), 1) if sessions else 0
    avg_duration = round(sum(session_durations) / len(session_durations), 1) if session_durations else 0

    return {
        'totalSessions': len(sessions),
        'messagesPerDay': [{'date': d, 'count': c} for d, c in sorted_days],
        'topProjects': [{'project': p, 'count': c} for p, c in sorted_projects],
        'hoursActivity': [{'hour': h, 'count': hours_activity[h]} for h in range(24)],
        'sessionDurations': session_durations,
        'totalMessages': total_messages,
        'avgMessagesPerSession': avg_messages,
        'avgSessionDuration': f'{avg_duration} min' if avg_duration else '0 min',
    }


def _export_history_csv(history_data):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(['timestamp', 'date', 'sessionId', 'project', 'display'])
    for row in history_data:
        ts = row.get('timestamp')
        dt = ''
        if isinstance(ts, (int, float)):
            ts_seconds = ts / 1000 if ts > 10_000_000_000 else ts
            try:
                dt = datetime.fromtimestamp(ts_seconds).isoformat()
            except (OverflowError, OSError, ValueError):
                dt = ''
        writer.writerow([
            ts,
            dt,
            row.get('sessionId', ''),
            row.get('project', ''),
            row.get('display', '').replace('\n', ' ').strip(),
        ])
    return buffer.getvalue()


def _messages_to_markdown(session_id, payload):
    lines = [f"# Claude Session {session_id}", ""]
    meta = payload.get('metadata', {})
    if meta:
        lines.append(f"- Tool count: {meta.get('toolCount', 0)}")
        lines.append(f"- Token estimate: {meta.get('tokenEstimate', 0)}")
        if meta.get('durationSeconds') is not None:
            lines.append(f"- Duration (seconds): {meta['durationSeconds']}")
        lines.append("")

    for item in payload.get('messages', []):
        msg_type = item.get('type', 'unknown')
        lines.append(f"## {msg_type}")
        message = item.get('message', {}) if isinstance(item.get('message'), dict) else {}
        content = message.get('content')
        if isinstance(content, str):
            lines.append(content)
        elif isinstance(content, list):
            for block in content:
                if isinstance(block, dict):
                    b_type = block.get('type')
                    if b_type == 'text':
                        lines.append(block.get('text', ''))
                    elif b_type == 'thinking':
                        lines.append('```thinking')
                        lines.append(block.get('thinking', ''))
                        lines.append('```')
                    elif b_type == 'tool_use':
                        lines.append(f"```tool {block.get('name', '')}")
                        lines.append(json.dumps(block.get('input', {}), indent=2))
                        lines.append('```')
        lines.append('')

    return '\n'.join(lines)


def _messages_to_html(session_id, payload):
    markdown = _messages_to_markdown(session_id, payload)
    escaped = markdown.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    return f"""<!doctype html>
<html><head><meta charset=\"utf-8\"><title>Session {session_id}</title>
<style>body{{font-family:Arial,sans-serif;max-width:1000px;margin:24px auto;line-height:1.5;padding:0 16px}}pre{{background:#f6f8fa;padding:12px;border-radius:8px;white-space:pre-wrap}}</style>
</head><body><pre>{escaped}</pre></body></html>"""


class ReusableTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True  # Don't block shutdown on active request threads


class HistoryHandler(http.server.SimpleHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def do_GET(self):
        parsed_path = urlparse(self.path)
        path = parsed_path.path
        qs = parse_qs(parsed_path.query)

        # Handle favicon.ico request
        if path == '/favicon.ico':
            self.send_response(204)  # No content
            self.end_headers()
            return

        if path == '/api/readme':
            try:
                readme_file = Path(__file__).parent / 'README.md'
                if readme_file.exists():
                    with open(readme_file, 'r', encoding='utf-8') as f:
                        content = f.read()
                    send_json_response(self, {'success': True, 'content': content})
                else:
                    send_json_response(self, {'success': False, 'error': 'README.md not found'})
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        elif path == '/api/history':
            try:
                history_data = _get_history_data()
                offset = _safe_int(qs.get('offset', [0])[0], default=0, minimum=0)
                limit = _safe_int(qs.get('limit', [0])[0], default=0, minimum=0, maximum=1000)
                paginated = history_data[offset:offset + limit] if limit > 0 else history_data
                send_json_response(self, {
                    'success': True,
                    'data': paginated,
                    'total': len(history_data),
                    'offset': offset,
                    'limit': limit,
                })
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        elif path == '/api/clear-history':
            try:
                if HISTORY_FILE.exists():
                    backup_file = HISTORY_FILE.with_suffix('.jsonl.bak')
                    shutil.copy2(HISTORY_FILE, backup_file)
                    with open(HISTORY_FILE, 'w') as f:
                        f.write('')
                    send_json_response(self, {'success': True, 'message': f'History cleared. Backup saved to {backup_file}'})
                else:
                    send_json_response(self, {'success': True, 'message': 'History file does not exist'})
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        elif path == '/api/sessions':
            try:
                sessions = get_all_sessions()
                project = qs.get('project', [''])[0].strip().lower()
                search = qs.get('search', [''])[0].strip().lower()
                if project:
                    sessions = [s for s in sessions if str(s.get('projectName', '')).lower() == project]
                if search:
                    sessions = [
                        s for s in sessions
                        if search in str(s.get('projectName', '')).lower()
                        or search in str(s.get('summary', '')).lower()
                        or search in str(s.get('sessionId', '')).lower()
                    ]

                offset = _safe_int(qs.get('offset', [0])[0], default=0, minimum=0)
                limit = _safe_int(qs.get('limit', [0])[0], default=0, minimum=0, maximum=1000)
                paginated = sessions[offset:offset + limit] if limit > 0 else sessions
                send_json_response(self, {
                    'success': True,
                    'data': paginated,
                    'total': len(sessions),
                    'offset': offset,
                    'limit': limit,
                })
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        elif path.startswith('/api/session/'):
            session_id = path[len('/api/session/'):]
            if not session_id:
                send_json_response(self, {'success': False, 'error': 'No session ID provided'})
                return
            try:
                payload, error = get_session_messages(session_id)
                if error:
                    send_json_response(self, {'success': False, 'error': error})
                else:
                    messages = payload.get('messages', [])
                    offset = _safe_int(qs.get('offset', [0])[0], default=0, minimum=0)
                    limit = _safe_int(qs.get('limit', [0])[0], default=0, minimum=0, maximum=5000)
                    paginated = messages[offset:offset + limit] if limit > 0 else messages
                    send_json_response(self, {
                        'success': True,
                        'data': paginated,
                        'total': len(messages),
                        'offset': offset,
                        'limit': limit,
                        'sessionId': session_id,
                        'metadata': payload.get('metadata', {}),
                        'subagents': payload.get('subagents', []),
                        'toolResults': payload.get('toolResults', []),
                    })
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        elif path == '/api/stats':
            try:
                stats = compute_stats()
                send_json_response(self, {'success': True, 'data': stats})
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        elif path == '/api/projects':
            try:
                sessions = get_all_sessions()
                projects = {}
                for s in sessions:
                    pname = s.get('projectName', 'Unknown')
                    ppath = s.get('projectPath', '')
                    if pname not in projects:
                        projects[pname] = {'name': pname, 'path': ppath, 'sessionCount': 0}
                    projects[pname]['sessionCount'] += 1
                send_json_response(self, {'success': True, 'data': list(projects.values())})
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        elif path == '/api/stream-execute':
            command = qs.get('command', [''])[0].strip()
            cwd = qs.get('cwd', [str(Path.home())])[0]

            if not command:
                self.send_response(400)
                self.end_headers()
                return

            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('X-Accel-Buffering', 'no')
            self.end_headers()

            try:
                proc = subprocess.Popen(
                    command,
                    shell=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    cwd=cwd if Path(cwd).exists() else str(Path.home()),
                    bufsize=1
                )
                pid = proc.pid
                with running_processes_lock:
                    running_processes[pid] = proc

                # Send pid to client
                try:
                    self.wfile.write(f'data: {json.dumps({"type": "pid", "pid": pid})}\n\n'.encode())
                    self.wfile.flush()
                except Exception:
                    pass

                for line in proc.stdout:
                    try:
                        data = json.dumps({'type': 'output', 'line': line.rstrip('\n')})
                        self.wfile.write(f'data: {data}\n\n'.encode())
                        self.wfile.flush()
                    except Exception:
                        break

                proc.wait()
                with running_processes_lock:
                    running_processes.pop(pid, None)

                try:
                    data = json.dumps({'type': 'exit', 'code': proc.returncode})
                    self.wfile.write(f'data: {data}\n\n'.encode())
                    self.wfile.flush()
                except Exception:
                    pass
            except Exception as e:
                try:
                    data = json.dumps({'type': 'error', 'message': str(e)})
                    self.wfile.write(f'data: {data}\n\n'.encode())
                    self.wfile.flush()
                except Exception:
                    pass

        elif path == '/api/export/history':
            try:
                history_data = _get_history_data()
                
                # Set headers for file download
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Disposition', 'attachment; filename="claude-history.json"')
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                self.wfile.write(json.dumps(history_data, indent=2).encode())
                return
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        elif path == '/api/export/session':
            session_id = qs.get('id', [''])[0]
            if not session_id:
                send_json_response(self, {'success': False, 'error': 'No session ID provided'})
                return
            try:
                payload, error = get_session_messages(session_id)
                if error:
                    send_json_response(self, {'success': False, 'error': error})
                else:
                    # Set headers for file download
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Disposition', f'attachment; filename="claude-session-{session_id}.json"')
                    self.send_header('Access-Control-Allow-Origin', '*')
                    self.end_headers()
                    self.wfile.write(json.dumps(payload, indent=2).encode())
                    return
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        elif path.startswith('/api/export/'):
            export_format = path[len('/api/export/'):].strip().lower()
            data_type = qs.get('type', ['history'])[0].strip().lower()
            session_id = qs.get('id', [''])[0].strip()

            try:
                if data_type == 'session':
                    if not session_id:
                        send_json_response(self, {'success': False, 'error': 'Missing session id for session export'}, 400)
                        return
                    payload, error = get_session_messages(session_id)
                    if error:
                        send_json_response(self, {'success': False, 'error': error}, 404)
                        return

                    if export_format == 'json':
                        output = json.dumps(payload, indent=2)
                        content_type = 'application/json'
                        file_name = f'claude-session-{session_id}.json'
                    elif export_format == 'md':
                        output = _messages_to_markdown(session_id, payload)
                        content_type = 'text/markdown; charset=utf-8'
                        file_name = f'claude-session-{session_id}.md'
                    elif export_format == 'html':
                        output = _messages_to_html(session_id, payload)
                        content_type = 'text/html; charset=utf-8'
                        file_name = f'claude-session-{session_id}.html'
                    else:
                        send_json_response(self, {'success': False, 'error': f'Unsupported format: {export_format}'}, 400)
                        return
                else:
                    history_data = _get_history_data()
                    if export_format == 'json':
                        output = json.dumps(history_data, indent=2)
                        content_type = 'application/json'
                        file_name = 'claude-history.json'
                    elif export_format == 'csv':
                        output = _export_history_csv(history_data)
                        content_type = 'text/csv; charset=utf-8'
                        file_name = 'claude-history.csv'
                    else:
                        send_json_response(self, {'success': False, 'error': f'Unsupported format for history: {export_format}'}, 400)
                        return

                self.send_response(200)
                self.send_header('Content-Type', content_type)
                self.send_header('Content-Disposition', f'attachment; filename="{file_name}"')
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                self.wfile.write(output.encode('utf-8'))
                return
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        else:
            try:
                super().do_GET()
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_POST(self):
        parsed_path = urlparse(self.path)
        path = parsed_path.path

        if path == '/api/execute':
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length)

            try:
                data = json.loads(post_data.decode('utf-8'))
                command = data.get('command', '').strip()
                req_cwd = data.get('cwd', '')

                if not command:
                    send_json_response(self, {'success': False, 'error': 'No command provided'}, 400)
                    return

                cwd = req_cwd if req_cwd and Path(req_cwd).exists() else str(Path.home())
                if '--resume' in command:
                    match = re.search(r'--resume\s+([a-f0-9\-]+)', command)
                    if match:
                        session_id = match.group(1)
                        if HISTORY_FILE.exists():
                            with open(HISTORY_FILE, 'r') as f:
                                for line in f:
                                    try:
                                        entry = json.loads(line.strip())
                                        if entry.get('sessionId') == session_id:
                                            project_path = entry.get('project')
                                            if project_path and Path(project_path).exists():
                                                cwd = project_path
                                                break
                                    except Exception:
                                        pass

                result = subprocess.run(
                    command,
                    shell=True,
                    capture_output=True,
                    text=True,
                    timeout=3000,
                    cwd=cwd
                )
                output = result.stdout
                if result.stderr:
                    output += '\n' + result.stderr

                send_json_response(self, {
                    'success': True,
                    'output': output.strip() if output else '(Command executed successfully with no output)',
                    'exit_code': result.returncode
                })

            except subprocess.TimeoutExpired:
                send_json_response(self, {'success': False, 'error': 'Command timed out'})
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        elif path == '/api/cancel':
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length)
            try:
                data = json.loads(post_data.decode('utf-8'))
                pid = data.get('pid')
                if pid:
                    with running_processes_lock:
                        proc = running_processes.get(int(pid))
                    if proc:
                        proc.kill()
                        send_json_response(self, {'success': True, 'message': f'Process {pid} killed'})
                    else:
                        send_json_response(self, {'success': False, 'error': f'Process {pid} not found'})
                else:
                    send_json_response(self, {'success': False, 'error': 'No pid provided'})
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        elif path == '/api/delete-history-item':
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length)
            try:
                data = json.loads(post_data.decode('utf-8'))
                timestamp = data.get('timestamp')
                session_id = data.get('sessionId')

                if not timestamp or not session_id:
                    send_json_response(self, {'success': False, 'error': 'Missing timestamp or sessionId'})
                    return

                history_data = []
                if HISTORY_FILE.exists():
                    with open(HISTORY_FILE, 'r') as f:
                        for line in f:
                            line = line.strip()
                            if line:
                                try:
                                    entry = json.loads(line)
                                    if not (entry.get('timestamp') == timestamp and entry.get('sessionId') == session_id):
                                        history_data.append(entry)
                                except json.JSONDecodeError:
                                    pass

                with open(HISTORY_FILE, 'w') as f:
                    for entry in history_data:
                        f.write(json.dumps(entry) + '\n')

                send_json_response(self, {'success': True, 'message': 'Item deleted'})
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        elif path == '/api/delete-session':
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length)
            try:
                data = json.loads(post_data.decode('utf-8'))
                session_id = data.get('sessionId', '').strip()
                if not session_id:
                    send_json_response(self, {'success': False, 'error': 'Missing sessionId'})
                    return

                project_dir, jsonl_file = _find_session_file(session_id)
                if not jsonl_file:
                    send_json_response(self, {'success': False, 'error': f'Session {session_id} not found'})
                    return

                # Delete the JSONL file
                jsonl_file.unlink()

                # Remove from sessions-index.json if present
                if project_dir:
                    index_file = project_dir / 'sessions-index.json'
                    if index_file.exists():
                        try:
                            with open(index_file, 'r') as f:
                                idx = json.load(f)
                            if isinstance(idx, dict) and 'entries' in idx:
                                idx['entries'] = [e for e in idx['entries'] if e.get('sessionId') != session_id]
                                with open(index_file, 'w') as f:
                                    json.dump(idx, f)
                        except Exception:
                            pass

                # Invalidate caches
                with cache_lock:
                    sessions_cache['signature'] = None
                    session_messages_cache.pop(str(jsonl_file), None)

                send_json_response(self, {'success': True, 'message': f'Session {session_id} deleted'})
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        elif path == '/api/clear-history':
            try:
                if HISTORY_FILE.exists():
                    backup_file = HISTORY_FILE.with_suffix('.jsonl.bak')
                    shutil.copy2(HISTORY_FILE, backup_file)
                    with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
                        f.write('')
                    send_json_response(self, {
                        'success': True,
                        'message': f'History cleared. Backup saved to {backup_file}'
                    })
                else:
                    send_json_response(self, {'success': True, 'message': 'History file does not exist'})
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        else:
            self.send_response(404)
            self.end_headers()

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store, no-cache, must-revalidate')
        super().end_headers()

    def log_message(self, format, *args):
        # Suppress noisy logs for SSE
        if args and 'stream-execute' not in str(args[0]):
            super().log_message(format, *args)


if __name__ == '__main__':
    script_dir = Path(__file__).parent.absolute()
    os.chdir(str(script_dir))

    with ReusableTCPServer(("", PORT), HistoryHandler) as httpd:
        print(f"Server running at http://localhost:{PORT}/")
        print(f"Open http://localhost:{PORT}/claude-history-viewer.html in your browser")
        print(f"Reading history from: {HISTORY_FILE}")
        print(f"Reading sessions from: {CLAUDE_PROJECTS_DIR}")
        print(f"Press Ctrl+C to stop the server")
        httpd.serve_forever()
