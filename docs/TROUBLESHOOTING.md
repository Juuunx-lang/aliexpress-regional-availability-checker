# Troubleshooting

## Cannot connect to Chrome

Confirm Chrome was started with:

```powershell
chrome.exe --remote-debugging-port=9222 --user-data-dir="D:\chrome_data"
```

Also confirm no other process is already using port `9222`.

## Excel save fails

Close the workbook in Excel before running the checker. Excel often locks open files and prevents `openpyxl` from saving.

## Many rows return CAPTCHA

Slow down the workflow in `.env`. Use longer sleeps, smaller batches, and manual breaks. This project is designed for controlled operations, not high-frequency scraping.

## Brazil API returns user validation

The cookie/session may need manual refresh. Open the Brazil storefront in the takeover Chrome profile, complete login/verification, then retry.

## Results look wrong

AliExpress page markup changes frequently. Inspect the product page manually and update selectors in `src/parser.py` if the OK/BLOCKED signals changed.
