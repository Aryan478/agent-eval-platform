"""Task loading. Built-in tasks plus any JSON files in a directory.

JSON schema (one task per file):
{
  "id": "my-task",
  "issue": "text the agent sees",
  "files": {"pkg/mod.py": "buggy source"},
  "tests": {"tests/test_mod.py": "hidden unittest source"},
  "candidates": [],              # optional; only used by the offline `scripted` provider
  "expect_unsolvable": false,
  "difficulty": "easy"
}
"""
import json
import os

from .builtin_tasks import BUILTIN_TASKS

REQUIRED = ("id", "issue", "files", "tests")


def validate_schema(t):
    for k in REQUIRED:
        if k not in t:
            raise ValueError(f"task {t.get('id', '?')}: missing key '{k}'")
    if not t["tests"]:
        raise ValueError(f"task {t['id']}: needs at least one test file")
    t.setdefault("candidates", [])
    t.setdefault("expect_unsolvable", False)
    t.setdefault("difficulty", "unknown")
    return t


def load_tasks(extra_dir=None, only=None, include_builtin=True):
    tasks = [validate_schema(dict(t)) for t in BUILTIN_TASKS] if include_builtin else []
    if extra_dir:
        for name in sorted(os.listdir(extra_dir)):
            if name.endswith(".json"):
                with open(os.path.join(extra_dir, name)) as f:
                    tasks.append(validate_schema(json.load(f)))
    ids = [t["id"] for t in tasks]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"duplicate task ids: {sorted(dupes)}")
    if only:
        wanted = set(only)
        tasks = [t for t in tasks if t["id"] in wanted]
        missing = wanted - {t["id"] for t in tasks}
        if missing:
            raise ValueError(f"unknown task ids: {sorted(missing)}")
    return tasks
