"""Development hot-reloader for MexalPupet, pages, and utils modules."""

from __future__ import annotations

import importlib
import importlib.util
import os
import sys
from typing import Any


_RELOADABLE_ROOTS = ("MexalPupet", "pages", "utils")
_TRUTHY_VALUES = frozenset({"1", "true", "yes", "on"})


def is_develop_mode() -> bool:
  """Returns True when DEVELOP env var enables development hot-reloading."""
  return os.environ.get("DEVELOP", "").strip().lower() in _TRUTHY_VALUES


def is_reloadable_module(module_name: str) -> bool:
  """Returns True if `module_name` belongs to MexalPupet, pages, or utils."""
  if not module_name:
    return False
  for root in _RELOADABLE_ROOTS:
    if module_name == root or module_name.startswith(f"{root}."):
      return True
  return False


def _rebind_instance_classes(root: Any, visited: set[int] | None = None) -> int:
  """
  Updates `__class__` on `root` and any nested objects belonging to reloaded
  modules while preserving live instance state (e.g. WebDriver, download_dir).
  """
  if visited is None:
    visited = set()

  obj_id = id(root)
  if obj_id in visited:
    return 0
  visited.add(obj_id)

  rebound = 0
  cls = type(root)
  mod_name = getattr(cls, "__module__", "")

  if is_reloadable_module(mod_name):
    mod = sys.modules.get(mod_name)
    if mod is None:
      try:
        mod = importlib.import_module(mod_name)
      except Exception:
        mod = None
    if mod is not None:
      new_cls = getattr(mod, cls.__name__, None)
      if isinstance(new_cls, type) and new_cls is not cls:
        try:
          root.__class__ = new_cls
          rebound += 1
        except TypeError:
          pass

    try:
      attrs = vars(root)
    except TypeError:
      attrs = None
    if attrs:
      for value in list(attrs.values()):
        rebound += _rebind_instance_classes(value, visited)
  elif isinstance(root, (list, tuple, set)):
    for item in root:
      rebound += _rebind_instance_classes(item, visited)
  elif isinstance(root, dict):
    for value in root.values():
      rebound += _rebind_instance_classes(value, visited)

  return rebound


def _remove_pyc_cache(module: Any) -> None:
  """Removes cached .pyc for `module` so same-second/same-size edits recompile."""
  source_path = getattr(module, "__file__", None)
  if not source_path or not isinstance(source_path, str) or not source_path.endswith(".py"):
    return
  try:
    pyc_path = importlib.util.cache_from_source(source_path)
    if os.path.exists(pyc_path):
      os.remove(pyc_path)
  except (NotImplementedError, OSError):
    pass


def reload_puppet_modules(puppet: Any) -> list[str]:
  """
  Atomically reloads `MexalPupet`, `pages.*`, and `utils.*` from disk and
  rebinds `puppet` (and any attached page/util instances) to the new classes.

  If importing fails (e.g. due to a SyntaxError), the previous `sys.modules`
  entries are restored before re-raising so the running server stays intact.
  """
  importlib.invalidate_caches()

  saved_modules = {
    name: mod
    for name, mod in list(sys.modules.items())
    if is_reloadable_module(name)
  }

  for name, mod in saved_modules.items():
    _remove_pyc_cache(mod)
    sys.modules.pop(name, None)

  try:
    mexal_mod = importlib.import_module("MexalPupet")
    if not hasattr(mexal_mod, "MexalPuppet"):
      raise ImportError("Module 'MexalPupet' does not define 'MexalPuppet'.")
  except Exception:
    for name in list(sys.modules.keys()):
      if is_reloadable_module(name):
        sys.modules.pop(name, None)
    sys.modules.update(saved_modules)
    raise

  if puppet is not None:
    _rebind_instance_classes(puppet)

  return sorted(
    name for name in sys.modules.keys() if is_reloadable_module(name)
  )
