"""Safe relative file path management under the backend storage directory."""

from pathlib import Path

from app.core.config import BACKEND_ROOT
from app.core.exceptions import BadRequestError

DEFAULT_STORAGE_ROOT = BACKEND_ROOT / "storage"


def normalize_relative_path(relative_path: str) -> str:
    """Normalize a relative storage path using POSIX slashes and reject traversal."""
    cleaned = relative_path.strip().replace("\\", "/")
    if not cleaned or cleaned.startswith("/") or ":" in cleaned:
        raise BadRequestError("Storage path must be relative inside storage/.", code="INVALID_STORAGE_PATH")
    parts = [part for part in cleaned.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise BadRequestError("Path traversal is not allowed.", code="INVALID_STORAGE_PATH")
    return "/".join(parts)


def resolve_storage_path(relative_path: str, storage_root: Path = DEFAULT_STORAGE_ROOT) -> Path:
    """Resolve a safe relative path strictly within storage_root."""
    norm = normalize_relative_path(relative_path)
    root_resolved = storage_root.resolve()
    target = (root_resolved / norm).resolve()
    if not target.is_relative_to(root_resolved):
        raise BadRequestError("Resolved path escapes storage root.", code="INVALID_STORAGE_PATH")
    return target
