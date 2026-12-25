"""python3 -m runner get | trial | run | score | table | compare | habits"""
import os
import sys

from . import stop
from .cli import main

code = main()
if code == stop.EXIT:                   # a second Ctrl-C: questions that still wait for a server would hold the program for minutes
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
sys.exit(code)
