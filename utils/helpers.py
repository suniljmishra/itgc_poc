"""
General helper functions for file operations and path resolution.
"""
import os
from pathlib import Path


def base_name(name: str) -> str:
    """Extract the base filename from a path."""
    return Path(name).name.strip()


def resolve_path(p: str) -> str:
    """Resolve a file path, trying absolute and relative paths."""
    try:
        if p and os.path.isabs(p) and os.path.exists(p):
            return p
        if p and os.path.exists(p):
            return p
        alt = os.path.basename(p)
        if os.path.exists(alt):
            return alt
    except Exception:
        pass
    return p


def load_text_file(path: str) -> str:
    """Load text content from a file."""
    rp = resolve_path(path)
    try:
        with open(rp, "r", encoding="utf-8") as f:
            return f.read()
    except Exception as e:
        return f"[ERROR loading prompt at {rp}: {e}]"

