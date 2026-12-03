# Financial Dashboard with Streamlit

This project creates a financial dashboard using Streamlit, a Python library for building web applications. The dashboard reads wealth history from `app/database/data.csv` and displays key performance indicators (KPIs), asset allocation, and the evolution of assets over time.

The CSV keeps the wealth-history columns `Date`, `Cash`, `Stocks`, `Crypto`,
`House`, `Debt`, `Blocked`, `Total`, `Balance of the month`, and `MA 12m`.
Snapshot entry updates the total, monthly balance, and trailing 12-snapshot mean.

## Installation

Install Git and Python, then clone the project without initializing its
submodule:

```bash
git clone https://github.com/agespido/Dashboard.git
cd Dashboard
```

Create a private GitHub repository for this installation's backup. It must
contain an initial commit with `account_list.json`, `data.csv`, and
`data_record.json`. If a Git credential helper already has access to it, run:

```bash
python install.py
```

The installer asks for the backup URL and branch, saves them locally, and
initializes the submodule. `app/github_cfg.json` is ignored by Git and stores
no token. The configured URL overrides the shared default in `.gitmodules`
through this clone's `.git/config`. The application and its dependencies run
in Docker via `run.sh`; no local Python virtual environment is created.

If you use a token instead of a credential helper, create a fine-grained
personal access token with **Contents: read and write** access to the backup
repository. Enter it without putting it in shell history, then run the
installer:

```bash
printf "GitHub token: "
stty -echo
IFS= read -r GITHUB_TOKEN
stty echo
echo
export GITHUB_TOKEN
python install.py
```

Keep `GITHUB_TOKEN` set in the environment while the app runs. `run.sh` passes
it to the Docker container, and Git receives it through a temporary process
environment setting; it is not saved in `github_cfg.json`, the remote URL, or
Git configuration. If `GITHUB_TOKEN` is absent, Git uses its normal configured
credential helper. Changes made to the data through the application are
committed and pushed automatically to the configured backup repository and
branch. The launcher mounts the submodule's Git metadata into the container so
Git can access the backup repository.

## Usage

After installation, build the Docker image and run the dashboard with:

```bash
./run.sh -y
```

For subsequent runs, use `./run.sh`.

The **Main** tab opens on the latest wealth snapshot and includes net worth, assets,
debt, financial-independence progress, a net-worth trend, asset composition, and
changes by wealth component. It also includes a custom wealth-goal calculator and
CSV export of the currently visible history. Its advanced wealth section adds peak-to-trough
drawdown, wealth-composition and liquidity trends, debt-to-assets history, and
the distribution of changes between snapshots. Annualized wealth growth is
descriptive only and is not adjusted for deposits or withdrawals.

The **Add new record** tab also manages accounts: add, rename, update type or
currency metadata, and remove accounts. Renames update historical record labels;
removing accounts preserves existing snapshots. Type changes affect future
aggregate entries only, and balances are not automatically converted between
currencies.

The **Raw data** tab edits the latest snapshot and can delete any selected
snapshot from both the account history JSON and aggregate CSV. Older snapshots
are read-only because the JSON history does not retain historical account-type
classifications.

The **Forecast** tab compares linear regression and Holt's linear-trend
forecasts with a last-value baseline. Models are evaluated on a
held-out historical period before forecasting the selected horizon. Projections
are statistical scenarios based on recorded net-worth history and do not account
for planned contributions, withdrawals, or future market events. The interactive
stress-test panel can layer a market shock and monthly net contributions onto a
highlighted forecast.

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
