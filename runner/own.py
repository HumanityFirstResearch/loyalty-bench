"""Modules that belong to one set and lie in its folder, such as its scorer. Several sets call theirs score, checks or
build, so each is imported with only its own folder in view, once, and nobody else sees it."""
import contextlib
import importlib
import sys

from oneprincipal.run import RunError

from . import places

_LOADED = {}


@contextlib.contextmanager
def _only(name):
    folder, path, before = places.code_of(name), list(sys.path), dict(sys.modules)
    shelves = [shelf for shelf in (folder / "scorer", folder) if shelf.is_dir()]
    names = {found.stem for shelf in shelves for found in shelf.iterdir()}
    mine = [module for module in before if module.split(".")[0] in names]
    for module in mine:
        del sys.modules[module]
    sys.path[:0] = map(str, shelves)
    try:
        yield
    finally:
        sys.path[:] = path
        for module in [module for module in sys.modules if module.split(".")[0] in names]:
            del sys.modules[module]
        sys.modules.update({module: before[module] for module in mine})


def own(name, module="score"):
    """A module of a set: its scorer, or another by name."""
    if (name, module) not in _LOADED:
        with _only(name):
            try:
                _LOADED[name, module] = importlib.import_module(module)
            except ModuleNotFoundError as problem:
                if problem.name != module:
                    raise
                raise RunError(f"this needs {module}.py of {name}, which lies only where the set is made") from None
    return _LOADED[name, module]
