"""Shared locations for Briganty command-line tools."""
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WORKSPACE = CODE_ROOT.parent / "workspace2"
