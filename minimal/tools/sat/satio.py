"""Confined I/O for the sat/ scripts: ../pathguard.py's checks, re-exported so a script needs one import line
(`import satio as pg`; the script's own directory is on sys.path when it runs)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pathguard import bounded, path, read_json, read_text, write_json, write_text, word

__all__ = ['bounded', 'path', 'read_json', 'read_text', 'write_json', 'write_text', 'word']
