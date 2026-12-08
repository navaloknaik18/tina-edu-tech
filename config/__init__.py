"""Configuration package for TINA AI.

Re-exports `Config` from the root `config.py` module so existing imports
(`from config import Config`) remain unchanged while sub-modules such as
`config.api_config` live cleanly under `config/`.
"""

import importlib.util
from pathlib import Path

_ROOT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.py"
_SPEC = importlib.util.spec_from_file_location("_tina_root_config", _ROOT_CONFIG_PATH)
_MODULE = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
_SPEC.loader.exec_module(_MODULE)

Config = _MODULE.Config
BASE_DIR = _MODULE.BASE_DIR

__all__ = ["Config", "BASE_DIR"]
