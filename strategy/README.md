# Company Stories: Steps 1-3

Pulls company financials from the SEC (free), turns them into clean
quarterly numbers in your local PostgreSQL database, then reads each
company like a story and labels its stage of business.

- **Step 1** `sec_pull.py`: downloads the raw data from the SEC
- **Step 2** `build_quarters.py`: cleans it into one row per quarter
- **Step 3** `company_story.py`: stage + plain-English story for every company, saved for the website
- `show_company.py`: prints a company's quarters so you can check them by eye

Everything runs on your laptop. The only things that ever go to GitHub are
the code files. Your keys and the database never leave your computer.

---

## One-time setup (Windows)

### 1. Put the folder in your repo
Unzip so the folder sits at `CFAtraining\strategy\`, next to your website files.

### 2. Open a terminal in the strategy folder
In VS Code: **Terminal → New Terminal**, then:
```powershell
cd strategy
```

### 3. Create a virtual environment and install the packages
A virtual environment keeps this project's packages separate from everything else on your computer.
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
You'll see `(.venv)` at the start of the line when it's on. **Run the `Activate` line every time you open a new terminal.**

> **If `Activate.ps1` gives a red error about "running scripts is disabled"**, run this once, answer **Y**, then try again:
> ```powershell
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
> ```

### 4. Create the database
Open **pgAdmin** (it comes with PostgreSQL) → right-click **Databases** → **Create → Database** → name it `gvr` → **Save**.

### 5. Create your `.env` file (your secrets)
```powershell
copy .env.example .env
notepad .env
```
Fill in:
- `SEC_USER_AGENT`: replace `your_email@example.com` with your real email
- `MASSIVE_API_KEY`: your Massive key
- `PG_PASSWORD`: the password you set when you installed PostgreSQL

Save and close.

### 6. ⚠️ Check that `.env` will NOT be uploaded
Your repo is public. Before your first commit, run:
```powershell
git status
```
You should see `.gitignore`, `.env.example` and the `.py` files listed, but **not `.env`**. If `.env` shows up, stop and tell Claude before committing anything.

### 7. Create the tables
```powershell
python setup_db.py
```
You should see a list of tables. Safe to re-run any time; it never deletes data.

---

## Mini tests (do these in order)

**Test 1: one company, Step 1**
```powershell
python sec_pull.py --tickers AAPL
```
Expected: the company list downloads (about 10,000 tickers), then `AAPL  ####  facts`.

**Test 2: one company, Step 2**
```powershell
python build_quarters.py --tickers AAPL
```
Expected: `AAPL  ## quarters (2009-... to 2026-...)`

**Test 3: check it by eye**
```powershell
python show_company.py AAPL
```
Compare 2 or 3 quarters of revenue and net income against Apple's actual
10-Q/10-K (or a site like Macrotrends). Quarters marked `*` are Q4s we
calculated as full year minus 9 months; those are the ones most worth checking.

**Test 4: a few more**
```powershell
python sec_pull.py --tickers MSFT INTC NKE --skip-list
python build_quarters.py --tickers MSFT INTC NKE
python show_company.py INTC
```

**Test 5: the stories**
```powershell
python company_story.py --tickers AAPL MSFT INTC NKE
```
Prints each company's stage and story. Read them: do they match what you
know about these companies? This is the moment to tell Claude if a stage
looks wrong, so we can adjust the rules (they're at the top of `company_story.py`).

If anything errors, copy the **whole red error message** and send it to Claude.

---

## Later: the whole market
Only after the mini tests look right:
```powershell
python sec_pull.py --all --limit 50       # trial run on 50 companies
python sec_pull.py --all                  # everything: roughly 1-2 hours the first time
python build_quarters.py --all
python company_story.py                   # writes the website files
```
Then commit and push. The website files land in `CFAtraining\site\data\stories\`:

| File | What's in it |
|---|---|
| `summary.json` | Every company: stage + key numbers (for a sortable table) |
| `stage_accelerating.json` | Full stories for the Accelerating companies, fastest-accelerating first |
| `stage_prospering.json`, `stage_maturing.json`, `stage_turnaround.json`, `stage_struggling.json`, `stage_distressed.json` | Same, for each other stage |

These files are meant to be uploaded (they're your website content). They
only contain numbers from public SEC filings, nothing secret.

## The daily routine (once everything works)
```powershell
.venv\Scripts\Activate.ps1
python sec_pull.py --all
python build_quarters.py --all
python company_story.py
```
Then commit and push `site\data\stories\`.

## The stage rules
| Stage | Rule (all based on the last 12 months vs the 12 before) |
|---|---|
| **Distressed** | Burning cash with under 4 quarters of cash left, OR losing money + burning cash + share count up 10%+ |
| **Accelerating** | Revenue up 5%+, growth rate up 2+ points vs last year, operating margin up, operating income up, free cash flow positive and rising, cash at least 80% of net income |
| **Turnaround** | Was shrinking or losing money a year ago, and now margins are improving and growth is better |
| **Struggling** | Revenue down, OR profits and margins both falling, OR losing money and not improving |
| **Prospering** | Revenue up 5%+, profitable, free cash flow positive, margins not shrinking |
| **Maturing** | Everything else that's still profitable |

The numbers live at the top of `company_story.py` (`GROWING = 0.05` and so on),
so they're easy to make stricter or looser.
After the first full run, `sec_pull.py --all` is much faster, because it only
re-downloads companies that filed a new 10-Q or 10-K since the last run.
Banks, insurers and REITs are skipped in `--all` mode (v1 excludes them).

## Useful options
| Command | What it does |
|---|---|
| `--skip-list` | Don't re-download the SEC ticker list (saves a few seconds) |
| `--force` | Re-download facts even if nothing new was filed |
| `--save-raw` | Also save the SEC's JSON files in `raw\` (useful when debugging; never uploaded) |

## Data warnings
`build_quarters.py` checks every company (do 4 quarters add up to the annual
number? is the gross margin possible?) and writes anything odd to
`logs\quarter_warnings_<date>.csv`. A few warnings across thousands of
companies is normal. Lots of warnings for one company means its data needs a look.
