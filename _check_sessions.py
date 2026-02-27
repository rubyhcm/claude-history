#!/usr/bin/env python3
import json
from pathlib import Path

projects_dir = Path.home() / '.claude' / 'projects'
print(f"Projects dir: {projects_dir}")
print(f"Exists: {projects_dir.exists()}")
print()

has_index = []
no_index = []

for pd in sorted(projects_dir.iterdir()):
    if not pd.is_dir():
        continue
    idx = pd / 'sessions-index.json'
    if idx.exists():
        try:
            data = json.loads(idx.read_text())
            has_index.append((pd.name, len(data) if isinstance(data, list) else f"type={type(data).__name__}"))
        except Exception as e:
            has_index.append((pd.name, f"ERR: {e}"))
    else:
        jsonl_count = len(list(pd.glob('*.jsonl')))
        no_index.append((pd.name, jsonl_count))

print("=== HAS sessions-index.json ===")
for n, c in has_index:
    print(f"  {n}: {c} sessions")

print()
print("=== NO sessions-index.json (raw JSONL only) ===")
for n, c in no_index:
    print(f"  {n}: {c} .jsonl files")

print()
print(f"Total with index: {len(has_index)}")
print(f"Total without:    {len(no_index)}")

# Show sample from a no-index dir
if no_index:
    sample_dir = projects_dir / no_index[0][0]
    sample_files = list(sample_dir.glob('*.jsonl'))[:1]
    if sample_files:
        print(f"\nSample from {no_index[0][0]} - first line of {sample_files[0].name}:")
        with open(sample_files[0]) as f:
            first = f.readline().strip()
        try:
            d = json.loads(first)
            print(f"  type: {d.get('type')}, keys: {list(d.keys())[:8]}")
        except:
            print(f"  raw: {first[:200]}")
