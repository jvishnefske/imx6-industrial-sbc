"""Import-only stand-in for the kopt board library (not installed where the unit tests run).

The periph/ tools import kopt at the top. The unit tests only exercise what those tools do before they touch kopt
(their command-line checks), so every kopt function here fails loudly if a test ever reaches it."""


def unavailable(name):
    def call(*_args, **_kwargs):
        raise AssertionError(f'kopt.{name} is not available in the unit tests')
    return call
