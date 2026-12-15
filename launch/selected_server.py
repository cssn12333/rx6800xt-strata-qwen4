"""Local-only handoff for the authenticated notebook API. No HTTP control routes."""
import _thread
import _winapi
import ctypes as C
import os
import re
import sys
import threading
from contextlib import contextmanager
from ctypes import wintypes as W


# Local\ events belong to this Windows session and disappear with their handles.
# An old ready file cannot target a new server, even if Windows reuses its PID.
_k = C.WinDLL('kernel32', use_last_error=True)
_k.CreateEventW.argtypes = (W.LPVOID, W.BOOL, W.BOOL, W.LPCWSTR)
_k.CreateEventW.restype = W.HANDLE
_k.OpenEventW.argtypes = (W.DWORD, W.BOOL, W.LPCWSTR)
_k.OpenEventW.restype = W.HANDLE
_k.SetEvent.argtypes = (W.HANDLE,)
_k.SetEvent.restype = W.BOOL


@contextmanager
def signals(pid, instance_id, *, create=False):
    if type(pid) is not int or pid <= 0 or not re.fullmatch('[0-9a-f]{32}', instance_id or ''):
        raise ValueError('API 实例标识无效。')
    handles = []
    try:
        for role in ('stop', 'busy'):
            name = f'Local\\StrataLocal-{pid}-{instance_id}-{role}'
            handle = (_k.CreateEventW(None, False, False, name) if create
                      else _k.OpenEventW(_winapi.SYNCHRONIZE | 2, False, name))
            if not handle:
                raise C.WinError(C.get_last_error())
            handles.append(handle)
            if create and C.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
                raise RuntimeError('重复的 API 实例。')
        yield handles
    finally:
        for handle in handles:
            _winapi.CloseHandle(handle)


def signal(handle):
    if not _k.SetEvent(handle):
        raise C.WinError(C.get_last_error())


def signalled(handle, timeout_ms):
    return _winapi.WaitForSingleObject(handle, timeout_ms) == _winapi.WAIT_OBJECT_0


def handler(svc, stop, busy, interrupt=_thread.interrupt_main):
    from api_only import inference_handler
    lock = threading.Lock()
    active = 0
    closing = False

    class Managed(inference_handler(svc)):
        # Count the full POST, including body read, engine queue and SSE streaming.
        def do_POST(self):
            nonlocal active
            with lock:
                reject = closing
                if not reject:
                    active += 1
            if reject:
                return self._json(503, {'error': {'message': 'Model switching'}}, retry_after=5)
            try:
                return super().do_POST()
            finally:
                with lock:
                    active -= 1

    def watch():
        nonlocal closing
        while signalled(stop, _winapi.INFINITE):
            with lock:
                if active:
                    signal(busy)
                    continue
                closing = True
            # Strata handles this exactly like Ctrl+C, including QUIT and ready cleanup.
            interrupt()
            return

    threading.Thread(target=watch, name='local-stop', daemon=True).start()
    return Managed


if __name__ == '__main__':
    from api_only import server
    from contextlib import ExitStack

    with ExitStack() as stack:
        def managed(svc):
            events = stack.enter_context(signals(os.getpid(), svc.instance_id, create=True))
            return handler(svc, *events)

        server.make_handler = managed
        sys.exit(server.main())
