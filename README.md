# Mac Storage Analyzer & Optimizer

A fast, zero-dependency macOS storage analyzer and optimizer with an interactive web dashboard and CLI. Quickly inspect what is filling up your Mac (service caches, Xcode/dev bloat, huge files, and folder sizes) and safely reclaim disk space.

## Requirements

- **macOS**
- **Python 3.10+** (uses only the Python standard library — no `pip install` needed)

## Quick Start

Clone the repository and launch the web dashboard:

```bash
git clone https://github.com/GowthamrajSrinivasan/mac-cleaner.git
cd mac-cleaner
python3 run.py
```

This starts a local server at `http://127.0.0.1:8765` and opens the dashboard in your default browser.

> To use a custom port or skip auto-opening the browser:
> ```bash
> python3 run.py ui --port 9000 --no-browser
> ```

## Features

### 1. Disk Overview
- Displays real-time **Macintosh HD** used, available, and total space, plus total reclaimable space across service categories and session-freed tracking.

### 2. Service & Cache Cleanup
Scans common macOS space consumers and labels each category with a safety badge (`SAFE`, `REVIEW`, or `CAUTION`):
- **App & Browser Caches** (`~/Library/Caches`)
- **Application & System Logs** (`~/Library/Logs`)
- **Xcode & iOS Simulators** (`DerivedData`, `Archives`, `iOS DeviceSupport`, `CoreSimulator`)
- **Package Manager Caches** (`npm`, `yarn`, `pnpm`, `pip`, `uv`, `Homebrew`, `Cargo`, `Gradle`, `Maven`)
- **Trash** (`~/.Trash`)
- **Disk Images & Installers** (`.dmg`, `.pkg`, `.iso` in `~/Downloads` and `~/Desktop`)
- **Large Application Support Data** (`~/Library/Application Support`)
- **Containers & Docker VM Data** (`~/Library/Containers`)

Includes a one-click **Select All Safe Items** button and per-item **Finder** reveal.

### 3. Huge Files & Folder Explorer
- **Folder Breakdown**: Visualizes folder sizes with progress bars. Click any folder to drill down, check any folder/item to delete it, or click **Finder** to reveal it.
- **Huge Files**: Lists the largest files recursively with a configurable minimum size (`10 MB` to `1 GB`), type filters (`Video`, `Archives & DMGs`, `Dev & VMs`, `Images`, `Audio`, `Other`), name search, and **Select All / Deselect All**.

### 4. Safety First
- **Trash by default**: Selected items are moved to **macOS Trash** via Finder (`osascript`), so you can restore them if needed.
- **Confirmed permanent delete**: Available as an explicit secondary action with a confirmation modal.
- **Protected paths**: System directories (`/`, `/System`, `/Library`, `/usr`, etc.) and user root folders (`~`, `~/Library`, `~/Desktop`, `~/Documents`, `~/Downloads`) are blocked from deletion.
- **Accurate APFS sizing**: Accounts for sparse files (`st_blocks`) so virtual/sparse disk images aren't over-reported.

## CLI Usage

You can also run scans directly from the terminal:

```bash
# Show disk overview and service cache breakdown
python3 run.py analyze

# Find files >= 100 MB in your home directory (or any path)
python3 run.py large ~ --min-mb 100
```

## Project Structure

```text
mac-cleaner/
├── mac_cleaner/
│   ├── __init__.py
│   ├── cli.py          # CLI entry point (ui, analyze, large)
│   ├── scanner.py      # Fast scandir disk & service cache scanner
│   ├── cleaner.py      # Safe Trash / permanent delete & Finder reveal
│   ├── server.py       # Local HTTP server & JSON API
│   └── static/         # Web dashboard (index.html, styles.css, app.js)
├── tests/
│   └── test_mac_cleaner.py
├── run.py              # Convenience launcher
└── README.md
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
