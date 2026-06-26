# Local Run Guide

## Requirements

- Windows 10/11 recommended.
- Python 3.10+.
- Google Chrome.
- Excel-compatible `.xlsx` files.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

## Start Chrome

```powershell
chrome.exe --remote-debugging-port=9222 --user-data-dir="D:\chrome_data"
```

Keep this Chrome window open while the app runs.

## Run GUI

```powershell
python gui.py
```

## Run CLI

```powershell
python main.py
```

The CLI expects default paths unless you adapt the entry function.

## Smoke Test

1. Create a small workbook with two product IDs.
2. Run the GUI.
3. Drag the workbook into the window.
4. Confirm that a new result workbook is written next to the input file.
