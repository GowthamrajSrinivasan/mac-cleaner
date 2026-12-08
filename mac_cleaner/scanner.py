"""Fast macOS storage scanner for service caches, large files, and folder sizes."""

from __future__ import annotations

import os
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable

HOME = Path.home()

# Paths that must never be deleted directly by the cleaner.
PROTECTED_PATHS = {
    Path("/"),
    Path("/System"),
    Path("/Library"),
    Path("/Applications"),
    Path("/Users"),
    Path("/bin"),
    Path("/sbin"),
    Path("/usr"),
    Path("/var"),
    Path("/etc"),
    Path("/private"),
    HOME,
    HOME / "Library",
    HOME / "Desktop",
    HOME / "Documents",
    HOME / "Downloads",
    HOME / "Applications",
}

FILE_TYPE_GROUPS = {
    "video": {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"},
    "archive": {".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar", ".dmg", ".pkg", ".iso"},
    "image": {".png", ".jpg", ".jpeg", ".heic", ".raw", ".psd", ".tiff", ".webp"},
    "audio": {".mp3", ".wav", ".flac", ".aac", ".m4a", ".aiff"},
    "dev": {".o", ".a", ".dylib", ".ipa", ".apk", ".xcarchive", ".vmdk", ".qcow2", ".sqlite", ".db"},
}


@dataclass
class ScanItem:
    name: str
    path: str
    size_bytes: int
    is_dir: bool
    modified_at: float
    file_type: str = "other"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ServiceCategory:
    id: str
    name: str
    description: str
    safety: str  # "safe" | "review" | "caution"
    total_bytes: int = 0
    item_count: int = 0
    items: list[ScanItem] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["items"] = [item.to_dict() for item in self.items]
        return data


def format_bytes(size: int) -> str:
    """Format byte count into a human-readable string."""
    if size < 1024:
        return f"{size} B"
    units = ["KB", "MB", "GB", "TB"]
    value = float(size)
    for unit in units:
        value /= 1024.0
        if value < 1024.0 or unit == units[-1]:
            return f"{value:.2f} {unit}"
    return f"{size} B"


def classify_extension(path: Path) -> str:
    ext = path.suffix.lower()
    for group, exts in FILE_TYPE_GROUPS.items():
        if ext in exts:
            return group
    return "other"


def is_protected_path(target: Path, allowed_root: Path | None = None) -> bool:
    """Return True if target is a critical system or root user directory."""
    resolved = target.expanduser().resolve()
    if resolved in {p.expanduser().resolve() for p in PROTECTED_PATHS}:
        return True
    # Keep cleanup scoped to allowed_root (defaults to user's home directory) for safety.
    root_resolved = (allowed_root or HOME).expanduser().resolve()
    if resolved == root_resolved:
        return True
    try:
        resolved.relative_to(root_resolved)
    except ValueError:
        return True
    return False


def _actual_file_bytes(stat: os.stat_result) -> int:
    """Return actual allocated disk bytes for sparse/APFS files when available."""
    if hasattr(stat, "st_blocks") and stat.st_size >= 1024 * 1024 and stat.st_blocks > 0:
        allocated = stat.st_blocks * 512
        if allocated < stat.st_size:
            return allocated
    return stat.st_size


def get_dir_size(path: Path, max_depth: int | None = None) -> tuple[int, int]:
    """Return (total_bytes, file_count) for a directory using fast os.scandir."""
    total_bytes = 0
    file_count = 0
    stack: list[tuple[Path, int]] = [(path, 0)]

    while stack:
        current, depth = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_file(follow_symlinks=False):
                            stat = entry.stat(follow_symlinks=False)
                            total_bytes += _actual_file_bytes(stat)
                            file_count += 1
                        elif entry.is_dir(follow_symlinks=False):
                            if max_depth is None or depth < max_depth:
                                stack.append((Path(entry.path), depth + 1))
                    except (OSError, PermissionError):
                        continue
        except (OSError, PermissionError):
            continue

    return total_bytes, file_count


def get_disk_overview(mount_point: str = "/") -> dict:
    """Return overall disk usage statistics."""
    usage = shutil.disk_usage(mount_point)
    used = usage.total - usage.free
    used_percent = round((used / usage.total) * 100, 1) if usage.total else 0.0
    return {
        "mount_point": mount_point,
        "total_bytes": usage.total,
        "used_bytes": used,
        "free_bytes": usage.free,
        "used_percent": used_percent,
        "total_formatted": format_bytes(usage.total),
        "used_formatted": format_bytes(used),
        "free_formatted": format_bytes(usage.free),
    }


def _scan_subitems(paths: Iterable[Path], min_bytes: int = 1024 * 1024) -> tuple[int, list[ScanItem]]:
    """Scan immediate children of given directories (or files themselves)."""
    items: list[ScanItem] = []
    total = 0

    for base in paths:
        if not base.exists():
            continue
        if base.is_file():
            try:
                stat = base.stat()
                total += stat.st_size
                if stat.st_size >= min_bytes:
                    items.append(
                        ScanItem(
                            name=base.name,
                            path=str(base),
                            size_bytes=stat.st_size,
                            is_dir=False,
                            modified_at=stat.st_mtime,
                            file_type=classify_extension(base),
                        )
                    )
            except OSError:
                pass
            continue

        try:
            with os.scandir(base) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        entry_path = Path(entry.path)
                        if entry.is_file(follow_symlinks=False):
                            stat = entry.stat(follow_symlinks=False)
                            size = stat.st_size
                            mtime = stat.st_mtime
                            is_dir = False
                        elif entry.is_dir(follow_symlinks=False):
                            size, _ = get_dir_size(entry_path)
                            mtime = entry.stat(follow_symlinks=False).st_mtime
                            is_dir = True
                        else:
                            continue

                        total += size
                        if size >= min_bytes:
                            items.append(
                                ScanItem(
                                    name=entry.name,
                                    path=str(entry_path),
                                    size_bytes=size,
                                    is_dir=is_dir,
                                    modified_at=mtime,
                                    file_type="folder" if is_dir else classify_extension(entry_path),
                                )
                            )
                    except (OSError, PermissionError):
                        continue
        except (OSError, PermissionError):
            continue

    items.sort(key=lambda x: x.size_bytes, reverse=True)
    return total, items


def _scan_matching_files(
    directories: Iterable[Path], extensions: set[str], min_bytes: int = 1024 * 1024
) -> tuple[int, list[ScanItem]]:
    """Find files matching given extensions in top-level or nested directories."""
    items: list[ScanItem] = []
    total = 0
    for directory in directories:
        if not directory.exists():
            continue
        try:
            with os.scandir(directory) as it:
                for entry in it:
                    try:
                        if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                            continue
                        p = Path(entry.path)
                        if p.suffix.lower() not in extensions:
                            continue
                        stat = entry.stat(follow_symlinks=False)
                        total += stat.st_size
                        if stat.st_size >= min_bytes:
                            items.append(
                                ScanItem(
                                    name=entry.name,
                                    path=str(p),
                                    size_bytes=stat.st_size,
                                    is_dir=False,
                                    modified_at=stat.st_mtime,
                                    file_type=classify_extension(p),
                                )
                            )
                    except (OSError, PermissionError):
                        continue
        except (OSError, PermissionError):
            continue

    items.sort(key=lambda x: x.size_bytes, reverse=True)
    return total, items


def scan_service_categories(home: Path | None = None) -> list[ServiceCategory]:
    """Scan common macOS service caches, dev bloat, logs, and installers."""
    h = home or HOME
    specs = [
        {
            "id": "user_caches",
            "name": "App & Browser Caches",
            "description": "Temporary cache files in ~/Library/Caches. Apps recreate these as needed.",
            "safety": "safe",
            "paths": [h / "Library/Caches"],
            "min_bytes": 5 * 1024 * 1024,
        },
        {
            "id": "logs",
            "name": "Application & System Logs",
            "description": "Diagnostic reports and log files in ~/Library/Logs.",
            "safety": "safe",
            "paths": [h / "Library/Logs"],
            "min_bytes": 1024 * 1024,
        },
        {
            "id": "xcode",
            "name": "Xcode & iOS Simulators",
            "description": "DerivedData, Archives, and CoreSimulator caches that grow to tens of GB.",
            "safety": "safe",
            "paths": [
                h / "Library/Developer/Xcode/DerivedData",
                h / "Library/Developer/Xcode/Archives",
                h / "Library/Developer/Xcode/iOS DeviceSupport",
                h / "Library/Developer/CoreSimulator/Caches",
                h / "Library/Developer/CoreSimulator/Devices",
            ],
            "min_bytes": 5 * 1024 * 1024,
        },
        {
            "id": "dev_packages",
            "name": "Package Manager Caches",
            "description": "Cached packages for npm, yarn, pnpm, pip, uv, Homebrew, Cargo, Gradle, and Maven.",
            "safety": "safe",
            "paths": [
                h / ".npm",
                h / ".yarn/cache",
                h / "Library/pnpm/store",
                h / ".cache/pip",
                h / "Library/Caches/pip",
                h / "Library/Caches/uv",
                h / "Library/Caches/Homebrew",
                h / ".cargo/registry/cache",
                h / ".gradle/caches",
                h / ".m2/repository",
            ],
            "min_bytes": 5 * 1024 * 1024,
        },
        {
            "id": "trash",
            "name": "Trash",
            "description": "Files already moved to ~/.Trash still occupying disk space.",
            "safety": "safe",
            "paths": [h / ".Trash"],
            "min_bytes": 1024 * 1024,
        },
        {
            "id": "installers",
            "name": "Disk Images & Installers",
            "description": "Downloaded .dmg, .pkg, .iso, and .zip installers in Downloads and Desktop.",
            "safety": "review",
            "extensions": {".dmg", ".pkg", ".iso"},
            "paths": [h / "Downloads", h / "Desktop"],
            "min_bytes": 5 * 1024 * 1024,
        },
        {
            "id": "app_support",
            "name": "Large Application Support Data",
            "description": "App data in ~/Library/Application Support (Slack, VS Code, Spotify, etc.). Review before deleting.",
            "safety": "caution",
            "paths": [h / "Library/Application Support"],
            "min_bytes": 100 * 1024 * 1024,
        },
        {
            "id": "containers",
            "name": "Containers & Docker VM Data",
            "description": "Sandboxed app containers and Docker disk images. Deleting may reset app state or containers.",
            "safety": "caution",
            "paths": [
                h / "Library/Containers",
            ],
            "min_bytes": 100 * 1024 * 1024,
        },
    ]

    categories: list[ServiceCategory] = []
    for spec in specs:
        if "extensions" in spec:
            total, items = _scan_matching_files(
                spec["paths"], spec["extensions"], min_bytes=spec["min_bytes"]
            )
        else:
            total, items = _scan_subitems(spec["paths"], min_bytes=spec["min_bytes"])

        categories.append(
            ServiceCategory(
                id=spec["id"],
                name=spec["name"],
                description=spec["description"],
                safety=spec["safety"],
                total_bytes=total,
                item_count=len(items),
                items=items[:60],
            )
        )

    categories.sort(key=lambda c: c.total_bytes, reverse=True)
    return categories


def scan_directory_and_large_files(
    target_path: Path | None = None,
    min_file_mb: float = 50.0,
    max_large_files: int = 100,
) -> dict:
    """Analyze immediate children of target_path and find largest files recursively."""
    root = (target_path or HOME).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Directory not found: {root}")

    start_time = time.monotonic()
    min_bytes = int(min_file_mb * 1024 * 1024)

    children: list[ScanItem] = []
    large_files: list[ScanItem] = []
    total_scanned_bytes = 0

    try:
        with os.scandir(root) as it:
            for entry in it:
                try:
                    if entry.is_symlink():
                        continue
                    p = Path(entry.path)
                    if entry.is_file(follow_symlinks=False):
                        stat = entry.stat(follow_symlinks=False)
                        size = stat.st_size
                        total_scanned_bytes += size
                        item = ScanItem(
                            name=entry.name,
                            path=str(p),
                            size_bytes=size,
                            is_dir=False,
                            modified_at=stat.st_mtime,
                            file_type=classify_extension(p),
                        )
                        children.append(item)
                        if size >= min_bytes:
                            large_files.append(item)
                    elif entry.is_dir(follow_symlinks=False):
                        # Avoid descending into ~/.Trash twice or CloudStorage virtual mounts if slow
                        dir_size, dir_large = _walk_dir_collect_large(p, min_bytes)
                        total_scanned_bytes += dir_size
                        stat = entry.stat(follow_symlinks=False)
                        children.append(
                            ScanItem(
                                name=entry.name,
                                path=str(p),
                                size_bytes=dir_size,
                                is_dir=True,
                                modified_at=stat.st_mtime,
                                file_type="folder",
                            )
                        )
                        large_files.extend(dir_large)
                except (OSError, PermissionError):
                    continue
    except (OSError, PermissionError) as exc:
        raise PermissionError(f"Cannot read directory {root}: {exc}") from exc

    children.sort(key=lambda x: x.size_bytes, reverse=True)
    large_files.sort(key=lambda x: x.size_bytes, reverse=True)

    return {
        "path": str(root),
        "parent_path": str(root.parent) if root != root.parent else None,
        "total_bytes": total_scanned_bytes,
        "total_formatted": format_bytes(total_scanned_bytes),
        "elapsed_seconds": round(time.monotonic() - start_time, 2),
        "children": [c.to_dict() for c in children[:80]],
        "large_files": [f.to_dict() for f in large_files[:max_large_files]],
    }


def _walk_dir_collect_large(root: Path, min_bytes: int) -> tuple[int, list[ScanItem]]:
    """Return total size of root and any files >= min_bytes inside it."""
    total_bytes = 0
    large_files: list[ScanItem] = []
    stack: list[Path] = [root]

    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_file(follow_symlinks=False):
                            stat = entry.stat(follow_symlinks=False)
                            size = _actual_file_bytes(stat)
                            total_bytes += size
                            if size >= min_bytes:
                                p = Path(entry.path)
                                large_files.append(
                                    ScanItem(
                                        name=entry.name,
                                        path=str(p),
                                        size_bytes=size,
                                        is_dir=False,
                                        modified_at=stat.st_mtime,
                                        file_type=classify_extension(p),
                                    )
                                )
                        elif entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                    except (OSError, PermissionError):
                        continue
        except (OSError, PermissionError):
            continue

    return total_bytes, large_files
