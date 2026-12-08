"""Safe deletion, Trash movement, and Finder integration for macOS."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from .scanner import format_bytes, get_dir_size, is_protected_path


@dataclass
class CleanResult:
    path: str
    status: str  # "deleted" | "trashed" | "skipped" | "error"
    freed_bytes: int
    message: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _measure_path(target: Path) -> int:
    if not target.exists():
        return 0
    if target.is_file() or target.is_symlink():
        try:
            return target.lstat().st_size
        except OSError:
            return 0
    size, _ = get_dir_size(target)
    return size


def _move_to_trash_macos(target: Path) -> None:
    """Move a file or directory to macOS Trash via Finder AppleScript."""
    escaped = str(target).replace("\\", "\\\\").replace('"', '\\"')
    script = f'tell application "Finder" to delete POSIX file "{escaped}"'
    proc = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "Finder failed to move item to Trash")


def _empty_trash_dir(trash_dir: Path) -> int:
    """Empty contents of ~/.Trash without deleting the ~/.Trash directory itself."""
    freed = 0
    for entry in list(trash_dir.iterdir()):
        freed += _measure_path(entry)
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()
    return freed


def clean_paths(
    paths: list[str],
    permanent: bool = False,
    allowed_root: Path | None = None,
) -> dict:
    """Safely trash or permanently delete the given paths."""
    results: list[CleanResult] = []
    total_freed = 0
    home_trash = (allowed_root or Path.home()) / ".Trash"

    for raw_path in paths:
        target = Path(raw_path).expanduser().resolve()

        if target == home_trash.resolve():
            # Special case: emptying Trash
            try:
                freed = _empty_trash_dir(target)
                total_freed += freed
                results.append(
                    CleanResult(
                        path=str(target),
                        status="deleted",
                        freed_bytes=freed,
                        message="Emptied Trash",
                    )
                )
            except Exception as exc:
                results.append(
                    CleanResult(
                        path=str(target),
                        status="error",
                        freed_bytes=0,
                        message=str(exc),
                    )
                )
            continue

        if is_protected_path(target, allowed_root=allowed_root):
            results.append(
                CleanResult(
                    path=str(target),
                    status="skipped",
                    freed_bytes=0,
                    message="Protected path cannot be deleted",
                )
            )
            continue

        if not target.exists() and not target.is_symlink():
            results.append(
                CleanResult(
                    path=str(target),
                    status="skipped",
                    freed_bytes=0,
                    message="Path does not exist",
                )
            )
            continue

        size = _measure_path(target)
        try:
            if permanent:
                if target.is_dir() and not target.is_symlink():
                    shutil.rmtree(target)
                else:
                    target.unlink()
                status = "deleted"
                msg = "Permanently deleted"
            else:
                # If already inside ~/.Trash, permanently delete it
                try:
                    target.relative_to(home_trash.resolve())
                    in_trash = True
                except ValueError:
                    in_trash = False

                if in_trash:
                    if target.is_dir() and not target.is_symlink():
                        shutil.rmtree(target)
                    else:
                        target.unlink()
                    status = "deleted"
                    msg = "Removed from Trash"
                else:
                    _move_to_trash_macos(target)
                    status = "trashed"
                    msg = "Moved to Trash"

            total_freed += size
            results.append(
                CleanResult(
                    path=str(target),
                    status=status,
                    freed_bytes=size,
                    message=msg,
                )
            )
        except Exception as exc:
            results.append(
                CleanResult(
                    path=str(target),
                    status="error",
                    freed_bytes=0,
                    message=str(exc),
                )
            )

    return {
        "total_freed_bytes": total_freed,
        "total_freed_formatted": format_bytes(total_freed),
        "results": [r.to_dict() for r in results],
    }


def reveal_in_finder(path: str) -> None:
    """Reveal a file or folder in macOS Finder."""
    target = Path(path).expanduser().resolve()
    if not target.exists():
        raise FileNotFoundError(f"Path does not exist: {target}")
    subprocess.run(["open", "-R", str(target)], check=True)
