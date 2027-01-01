"""kopt.obstacles stand-in: see kopt/__init__.py."""
from kopt import unavailable


def __getattr__(name):
    return unavailable('obstacles.' + name)
