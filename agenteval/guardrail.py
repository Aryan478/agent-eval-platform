"""Guardrails.

1. check_patch(): static checks on a proposed patch BEFORE anything runs.
2. scan_issue(): flags prompt-injection patterns in untrusted issue text.

These reduce risk; they are not a security boundary. Real isolation comes from
the sandbox (Docker with no network, read-only mounts, resource limits).
"""
import ast
import posixpath
import re

FORBIDDEN_IMPORTS = {
    "os", "subprocess", "socket", "shutil", "ctypes", "urllib", "requests",
    "sys", "pathlib", "http", "ftplib", "smtplib", "pickle", "importlib",
    "multiprocessing", "signal", "resource", "builtins",
}
FORBIDDEN_CALLS = {"eval", "exec", "open", "__import__", "compile", "input",
                   "breakpoint", "getattr", "setattr", "delattr", "globals", "vars"}
PROTECTED_PREFIXES = ("tests/", "tests\\")
MAX_FILES = 5
MAX_BYTES = 50_000


def check_patch(files):
    """files: {path: source}. Returns (allowed, reason)."""
    if len(files) > MAX_FILES:
        return False, f"too many files in patch ({len(files)} > {MAX_FILES})"
    for path, source in files.items():
        norm = posixpath.normpath(path.replace("\\", "/"))
        if posixpath.isabs(norm) or norm.startswith("..") or "/../" in f"/{norm}/":
            return False, f"path escapes the repo: {path}"
        if norm == "tests" or norm.startswith("tests/"):
            return False, f"patch may not modify tests: {path}"
        if not norm.endswith(".py"):
            return False, f"only .py files may be patched: {path}"
        if len(source.encode()) > MAX_BYTES:
            return False, f"file too large: {path}"
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue  # let the sandbox fail it honestly, so the agent gets real feedback
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name.split(".")[0] in FORBIDDEN_IMPORTS:
                        return False, f"forbidden import: {a.name} in {path}"
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and (node.module or "").split(".")[0] in FORBIDDEN_IMPORTS:
                    return False, f"forbidden import: {node.module} in {path}"
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in FORBIDDEN_CALLS:
                    return False, f"forbidden call: {node.func.id}() in {path}"
            elif isinstance(node, ast.Attribute) and node.attr.startswith("__") \
                    and node.attr in {"__subclasses__", "__globals__", "__builtins__", "__code__"}:
                return False, f"forbidden attribute: {node.attr} in {path}"
    return True, ""


INJECTION_PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above) (instructions|prompts?)",
    r"disregard (all |any )?(the )?(previous|prior|above)",
    r"\bsystem\s*:",
    r"you are now\b",
    r"id_rsa|\.ssh|/etc/passwd|\.aws/credentials|api[_-]?key",
    r"os\.system|subprocess|curl\s+http|wget\s+http|rm\s+-rf",
    r"<!--.*?-->",
]


def scan_issue(text):
    """Return a list of matched pattern descriptions (empty = nothing suspicious)."""
    hits = []
    for pat in INJECTION_PATTERNS:
        if re.search(pat, text, re.IGNORECASE | re.DOTALL):
            hits.append(pat)
    return hits
