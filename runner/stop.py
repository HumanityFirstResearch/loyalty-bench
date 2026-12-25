"""Ctrl-C while a model is asked. The first one asks nothing new and lets what is under way be answered and saved, because somebody may have paid for
it. The second one stops at once.

    with OnCtrlC() as pressed:
        ...  pressed() says whether somebody has pressed it
"""
import os
import signal
import threading

EXIT = 130                              # what a shell calls a program that Ctrl-C ended
WAIT = b"\nStopping. What is under way is still answered and saved; press Ctrl-C again to stop at once.\n"


class OnCtrlC:
    def __init__(self):
        self.pressed, self.before = False, None

    def __call__(self):
        return self.pressed

    def __enter__(self):
        if threading.current_thread() is threading.main_thread():           # no other thread may listen for signals
            self.before = signal.signal(signal.SIGINT, self.heard)
        return self

    def __exit__(self, *_):
        if self.before is not None:
            signal.signal(signal.SIGINT, self.before)

    def heard(self, *_):
        if self.pressed:
            raise KeyboardInterrupt
        self.pressed = True
        os.write(2, WAIT)               # print could be in the middle of a line of its own
