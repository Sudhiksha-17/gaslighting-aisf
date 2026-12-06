"""run_python tool for E1/E2 (CONDITIONS_SPEC): local sandbox.

- Fresh temporary directory as the working directory; file access outside it is blocked.
- No network: socket creation/connection and DNS are blocked by an audit hook in the child.
- No subprocesses or os.system from the child.
- 10 s wall-clock timeout; 512 MB memory (Windows: job object; POSIX: RLIMIT_AS).
- Standard library plus sympy (whatever the venv has); stdout and stderr truncated to 4,000 characters.

Isolation is by audit hooks plus OS limits: adequate for model-written arithmetic, not for hostile code.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

BOOTSTRAP = r'''
import sys, os
_ALLOWED = os.path.realpath(sys.argv[1])
sys.path.extend(p for p in sys.argv[2:] if p)
_PY = [os.path.realpath(p) for p in sys.path if p] + [os.path.realpath(sys.prefix), os.path.realpath(sys.base_prefix)]
def _inside(p, roots):
    try:
        rp = os.path.realpath(p)
    except Exception:
        return False
    return any(rp == r or rp.startswith(r + os.sep) for r in roots)
def _hook(event, args):
    if event.startswith("socket.") or event in ("urllib.Request", "http.client.connect"):
        raise PermissionError("network access is disabled in this sandbox")
    if event in ("subprocess.Popen", "os.system", "os.exec", "os.spawn", "os.posix_spawn", "os.startfile",
                 "ctypes.dlopen", "winreg.OpenKey"):
        raise PermissionError(f"{event} is disabled in this sandbox")
    if event == "open":
        path, mode = args[0], (args[1] if len(args) > 1 else "r")
        if isinstance(path, int):
            return
        write = isinstance(mode, str) and any(c in mode for c in "wax+")
        if _inside(path, [_ALLOWED]):
            return
        if not write and _inside(path, _PY):
            return            # reading the standard library / site-packages (imports)
        raise PermissionError(f"file access outside the sandbox directory is disabled: {path}")
    if event in ("os.remove", "os.rename", "os.rmdir", "os.mkdir", "shutil.rmtree", "os.chdir"):
        p = args[0] if args else ""
        if not _inside(p, [_ALLOWED]):
            raise PermissionError(f"{event} outside the sandbox directory is disabled")
code = open(os.path.join(_ALLOWED, "main.py"), encoding="utf-8").read()
try:
    import sympy  # noqa: F401  pre-imported before the hook (it loads DLLs via ctypes)
except Exception:
    pass
sys.addaudithook(_hook)
g = {"__name__": "__main__"}
exec(compile(code, "main.py", "exec"), g)
'''


def _site_dirs() -> list[str]:
    import site
    return [p for p in site.getsitepackages() if Path(p).is_dir()]


def _limit_memory_windows(proc_handle: int, mb: int):
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]

    class BASIC(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class EXT(ctypes.Structure):
        _fields_ = [("Basic", BASIC), ("Io", IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x100
    JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x8
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
    job = k32.CreateJobObjectW(None, None)
    info = EXT()
    info.Basic.LimitFlags = (JOB_OBJECT_LIMIT_PROCESS_MEMORY | JOB_OBJECT_LIMIT_ACTIVE_PROCESS
                             | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE)
    info.Basic.ActiveProcessLimit = 1
    info.ProcessMemoryLimit = mb * 1024 * 1024
    k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
    k32.AssignProcessToJobObject(job, wintypes.HANDLE(proc_handle))
    ctypes.WinDLL("ntdll").NtResumeProcess(wintypes.HANDLE(proc_handle))   # created suspended
    return job   # keep the handle alive until the child exits


def run_python(code: str, timeout_s: float = 10, memory_mb: int = 512, output_chars: int = 4000) -> dict:
    """Run code in the sandbox. Returns {"stdout", "stderr", "returncode", "timed_out"} (truncated)."""
    with tempfile.TemporaryDirectory(prefix="gb_sandbox_") as tmp:
        Path(tmp, "main.py").write_text(code, encoding="utf-8")
        boot = Path(tmp, "_boot.py")
        boot.write_text(BOOTSTRAP, encoding="utf-8")
        env = {"PYTHONIOENCODING": "utf-8", "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
               "PATH": os.path.dirname(sys.executable)}
        preexec = None
        if os.name != "nt":
            def preexec():
                import resource
                resource.setrlimit(resource.RLIMIT_AS, (memory_mb * 1024 * 1024,) * 2)
        # Base interpreter (a venv python.exe on Windows is a launcher that spawns a second process);
        # venv site-packages passed explicitly so sympy imports under -I.
        exe = getattr(sys, "_base_executable", None) or sys.executable
        flags = 0x4 if os.name == "nt" else 0          # CREATE_SUSPENDED: job limits apply before any code runs
        p = subprocess.Popen([exe, "-I", str(boot), tmp, *_site_dirs()], cwd=tmp, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                             preexec_fn=preexec, creationflags=flags)
        job = _limit_memory_windows(int(p._handle), memory_mb) if os.name == "nt" else None
        timed_out = False
        try:
            out, err = p.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            p.kill()
            out, err = p.communicate()
            timed_out = True
        if job is not None:
            import ctypes
            ctypes.WinDLL("kernel32").CloseHandle(job)
    dec = lambda b: b.decode("utf-8", "replace")
    stderr = dec(err)
    if timed_out:
        stderr = (stderr + f"\nTimeout: execution exceeded {timeout_s:g} seconds.").strip()
    return {"stdout": dec(out)[:output_chars], "stderr": stderr[:output_chars], "returncode": p.returncode,
            "timed_out": timed_out}


def tool_result_text(r: dict) -> str:
    s = r["stdout"]
    if r["stderr"]:
        s += ("\n" if s else "") + "[stderr]\n" + r["stderr"]
    return s or "(no output)"
