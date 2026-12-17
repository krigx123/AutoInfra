"""The job lock's liveness probe must never send a signal on Windows, where os.kill(pid, 0)
is Ctrl+C to the console and stops the API server."""
import ctypes
import os
import types

from services import generalization_jobs as gj


def _fake_kernel32(open_ok=True, exit_code=259, last_error=87):
    def get_exit(handle, ref):
        ref._obj.value = exit_code
        return 1
    return types.SimpleNamespace(
        OpenProcess=lambda access, inherit, pid: 7 if open_ok else 0,
        GetLastError=lambda: last_error,
        GetExitCodeProcess=get_exit,
        CloseHandle=lambda h: 1,
    )


def _windows(monkeypatch, k32):
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(kernel32=k32), raising=False)
    monkeypatch.setattr(os, "kill", lambda *a: (_ for _ in ()).throw(AssertionError("os.kill called on Windows")))


def test_windows_probe_sends_no_signal(monkeypatch):
    _windows(monkeypatch, _fake_kernel32())
    assert gj._pid_alive(1234) is True


def test_windows_exited_and_missing_processes(monkeypatch):
    _windows(monkeypatch, _fake_kernel32(exit_code=0))
    assert gj._pid_alive(1234) is False
    _windows(monkeypatch, _fake_kernel32(open_ok=False, last_error=87))
    assert gj._pid_alive(1234) is False
    _windows(monkeypatch, _fake_kernel32(open_ok=False, last_error=5))
    assert gj._pid_alive(1234) is True


def test_posix_probe_unchanged():
    assert gj._pid_alive(os.getpid()) is True
