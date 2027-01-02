"""Stand-in for numba in the unit tests: njit runs the plain Python function. Like a compiled function's return
value, the result comes back with numpy scalars boxed as Python numbers (numba returns int/float, not np.int64)."""
import functools

import numpy as np


def _box(v):
    if isinstance(v, np.generic):
        return v.item()
    if isinstance(v, (list, tuple)):
        return type(v)(_box(x) for x in v)
    return v


def njit(*args, **_options):
    """@njit, @njit(cache=True): the function itself, with its result boxed"""
    def wrap(f):
        @functools.wraps(f)
        def call(*a, **k):
            return _box(f(*a, **k))
        return call
    if len(args) == 1 and callable(args[0]):
        return wrap(args[0])
    return wrap
