# AliExpress Regional Availability Checker

[中文文档](./README_CN.md)

AliExpress Regional Availability Checker is a desktop RPA tool for checking whether AliExpress product links are available from different regional storefronts. It reads item IDs from Excel, controls a locally logged-in Chrome session through Chrome DevTools Protocol, and writes availability results back to a new workbook.

The project focuses on a reusable desktop workflow for regional availability checks: Excel input, controlled browser automation, manual verification recovery, and structured Excel output.

## What Problem It Solves

Cross-border sellers often discover that a product page works in one region but is unavailable, redirected, or shown as a 404-style page in another region. Manual checking is slow and easy to misread, especially when a catalog contains hundreds or thousands of products.

This tool turns that workflow into a controlled desktop batch process:

1. Prepare an Excel workbook with AliExpress item IDs.
2. Start Chrome with a remote debugging port.
3. Log in and set the target regional storefront if required.
4. Drag the workbook into the PyQt5 app.
5. Let the tool check each product and write results back to Excel.
6. Manually resolve CAPTCHA or user validation when the platform asks for it.

## Highlights

- PyQt5 desktop GUI with Excel drag-and-drop.
- Batch processing across multiple worksheets.
- Chrome takeover mode through DrissionPage / CDP.
- Russia storefront page-state detection.
- Brazil storefront page-state detection and optional PDP API mode.
- Manual pause/resume flow for CAPTCHA and user validation.
- Conservative pacing controls through `.env`.
- Optional proxy-pool integration through environment variables.
- PyInstaller build script for Windows desktop packaging.
- Source-only open-source edition: no `.env`, no cookies, no real workbooks, no binaries.

## Repository Layout

```text
aliexpress-regional-availability-checker/
├── gui.py                    # PyQt5 desktop app
├── main.py                   # CLI-style batch entry point
├── build_exe.py              # PyInstaller build helper
├── src/
│   ├── browser_core.py       # Chrome CDP takeover setup
│   ├── excel_handler.py      # Excel read/write helper
│   ├── parser.py             # Region-specific availability detection
│   └── proxy_manager.py      # Optional proxy provider wrapper
├── examples/
│   └── input_template.csv    # Public input shape example
├── docs/
│   ├── ARCHITECTURE.md
│   ├── LOCAL_RUN.md
│   └── TROUBLESHOOTING.md
├── .env.example
├── .gitignore
└── README.md
```

## Workflow

```mermaid
flowchart LR
    A[Excel workbook] --> B[PyQt5 GUI]
    B --> C[ExcelHandler]
    B --> D[Chrome takeover]
    D --> E{Region}
    E -->|Russia| F[Visit aliexpress.ru item page]
    E -->|Brazil page mode| G[Visit pt.aliexpress.com item page]
    E -->|Brazil API mode| H[PDP API request with browser cookie]
    F --> I[Parse page state]
    G --> I
    H --> I
    I --> J[Write result to C column]
    J --> K[Save *_result.xlsx]
```

## Excel Format

Each worksheet uses the same columns:

| Column | Meaning | Required | Notes |
| --- | --- | --- | --- |
| A | Product ID | Yes | AliExpress item ID, for example `1005000000000000`. |
| B | Model/name | No | Used only in logs and UI hints. |
| C | Availability result | No | Written by the tool. |

The current Chinese UI writes:

| Value | Meaning |
| --- | --- |
| `是` | Product is unavailable, blocked, or not found in the selected storefront. |
| `否` | Product page appears available. |
| `验证码` | CAPTCHA or validation prevented a reliable result. |
| `错误` | Navigation, network, or parsing failed. |

## Quick Start

### 1. Create a virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Create local configuration

```powershell
Copy-Item .env.example .env
```

Adjust pacing, Chrome profile, and Brazil API options in `.env`. Never commit `.env`.

### 3. Start Chrome for takeover

```powershell
chrome.exe --remote-debugging-port=9222 --user-data-dir="D:\chrome_data"
```

Use a dedicated user-data directory so the automation profile does not interfere with your daily browser profile.

### 4. Run the GUI

```powershell
python gui.py
```

Drag an Excel workbook into the window and choose the storefront.

## Configuration Overview

Important `.env` variables:

| Variable | Purpose |
| --- | --- |
| `CHROME_USER_DATA_DIR` | Chrome profile directory used for takeover/cookie reading. |
| `PAGE_LOAD_TIMEOUT` | Max page navigation wait time. |
| `POLL_MAX_WAIT` | Max time to wait for OK/BLOCKED/CAPTCHA signals. |
| `RUSSIA_RANDOM_SLEEP_MIN/MAX` | Random pacing between Russia checks. |
| `BRAZIL_API_DETECT` | Use Brazil PDP API mode instead of opening every page. |
| `BRAZIL_COOKIE` | Optional user-provided Brazil cookie. Keep private. |
| `QG_PROXY_ENABLED` | Optional proxy switch. Disabled by default. |

See `.env.example` for the full list.

## Build Windows Executable

```powershell
python build_exe.py
```

Build outputs are ignored by Git. Do not publish packaged binaries unless you have reviewed embedded config and bundled assets.

## Documentation

- [Architecture](./docs/ARCHITECTURE.md)
- [Local Run Guide](./docs/LOCAL_RUN.md)
- [Troubleshooting](./docs/TROUBLESHOOTING.md)
- [Chinese README](./README_CN.md)

## Compliance Notes

This project automates a browser session controlled by the user. Use it for legitimate catalog maintenance, keep request rates conservative, and respect platform terms, robots policies, account safety requirements, and local laws. The project does not bypass CAPTCHA; it pauses and asks for manual verification.

## License

MIT. See [LICENSE](./LICENSE).

