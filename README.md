# Finance tracker

A private tracker for bank accounts, ISAs, pensions, stock plans, other holdings and credit cards.
It runs on your own computer. Nothing is sent over the internet.

**This is not financial or tax advice.** It adds up the figures you type in. Projections, goals,
retirement and allowance figures rest on assumptions, may be wrong, and are not forecasts. Check
anything that matters with an official source or a qualified adviser.

## Download and run

1. On the GitHub page, choose the green **Code** button, then **Download ZIP**, and unzip it.
2. Install Python 3.9 or newer from https://www.python.org/downloads/.
   On Windows, tick **Add python.exe to PATH**.
3. Windows: double-click `start.bat`. Mac: double-click `start.command`.

The app opens in your browser. See **Running from source** below if something stops it.

If you would rather not install Python, there is a Windows app. It is not part of the download
above: get `FinanceTracker-<version>-windows.zip` from the repository's **Releases** page if one is
listed there, or from the person who shared this with you.

## Using the Windows app

No Python needed.

1. Unzip `FinanceTracker-<version>-windows.zip` anywhere you like. Do not run it from inside the zip.
2. Open the `FinanceTracker` folder and run `FinanceTracker.exe`. It opens in its own window.
3. Close the window to quit.

The first time, choose **Add your first account**, or **Try with sample data** to look round.
Sample data is made up. A bar at the top says when you are looking at it, and **Exit sample mode**
removes it, along with anything you added while looking.

## Updating

1. Close the app.
2. Unzip the new version, over the old folder or beside it.
3. Run the new `FinanceTracker.exe`.

Your data stays in `%APPDATA%\FinanceTracker`, not in the app folder. If a new version needs to
change how data is stored, it backs it up first. The version number is shown under
**Settings, Backups**.

## Backups

- The app backs up once a week when it starts, and before an update or a restore. **Back up now**
  in Settings makes one whenever you like; those are never removed automatically.
- They are in `%APPDATA%\FinanceTracker\backups`. Paste that into the File Explorer address bar.
  They are not encrypted, and they are on the same disk. In Settings, Backups, choose a second folder on another
  disk to have each one copied there too.
- **To restore:** Settings, Backups, **Restore from a file**, and pick a backup. Your current data is
  backed up first.
- If the app will not open at all, copy a backup to `%APPDATA%\FinanceTracker\finance.db`.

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

- **Back up and restore:** as above, under Settings. From source the backups are in `data/backups`.
- **Update the app:** close it, unzip the new version, then copy your old `data` folder into it.
- **Sharing:** never send your `data` folder or backups to anyone.

## Using it

- **Check-in:** once a month, update every balance on one page. Press Enter to move down the
  list, then Save all. If any amount cannot be read, nothing is saved and the row is marked.
- **Portfolio:** every account projected together, with what-ifs and an option to show the
  figures in today's money. Credit card balances are held flat. These are not forecasts.
  Once you save a retirement plan, nothing is paid in after you retire, here or in Goals, and your
  retirement spending and tax are taken off. It also shows good and poor markets.
- **Income:** enter your salary, pension and student loan to see UK take-home pay, and what is left after
  spending and what you already pay into accounts. That goes into an account you choose and feeds the
  Portfolio, Goals and Retirement. Switch it off on the Portfolio page. An estimate for one job, not tax advice.
- **Goals:** set a net worth and a date on the Dashboard to see whether you are on track.
- **Holdings:** add funds, shares or gold to an investment account to see gains. Once a holding
  has a price, the account's balance is the total of its holdings.
- **Debts and property:** save a card's, loan's or mortgage's APR and monthly payment to see when
  it clears (an estimate), and link a property to its mortgage to see the equity.
- **Card payments:** save a card's payment due day with its APR, and the Dashboard counts down to it. Press **Paid** once
  you have paid; until then it stays as overdue. Dates are not moved for weekends or bank holidays.
- **Pensions and regular payments:** track the annual allowance and set up monthly payments.
- **Retirement and allocation:** see how long savings might last and what they are made of. Neither
  is financial or tax advice.
- **Scenarios:** save up to four what-ifs, such as retiring earlier or saving more, and compare them side by side
  with your retirement plan. They change nothing on the other pages.
  You can also compare overpaying a debt with investing the same amount.
- **Events:** add an inheritance, a big purchase or a career break, and every projection includes it.
- **Spending:** work out your average monthly spending from bank or card statements (CSV files). The transactions are
  not saved, only the categories you choose for shops and payees.
- **Are you on plan?** Each check-in saves a projection, and the Dashboard compares later balances with it.
- **Notes:** attach notes and reminder dates to accounts; the Dashboard lists what is coming up.
- **Reports:** choose a period, then **Open printable report** to print it or save it as a PDF.
- Amounts can be typed short: `1.2k` is £1,200 and `2m` is £2,000,000.
- Enter a new balance whenever you like. A second entry on the same date replaces the first.
- Deleted an account or pot by mistake? Choose **Undo**, or restore it within 30 days from
  Settings, under Recently deleted. After that it is removed for good.
- The button at the top right switches between dark and light.
- Credit cards: enter the amount you owe as a positive number.
- ISA allowance: record what you pay in on the ISA screen. Balances do not count towards it.
  Transfers between ISAs are not new contributions, so leave them out.
  Lifetime ISAs also have a £4,000 limit, which is checked. Projections add the 25% bonus until you are 50, so enter
  only what you pay in.
- Projections use the rates you choose. They are not a forecast or financial advice.
- CSV import needs a `date` column (DD/MM/YYYY or YYYY-MM-DD) and a `balance` or `amount` column.
  Use a file of balances: a list of transactions would be read as balances.

## Developer notes

- Python standard library only, no build step. Chart.js is included in `static/vendor`.
- Run: `python server.py` (port 8765, or the next free one).
- Test: `python -m unittest discover -s tests -v`
- Build the source zip to share: `python make_zip.py`. Only the files listed in that script are packed.

- Tax rates are in `finance/tax.py`, and pension withdrawal rules in `finance/drawdown.py`. Check them against GOV.UK every April; the Income page warns when
  they are out of date.

### The desktop app

- Rebuild (on Windows, with Python 3.12):

      python -m venv .venv
      .venv\Scripts\pip install -r requirements-build.txt
      .venv\Scripts\python build_exe.py

  This creates `dist\FinanceTracker-<version>-windows.zip`. A Mac build would have to be made on a Mac.
- Running from source uses `./data`, while the packaged app uses `%APPDATA%\FinanceTracker`,
  so the two have separate databases.
- To move data from source to the app: in the source copy use Back up database, close the app,
  then copy the backup to `%APPDATA%\FinanceTracker\finance.db`. This replaces what is there.
- To point either one at another folder, set `FINANCE_DATA_DIR` to it before starting. To use
  a backup that way, copy it into that folder and name it `finance.db`.
- The packaged app writes messages to `desktop.log` in its data folder.

### Making a release

1. Bump `VERSION` in `finance/version.py`.
2. Add a `## <version>` section to `CHANGELOG.md`.
3. Run all the tests: `python -m unittest discover -s tests -v`.
4. Build: `.venv\Scripts\python build_exe.py` and `python make_zip.py`.
5. Unzip into a clean folder and run it with an empty data folder (set `FINANCE_DATA_DIR`). Check the
   welcome screen appears and sample mode works.
6. Run it again against a *copy* of the previous release's data folder. Check the data is there,
   and that a pre-upgrade backup appears if the data format changed.
7. Tag it: `git tag v<version>`.

## License

MIT: see `LICENSE`. The bundled Chart.js has its own licence in `static/vendor/chart.LICENSE.md`.
