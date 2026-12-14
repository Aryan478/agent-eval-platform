"""Sandboxes that run a task's tests against a working directory.

SubprocessSandbox: separate process, cleared env, CPU/memory/file-size limits,
  new session, hard timeout. Convenient and fast, but NOT a security boundary
  (the process can still read files the user can read).
DockerSandbox: `docker run` with no network, read-only mount, memory/CPU/pids
  limits, non-root user. Use this for anything that touches untrusted output.
"""
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass

TEST_CMD = ["-B", "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-q"]


@dataclass
class SandboxResult:
    outcome: str  # PASS | FAIL | TIMEOUT | ERROR
    seconds: float
    tail: str


def _tail(out):
    lines = [l.strip() for l in out.strip().splitlines() if l.strip()]
    return " | ".join(lines[-4:])[:400]


def _limits():
    """Best-effort resource limits. Some limits are unsupported on some OSes
    (for example RLIMIT_AS on macOS), so each one is applied independently."""
    import resource
    for name, value in (("RLIMIT_CPU", 10), ("RLIMIT_AS", 2 << 30),
                        ("RLIMIT_FSIZE", 1 << 20), ("RLIMIT_NPROC", 256)):
        try:
            resource.setrlimit(getattr(resource, name), (value, value))
        except (ValueError, OSError, AttributeError):
            pass


class SubprocessSandbox:
    name = "subprocess"

    def __init__(self, timeout=3.0):
        self.timeout = timeout

    def run(self, workdir):
        t0 = time.time()
        posix = os.name == "posix"
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "PYTHONDONTWRITEBYTECODE": "1"}
        if not posix:  # Windows needs SYSTEMROOT to start Python; no rlimits or sessions there
            env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "")
        extra = {"start_new_session": True, "preexec_fn": _limits} if posix else {}
        proc = subprocess.Popen(
            [sys.executable, *TEST_CMD], cwd=workdir, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **extra)
        try:
            out, _ = proc.communicate(timeout=self.timeout)
            outcome = "PASS" if proc.returncode == 0 else "FAIL"
        except subprocess.TimeoutExpired:
            if posix:
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
            out, _ = proc.communicate()
            outcome = "TIMEOUT"
        return SandboxResult(outcome, time.time() - t0, _tail(out))


def _make_readable(workdir):
    """The container runs as a different user (nobody), so the mounted files and
    folders must be readable by others. mkdtemp() creates its folder as 0700."""
    for root, _dirs, files in os.walk(workdir):
        os.chmod(root, 0o755)
        for f in files:
            os.chmod(os.path.join(root, f), 0o644)


class DockerSandbox:
    name = "docker"

    def __init__(self, timeout=10.0, image="python:3.12-slim"):
        self.timeout = timeout
        self.image = image

    @staticmethod
    def available():
        try:
            r = subprocess.run(["docker", "info"], capture_output=True, timeout=10)
            return r.returncode == 0
        except Exception:
            return False

    def run(self, workdir):
        _make_readable(workdir)
        t0 = time.time()
        name = f"agenteval-{os.getpid()}-{int(t0 * 1000) % 10**9}"
        cmd = [
            "docker", "run", "--rm", "--name", name,
            "--network", "none", "--read-only", "--tmpfs", "/tmp:size=16m",
            "--memory", "512m", "--cpus", "1", "--pids-limit", "128",
            "--user", "65534:65534", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "-v", f"{os.path.abspath(workdir)}:/work:ro", "-w", "/work",
            "-e", "PYTHONDONTWRITEBYTECODE=1",
            self.image, "python", *TEST_CMD,
        ]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout)
            outcome = "PASS" if r.returncode == 0 else "FAIL"
            out = r.stdout + r.stderr
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "kill", name], capture_output=True)
            outcome, out = "TIMEOUT", ""
        return SandboxResult(outcome, time.time() - t0, _tail(out))


def make_sandbox(kind, timeout=None):
    if kind == "docker":
        if not DockerSandbox.available():
            raise RuntimeError("docker requested but the Docker daemon is not reachable")
        return DockerSandbox(timeout=timeout or 10.0)
    return SubprocessSandbox(timeout=timeout or 3.0)
