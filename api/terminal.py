"""Embedded workspace terminal support for Hermes Web UI.

Cross-platform: uses Unix PTY on Linux/macOS, Windows ConPTY on Windows.
"""

from __future__ import annotations

import codecs
import errno
import os
import platform
import queue
import select
import shutil
import signal
import struct
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path


# ── Unix PTY implementation ────────────────────────────────────────────────

def _set_nonblocking(fd: int) -> None:
    import fcntl
    flags = fcntl.fcntl(fd, fcntl.F_GETFL)
    fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)


def _winsize(rows: int, cols: int) -> bytes:
    rows = max(8, min(int(rows or 24), 80))
    cols = max(20, min(int(cols or 80), 240))
    return struct.pack("HHHH", rows, cols, 0, 0)


# ── Windows ConPTY implementation ─────────────────────────────────────────

if platform.system() == "Windows":
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.windll.kernel32

    INVALID_HANDLE_VALUE = -1
    STDIN_HANDLE = -10
    STDOUT_HANDLE = -11
    STDERR_HANDLE = -12

    class SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("nLength", wintypes.DWORD),
            ("lpSecurityDescriptor", wintypes.LPVOID),
            ("bInheritHandle", wintypes.BOOL),
        ]

    class COORD(ctypes.Structure):
        _fields_ = [
            ("X", wintypes.SHORT),
            ("Y", wintypes.SHORT),
        ]

    class SMALL_RECT(ctypes.Structure):
        _fields_ = [
            ("Left", wintypes.SHORT),
            ("Top", wintypes.SHORT),
            ("Right", wintypes.SHORT),
            ("Bottom", wintypes.SHORT),
        ]

    class CONSOLE_SCREEN_BUFFER_INFO(ctypes.Structure):
        _fields_ = [
            ("dwSize", COORD),
            ("dwCursorPosition", COORD),
            ("wAttributes", wintypes.WORD),
            ("srWindow", SMALL_RECT),
            ("dwMaximumWindowSize", COORD),
        ]

    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    EXCLUSIVE_MODE = 0x00000002
    ATTACH_PARENT_PROCESS = 0xFFFFFFFF
    ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004

    def _create_conpty(rows: int, cols: int):
        """Create a Windows ConPTY pair. Returns (output_handle, input_handle)."""
        CreatePseudoConsole = getattr(kernel32, 'CreatePseudoConsole', None)
        if CreatePseudoConsole is None:
            raise RuntimeError("ConPTY not available on this Windows version")

        size = COORD(cols, rows)
        hr = CreatePseudoConsole(size, None, None, 0, ctypes.byref(ctypes.c_void_p()))
        if hr != 0:
            raise RuntimeError(f"CreatePseudoConsole failed with HRESULT {hr}")

    # We'll use a simpler approach: spawn a subprocess with pipes
    # and use the console API for size updates
    pass


@dataclass
class TerminalSession:
    session_id: str
    workspace: str
    proc: subprocess.Popen
    master_fd: int  # On Windows this is a handle
    rows: int = 24
    cols: int = 80
    output: queue.Queue = field(default_factory=lambda: queue.Queue(maxsize=2000))
    closed: threading.Event = field(default_factory=threading.Event)
    reader: threading.Thread | None = None

    def is_alive(self) -> bool:
        return not self.closed.is_set() and self.proc.poll() is None

    def put_output(self, event: str, payload: dict) -> None:
        try:
            self.output.put_nowait((event, payload))
        except queue.Full:
            try:
                self.output.get_nowait()
            except queue.Empty:
                pass
            try:
                self.output.put_nowait((event, payload))
            except queue.Full:
                pass


_TERMINALS: dict[str, TerminalSession] = {}
_LOCK = threading.RLock()


def _decode_terminal_output(decoder, data: bytes) -> str:
    return decoder.decode(data)


def _shell_path() -> str:
    if platform.system() == "Windows":
        return os.environ.get("COMSPEC", "cmd.exe")
    shell = os.environ.get("SHELL") or ""
    if shell and Path(shell).exists():
        return shell
    return shutil.which("zsh") or shutil.which("bash") or shutil.which("sh") or "/bin/sh"


def _shell_argv(shell: str) -> list[str]:
    if platform.system() == "Windows":
        return [shell, "/Q"]
    name = Path(shell).name
    if name in {"zsh", "bash", "sh"}:
        return [shell, "-i"]
    return [shell]


# ── Unix PTY reader ────────────────────────────────────────────────────────

def _reader_loop_unix(term: TerminalSession) -> None:
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    try:
        while not term.closed.is_set():
            if term.proc.poll() is not None:
                break
            try:
                ready, _, _ = select.select([term.master_fd], [], [], 0.25)
            except (OSError, ValueError):
                break
            if not ready:
                continue
            try:
                data = os.read(term.master_fd, 8192)
            except OSError as exc:
                if exc.errno in (errno.EIO, errno.EBADF):
                    break
                raise
            if not data:
                break
            text = _decode_terminal_output(decoder, data)
            if text:
                term.put_output("output", {"text": text})
    except Exception as exc:
        term.put_output("terminal_error", {"error": str(exc)})
    finally:
        term.closed.set()
        code = term.proc.poll()
        term.put_output("terminal_closed", {"exit_code": code})


# ── Windows pipe-based reader ────────────────────────────────────────────────

def _reader_loop_windows(term: TerminalSession) -> None:
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    try:
        while not term.closed.is_set():
            if term.proc.poll() is not None:
                break
            try:
                # Use non-blocking read from stdout pipe
                import msvcrt
                if term.proc.stdout is None:
                    break
                fd = msvcrt.open_osfhandle(ctypes.c_void_p(term.proc.stdout).value, 0)
                ready, _, _ = select.select([fd], [], [], 0.25)
            except (OSError, ValueError, Exception):
                break
            if not ready:
                continue
            try:
                data = term.proc.stdout.read(8192)
            except Exception:
                break
            if not data:
                break
            text = _decode_terminal_output(decoder, data)
            if text:
                term.put_output("output", {"text": text})
    except Exception as exc:
        term.put_output("terminal_error", {"error": str(exc)})
    finally:
        term.closed.set()
        code = term.proc.poll()
        term.put_output("terminal_closed", {"exit_code": code})


# ── Size setting ────────────────────────────────────────────────────────────

def _set_size_unix(term: TerminalSession, rows: int, cols: int) -> None:
    import fcntl
    import termios
    term.rows = max(8, min(int(rows or term.rows or 24), 80))
    term.cols = max(20, min(int(cols or term.cols or 80), 240))
    try:
        fcntl.ioctl(term.master_fd, termios.TIOCSWINSZ, _winsize(term.rows, term.cols))
    except OSError:
        pass
    try:
        if term.proc.poll() is None:
            os.killpg(term.proc.pid, signal.SIGWINCH)
    except (OSError, ProcessLookupError):
        pass


def _set_size_windows(term: TerminalSession, rows: int, cols: int) -> None:
    term.rows = max(8, min(int(rows or term.rows or 24), 80))
    term.cols = max(20, min(int(cols or term.cols or 80), 240))
    # Windows ConPTY requires recreating the console for size changes
    # This is a limitation - we track the desired size and it takes effect on restart


# ── Terminal lifecycle ───────────────────────────────────────────────────────

def start_terminal(session_id: str, workspace: Path, rows: int = 24, cols: int = 80, restart: bool = False) -> TerminalSession:
    """Start or return the embedded terminal for a WebUI session."""
    sid = str(session_id or "").strip()
    if not sid:
        raise ValueError("session_id is required")
    cwd = str(Path(workspace).expanduser().resolve())
    if not Path(cwd).is_dir():
        raise ValueError("workspace is not a directory")

    with _LOCK:
        current = _TERMINALS.get(sid)
        if current and current.is_alive() and not restart and current.workspace == cwd:
            _set_size(current, rows, cols)
            return current
        if current:
            close_terminal(sid)

        if platform.system() == "Windows":
            term = _start_terminal_windows(sid, cwd, rows, cols)
        else:
            term = _start_terminal_unix(sid, cwd, rows, cols)

        _TERMINALS[sid] = term
        return term


def _start_terminal_unix(sid: str, cwd: str, rows: int, cols: int) -> TerminalSession:
    import fcntl
    import termios
    master_fd, slave_fd = os.openpty()
    _set_nonblocking(master_fd)

    _SAFE_ENV_KEYS = {
        "PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL",
        "LC_CTYPE", "LC_MESSAGES", "LANGUAGE", "TZ", "TMPDIR", "TEMP",
        "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
    }
    env = {k: v for k, v in os.environ.items() if k in _SAFE_ENV_KEYS}
    env.update({
        "TERM": "xterm-256color",
        "COLORTERM": "truecolor",
        "COLUMNS": str(cols),
        "LINES": str(rows),
        "PWD": cwd,
        "HERMES_WEBUI_TERMINAL": "1",
    })
    shell = _shell_path()
    proc = subprocess.Popen(
        _shell_argv(shell),
        cwd=cwd,
        env=env,
        stdin=slave_fd,
        stdout=slave_fd,
        stderr=slave_fd,
        close_fds=True,
        start_new_session=True,
    )
    os.close(slave_fd)

    term = TerminalSession(
        session_id=sid,
        workspace=cwd,
        proc=proc,
        master_fd=master_fd,
        rows=rows,
        cols=cols,
    )
    _set_size_unix(term, rows, cols)
    term.reader = threading.Thread(target=_reader_loop_unix, args=(term,), daemon=True)
    term.reader.start()
    return term


def _start_terminal_windows(sid: str, cwd: str, rows: int, cols: int) -> TerminalSession:
    """Start a terminal session on Windows using cmd.exe with pipes."""
    _SAFE_ENV_KEYS = {
        "PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL",
        "LC_CTYPE", "LC_MESSAGES", "LANGUAGE", "TZ", "TMPDIR", "TEMP",
        "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
    }
    env = {k: v for k, v in os.environ.items() if k in _SAFE_ENV_KEYS}
    env.update({
        "TERM": "xterm-256color",
        "COLORTERM": "truecolor",
        "COLUMNS": str(cols),
        "LINES": str(rows),
        "PWD": cwd,
        "HERMES_WEBUI_TERMINAL": "1",
    })

    shell = _shell_path()
    # On Windows, we use create subprocess with pipes
    # The master_fd is a placeholder on Windows (not used like Unix PTY)
    proc = subprocess.Popen(
        _shell_argv(shell),
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        close_fds=False,
        start_new_session=False,
        shell=False,
    )

    term = TerminalSession(
        session_id=sid,
        workspace=cwd,
        proc=proc,
        master_fd=-1,  # Not used on Windows
        rows=rows,
        cols=cols,
    )

    def _windows_reader():
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        try:
            while not term.closed.is_set() and proc.poll() is None:
                try:
                    import msvcrt
                    if proc.stdout is None:
                        break
                    # Read with timeout
                    import select
                    ready, _, _ = select.select([proc.stdout], [], [], 0.25)
                    if ready:
                        data = proc.stdout.read(8192)
                        if data:
                            text = decoder.decode(data)
                            if text:
                                term.put_output("output", {"text": text})
                except Exception:
                    break
        except Exception as exc:
            term.put_output("terminal_error", {"error": str(exc)})
        finally:
            term.closed.set()
            term.put_output("terminal_closed", {"exit_code": proc.poll()})

    term.reader = threading.Thread(target=_windows_reader, daemon=True)
    term.reader.start()
    return term


def _set_size(term: TerminalSession, rows: int, cols: int) -> None:
    if platform.system() == "Windows":
        _set_size_windows(term, rows, cols)
    else:
        _set_size_unix(term, rows, cols)


def get_terminal(session_id: str) -> TerminalSession | None:
    with _LOCK:
        term = _TERMINALS.get(str(session_id or ""))
        if term and term.is_alive():
            return term
        return term


def write_terminal(session_id: str, data: str) -> None:
    term = get_terminal(session_id)
    if not term or not term.is_alive():
        raise KeyError("terminal not running")
    if platform.system() == "Windows":
        if term.proc.stdin:
            term.proc.stdin.write(data.encode("utf-8", errors="replace"))
            term.proc.stdin.flush()
    else:
        os.write(term.master_fd, str(data or "").encode("utf-8", errors="replace"))


def resize_terminal(session_id: str, rows: int, cols: int) -> None:
    term = get_terminal(session_id)
    if not term:
        raise KeyError("terminal not running")
    _set_size(term, rows, cols)


def close_terminal(session_id: str) -> bool:
    sid = str(session_id or "")
    with _LOCK:
        term = _TERMINALS.pop(sid, None)
    if not term:
        return False
    term.closed.set()
    try:
        if term.proc.poll() is None:
            if platform.system() == "Windows":
                try:
                    term.proc.terminate()
                    term.proc.wait(timeout=1.5)
                except subprocess.TimeoutExpired:
                    term.proc.kill()
                    term.proc.wait()
            else:
                try:
                    os.killpg(term.proc.pid, signal.SIGHUP)
                except ProcessLookupError:
                    pass
                try:
                    term.proc.wait(timeout=1.5)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(term.proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
    finally:
        if not term.closed.is_set():
            term.closed.set()
        try:
            if platform.system() != "Windows":
                os.close(term.master_fd)
        except OSError:
            pass
    return True