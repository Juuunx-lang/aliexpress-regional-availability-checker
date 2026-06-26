# Architecture

The checker is intentionally small: the GUI coordinates Excel IO, browser takeover, and region-specific parsing.

## Modules

| Module | Responsibility |
| --- | --- |
| `gui.py` | PyQt5 interface, drag-and-drop, worker thread, manual verification dialogs. |
| `main.py` | CLI-style batch flow for simpler automation or debugging. |
| `src/browser_core.py` | Connects DrissionPage to Chrome on port `9222`. |
| `src/excel_handler.py` | Reads product IDs and writes result cells while preserving workbook structure. |
| `src/parser.py` | Implements Russia/Brazil page and API detection logic. |
| `src/proxy_manager.py` | Optional proxy provider wrapper, disabled by default. |

## Detection Strategy

Russia mode opens an item page and watches for:

- product page elements,
- regional 404/not-found text,
- CAPTCHA or user-validation markers,
- automation rate-limit pages.

Brazil mode can use either page detection or PDP API detection. API mode uses a cookie captured from the user-controlled Chrome profile or supplied through `.env`.

## Why Chrome Takeover

A real browser profile preserves normal login state and region settings. It also makes manual recovery practical: when the platform asks for verification, the user can solve it in the same browser and resume the current row.

## State and Persistence

The tool does not use a database. Runtime state is stored in memory and progress is periodically saved to the output workbook.
