"""In-session control only. No persisted commands or recovery state."""
from contextlib import contextmanager
import os
import select
import signal
import sys
import threading


class BatchControl:
    def __init__(self):
        self.paused=threading.Event();self.stopped=threading.Event();self.pause_requests=0;self.resume_requests=0

    def pause(self) -> None:
        self.paused.set();self.pause_requests+=1

    def resume(self) -> None:
        self.paused.clear();self.resume_requests+=1

    def stop(self) -> None:self.stopped.set()


@contextmanager
def terminal_controls(control: BatchControl,enabled: bool = True):
    saved=None;original_signal=None;fd=None
    if threading.current_thread() is threading.main_thread():
        original_signal=signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT,lambda *_:control.stop())
    try:
        if enabled and sys.stdin.isatty():
            import termios,tty
            fd=sys.stdin.fileno();saved=termios.tcgetattr(fd);tty.setcbreak(fd)
        def poll():
            if fd is not None and select.select([fd],[],[],0)[0]:
                key=os.read(fd,1).lower()
                if key==b"p":control.pause()
                elif key==b"r":control.resume()
                elif key==b"q":control.stop()
        yield poll
    finally:
        if saved is not None:
            import termios
            termios.tcsetattr(fd,termios.TCSADRAIN,saved)
        if original_signal is not None:signal.signal(signal.SIGINT,original_signal)
