# Finance tracker

A private tracker for bank accounts, ISAs, pensions, stock plans, other holdings and credit cards.
It runs on your own computer. Nothing is sent over the internet.

## Using the app (Windows)

No Python needed.

1. Unzip `FinanceTracker-windows.zip` anywhere you like. Do not run it from inside the zip.
2. Open the `FinanceTracker` folder and run `FinanceTracker.exe`. It opens in its own window.
3. Close the window to quit.

Your data is kept in `%APPDATA%\FinanceTracker`, not in the app folder, so updating means
replacing the app folder only. Before updating, use **Settings, then Back up database**.

To restore a backup, close the app and copy the backup to `%APPDATA%\FinanceTracker\finance.db`.
Paste `%APPDATA%\FinanceTracker` into the File Explorer address bar to open that folder.

## Windows warnings

- SmartScreen will say "Windows protected your PC" because the app is not signed.
  Choose **More info**, then **Run anyway**. Only do this for a copy from someone you trust.
- Some antivirus tools may also flag it.
- If no window opens, the app opens in your browser instead, with a box you click **OK** on to
  quit. Installing the Microsoft Edge WebView2 Runtime brings the window back.

## Running from source (Windows or Mac)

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

When run from source, everything is in one file, `data/finance.db`, inside this folder. It is not encrypted, so anyone
who can use your computer account can read it.

- **Back up:** Settings, then Back up database.
- **Restore:** close the app, then copy your backup to `data/finance.db`.
- **Update the app:** unzip the new version, then copy your old `data` folder into it.
- **Sharing:** never send your `data` folder or backups to anyone.

## Using it

- **Check-in:** once a month, update every balance on one page. Press Enter to move down the
  list, then Save all. If any amount cannot be read, nothing is saved and the row is marked.
- **Portfolio:** every account projected together, with what-ifs and an option to show the
  figures in today's money. Credit card balances are held flat. These are not forecasts.
- **Goals:** set a net worth and a date on the Dashboard to see whether you are on track.
- **Holdings:** add funds, shares or gold to an investment account to see gains. Once a holding
  has a price, the account's balance is the total of its holdings.
- **Debts and property:** save a card's, loan's or mortgage's APR and monthly payment to see when
  it clears (an estimate), and link a property to its mortgage to see the equity.
- **Pensions and regular payments:** track the annual allowance and set up monthly payments.
- **Retirement and allocation:** see how long savings might last and what they are made of. Neither
  is financial or tax advice.
- **Notes:** attach notes and reminder dates to accounts; the Dashboard lists what is coming up.
- Amounts can be typed short: `1.2k` is £1,200 and `2m` is £2,000,000.
- Enter a new balance whenever you like. A second entry on the same date replaces the first.
- Deleted an account or pot by mistake? Choose **Undo**, or restore it within 30 days from
  Settings, under Recently deleted. After that it is removed for good.
- The button at the top right switches between dark and light.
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

### The desktop app

- Rebuild (on Windows, with Python 3.12):

      python -m venv .venv
      .venv\Scripts\pip install -r requirements-build.txt
      .venv\Scripts\python build_exe.py

  This creates `dist\FinanceTracker-windows.zip`. A Mac build would have to be made on a Mac.
- Running from source uses `./data`, while the packaged app uses `%APPDATA%\FinanceTracker`,
  so the two have separate databases.
- To move data from source to the app: in the source copy use Back up database, close the app,
  then copy the backup to `%APPDATA%\FinanceTracker\finance.db`. This replaces what is there.
- To point either one at another folder, set `FINANCE_DATA_DIR` to it before starting. To use
  a backup that way, copy it into that folder and name it `finance.db`.
- The packaged app writes messages to `desktop.log` in its data folder.
