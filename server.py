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
from pathlib import Path
from urllib.parse import urlparse, parse_qs

PORT = 1111
HISTORY_FILE = Path.home() / '.claude' / 'history.jsonl'
CLAUDE_PROJECTS_DIR = Path.home() / '.claude' / 'projects'

# Global state for running processes
running_processes = {}
running_processes_lock = threading.Lock()

def send_json_response(handler, data, status=200):
    handler.send_response(status)
    handler.send_header('Content-type', 'application/json')
    handler.send_header('Access-Control-Allow-Origin', '*')
    handler.end_headers()
    handler.wfile.write(json.dumps(data).encode())

def get_all_sessions():
    """Scan all sessions-index.json files and return session metadata."""
    sessions = []
    if not CLAUDE_PROJECTS_DIR.exists():
        return sessions

    for project_dir in CLAUDE_PROJECTS_DIR.iterdir():
        if not project_dir.is_dir():
            continue
        index_file = project_dir / 'sessions-index.json'
        if not index_file.exists():
            continue
        try:
            with open(index_file, 'r', encoding='utf-8') as f:
                index_data = json.load(f)
            if isinstance(index_data, list):
                for session in index_data:
                    session['_projectDir'] = str(project_dir)
                    # Derive a friendly project name from projectPath or dir name
                    project_path = session.get('projectPath', '')
                    if project_path:
                        session['projectName'] = Path(project_path).name or project_path
                    else:
                        # Decode dir name: starts with '-' then path with '-' as separator
                        dir_name = project_dir.name
                        if dir_name.startswith('-'):
                            decoded = dir_name[1:].replace('-', '/')
                            session['projectName'] = Path(decoded).name or decoded
                        else:
                            session['projectName'] = dir_name
                    sessions.append(session)
        except Exception:
            pass

    # Sort by modified descending
    sessions.sort(key=lambda s: s.get('modified', ''), reverse=True)
    return sessions

def get_session_messages(session_id):
    """Find and read JSONL for a session, return parsed messages."""
    if not CLAUDE_PROJECTS_DIR.exists():
        return None, "Projects directory not found"

    for project_dir in CLAUDE_PROJECTS_DIR.iterdir():
        if not project_dir.is_dir():
            continue
        jsonl_file = project_dir / f'{session_id}.jsonl'
        if jsonl_file.exists():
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
                return messages, None
            except Exception as e:
                return None, str(e)

    return None, f"Session {session_id} not found"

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
                from datetime import datetime
                fmt = '%Y-%m-%dT%H:%M:%S'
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

    return {
        'totalSessions': len(sessions),
        'messagesPerDay': [{'date': d, 'count': c} for d, c in sorted_days],
        'topProjects': [{'project': p, 'count': c} for p, c in sorted_projects],
        'hoursActivity': [{'hour': h, 'count': hours_activity[h]} for h in range(24)],
        'sessionDurations': session_durations,
        'totalMessages': sum(s.get('messageCount', 0) for s in sessions),
    }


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
                history_data = []
                if HISTORY_FILE.exists():
                    with open(HISTORY_FILE, 'r') as f:
                        for line in f:
                            line = line.strip()
                            if line:
                                try:
                                    history_data.append(json.loads(line))
                                except json.JSONDecodeError:
                                    pass
                send_json_response(self, {'success': True, 'data': history_data, 'total': len(history_data)})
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
                send_json_response(self, {'success': True, 'data': sessions, 'total': len(sessions)})
            except Exception as e:
                send_json_response(self, {'success': False, 'error': str(e)})

        elif path.startswith('/api/session/'):
            session_id = path[len('/api/session/'):]
            if not session_id:
                send_json_response(self, {'success': False, 'error': 'No session ID provided'})
                return
            try:
                messages, error = get_session_messages(session_id)
                if error:
                    send_json_response(self, {'success': False, 'error': error})
                else:
                    send_json_response(self, {'success': True, 'data': messages, 'sessionId': session_id})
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

        else:
            super().do_GET()

    def do_POST(self):
        parsed_path = urlparse(self.path)
        path = parsed_path.path

        if path == '/api/execute':
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length)

            try:
                data = json.loads(post_data.decode('utf-8'))
                command = data.get('command', '').strip()

                if not command:
                    send_json_response(self, {'success': False, 'error': 'No command provided'}, 400)
                    return

                cwd = str(Path.home())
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

        else:
            self.send_response(404)
            self.end_headers()

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store, no-cache, must-revalidate')
        super().end_headers()

    def log_message(self, format, *args):
        # Suppress noisy logs for SSE
        if 'stream-execute' not in (args[0] if args else ''):
            super().log_message(format, *args)


if __name__ == '__main__':
    script_dir = Path(__file__).parent.absolute()
    os.chdir(str(script_dir))

    with socketserver.TCPServer(("", PORT), HistoryHandler) as httpd:
        httpd.allow_reuse_address = True
        print(f"Server running at http://localhost:{PORT}/")
        print(f"Open http://localhost:{PORT}/claude-history-viewer.html in your browser")
        print(f"Reading history from: {HISTORY_FILE}")
        print(f"Reading sessions from: {CLAUDE_PROJECTS_DIR}")
        print(f"Press Ctrl+C to stop the server")
        httpd.serve_forever()
