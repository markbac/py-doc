"""The old import name of ``techwright``. Use ``techwright`` in new code.

``import py_doc`` and ``import py_doc.<module>`` give the ``techwright`` modules themselves.
"""

import importlib
import importlib.abc
import importlib.util
import sys

import techwright


class _Alias(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Finds ``py_doc.<module>`` as the module ``techwright.<module>``."""

    def find_spec(self, name, path=None, target=None):
        if name.startswith("py_doc."):
            return importlib.util.spec_from_loader(name, self)
        return None

    def create_module(self, spec):
        module = importlib.import_module("techwright" + spec.name[len("py_doc") :])
        spec.loader_state = module.__spec__
        return module

    def exec_module(self, module):
        module.__spec__ = module.__spec__.loader_state  # the import system set the alias's spec: put back its own


sys.meta_path.insert(0, _Alias())
sys.modules[__name__] = techwright
