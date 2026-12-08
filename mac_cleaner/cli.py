"""CLI entry point for Mac Storage Analyzer & Optimizer."""

from __future__ import annotations

import argparse
from pathlib import Path

from .scanner import (
    format_bytes,
    get_disk_overview,
    scan_directory_and_large_files,
    scan_service_categories,
)
from .server import run_server


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="mac-cleaner",
        description="Mac Storage Analyzer & Optimizer — analyze huge files and clean unnecessary service caches.",
    )
    sub = parser.add_subparsers(dest="command")

    ui_cmd = sub.add_parser("ui", help="Launch the web dashboard (default)")
    ui_cmd.add_argument("--port", type=int, default=8765, help="Port to listen on (default: 8765)")
    ui_cmd.add_argument("--no-browser", action="store_true", help="Do not automatically open browser")

    sub.add_parser("analyze", help="Print disk overview and Mac service cache summary")

    large_cmd = sub.add_parser("large", help="Find huge files in a directory")
    large_cmd.add_argument("path", nargs="?", default="~", help="Directory to scan (default: ~)")
    large_cmd.add_argument("--min-mb", type=float, default=100.0, help="Minimum file size in MB (default: 100)")

    args = parser.parse_args()

    if args.command in (None, "ui"):
        port = getattr(args, "port", 8765)
        no_browser = getattr(args, "no_browser", False)
        run_server(port=port, open_browser=not no_browser)
        return

    if args.command == "analyze":
        overview = get_disk_overview("/")
        print(
            f"Disk: {overview['used_formatted']} used / {overview['total_formatted']} total "
            f"({overview['free_formatted']} free, {overview['used_percent']}% used)\n"
        )
        categories = scan_service_categories()
        for cat in categories:
            print(f"[{cat.safety.upper():7}] {cat.name:<34} {format_bytes(cat.total_bytes):>10} ({cat.item_count} items)")
        return

    if args.command == "large":
        result = scan_directory_and_large_files(Path(args.path), min_file_mb=args.min_mb)
        print(f"Scanned {result['path']} ({result['total_formatted']}) in {result['elapsed_seconds']}s\n")
        for f in result["large_files"][:30]:
            print(f"{format_bytes(f['size_bytes']):>10}  {f['path']}")
        return


if __name__ == "__main__":
    main()
