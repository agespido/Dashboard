# Financial Dashboard with Streamlit

This project creates a financial dashboard using Streamlit, a Python library for building web applications. The dashboard reads wealth history from `app/database/data.csv` and displays key performance indicators (KPIs), asset allocation, and the evolution of assets over time.

The CSV keeps the wealth-history columns `Date`, `Cash`, `Stocks`, `Crypto`,
`House`, `Debt`, `Blocked`, `Total`, `Balance of the month`, and `MA 12m`.
Snapshot entry updates the total, monthly balance, and trailing 12-snapshot mean.

## Installation

To run the financial dashboard, you need to install the required Python libraries that are listed in the `requirements.txt` file. You can install them using pip:

```bash
pip install -r requirements.txt
```

## Usage

To run the financial dashboard, you can use the following command:

```bash
streamlit run app/main.py
```

This command will start a local web server and open the financial dashboard in your default web browser. You can interact with the dashboard by selecting a date using the slider widget, which will update the charts and KPIs based on the selected date.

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
