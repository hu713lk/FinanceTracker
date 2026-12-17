# Finance tracker

A private tracker for bank accounts, ISAs, pensions, stock plans, other holdings and credit cards.
It runs on your own computer. Nothing is sent over the internet.

## Quick start

1. Install Python 3.9 or newer from https://www.python.org/downloads/.
   On Windows, tick **Add python.exe to PATH** in the installer.
2. Unzip this folder somewhere you will keep it. Do not run it from inside the zip.
3. Windows: double-click `start.bat`. Mac: double-click `start.command`.
4. Your browser opens the app. Keep the black window open while you use it; close it to stop.

If Windows shows "Windows protected your PC", choose **More info**, then **Run anyway**.
If a Mac refuses to open `start.command`, right-click it and choose **Open**. On newer versions of
macOS, go to System Settings, Privacy & Security, and choose **Open Anyway**.
If it says you do not have permission, run `chmod +x start.command` in Terminal from this folder.

## Your data

Everything is in one file, `data/finance.db`, inside this folder. It is not encrypted, so anyone
who can use your computer account can read it.

- **Back up:** Settings, then Back up database.
- **Restore:** close the app, then copy your backup to `data/finance.db`.
- **Update the app:** unzip the new version, then copy your old `data` folder into it.
- **Sharing:** never send your `data` folder or backups to anyone.

## Using it

- Enter a new balance whenever you like. A second entry on the same date replaces the first.
- Credit cards: enter the amount you owe as a positive number.
- ISA allowance: record what you pay in on the ISA screen. Balances do not count towards it.
  Transfers between ISAs are not new contributions, so leave them out.
  The separate £4,000 Lifetime ISA limit is not checked.
- Projections use the rates you choose. They are not a forecast or financial advice.
- CSV import needs a `date` column (DD/MM/YYYY or YYYY-MM-DD) and a `balance` or `amount` column.
  Use a file of balances: a list of transactions would be read as balances.

## Developer notes

- Python standard library only, no build step. Chart.js is included in `static/vendor`.
- Run: `python server.py` (port 8765, or the next free one).
- Test: `python -m unittest discover -s tests -v`
- Build the zip to share: `python make_zip.py`. Only the files listed in that script are packed.
