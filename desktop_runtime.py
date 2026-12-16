"""Desktop-only import optimization; runtime components/events stay unchanged."""
import importlib.abc
import importlib.machinery
import sys
from pathlib import Path


def _guard_typing_generation(module):
    original = getattr(module, 'create_or_modify_pyi', None)
    if not callable(original) or getattr(original, '_huiji_guard', False):
        return
    package = Path(module.__file__).resolve().parent

    def generate(component_class, *args, **kwargs):
        try:
            source = Path(module.inspect.getfile(component_class)).resolve()
            # Installed typing interfaces are for editors, not component runtime.
            # Custom components and missing interfaces keep Gradio's normal path.
            if source.is_relative_to(package) and source.with_suffix('.pyi').is_file():
                return
        except (OSError, TypeError, ValueError, AttributeError):
            pass
        return original(component_class, *args, **kwargs)

    generate._huiji_guard = True
    module.create_or_modify_pyi = generate


class _TypingImport(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname != 'gradio.component_meta':
            return None
        spec = importlib.machinery.PathFinder.find_spec(fullname, path)
        if spec is None or spec.loader is None:
            return None
        loader = spec.loader

        class Loader:
            def create_module(self, spec):
                return loader.create_module(spec)

            def exec_module(self, module):
                loader.exec_module(module)
                _guard_typing_generation(module)
                if finder in sys.meta_path:
                    sys.meta_path.remove(finder)

        finder = self
        spec.loader = Loader()
        return spec


def prepare_ui_imports():
    module = sys.modules.get('gradio.component_meta')
    if module is not None:
        _guard_typing_generation(module)
    elif not any(isinstance(finder, _TypingImport) for finder in sys.meta_path):
        sys.meta_path.insert(0, _TypingImport())
