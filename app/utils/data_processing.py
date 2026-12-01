import pandas as pd
import warnings


# Suppress all warnings
warnings.filterwarnings("ignore")

DATA_COLUMNS = (
	"Date",
	"Cash",
	"Stocks",
	"Crypto",
	"House",
	"Debt",
	"Blocked",
	"Total",
	"Balance of the month",
	"MA 12m",
)


def get_csv_to_df(csv_file):
	"""
	Reads wealth history from CSV and returns a cleaned Pandas DataFrame.

	Args:
		csv_file (str): Path to the CSV file.

	Returns:
		pd.DataFrame: Cleaned DataFrame with parsed dates and numeric values.
	"""
	df = pd.read_csv(csv_file)
	df.columns = df.columns.str.strip()
	missing_columns = [column for column in DATA_COLUMNS if column not in df.columns]
	if missing_columns:
		raise ValueError(
			f"{csv_file} is missing required columns: {', '.join(missing_columns)}."
		)

	df["Date"] = pd.to_datetime(df["Date"], format="%Y-%m-%d", errors="coerce")
	if df["Date"].isna().any():
		raise ValueError(f"{csv_file} contains invalid dates.")

	for column in DATA_COLUMNS[1:]:
		df[column] = pd.to_numeric(df[column], errors="coerce")
		if df[column].isna().any():
			raise ValueError(f"{csv_file} contains invalid values in '{column}'.")

	return df

def get_assets(df, asset_type, date=-1):
	"""
	Retrieves asset values from a Pandas DataFrame based on the specified asset types and a given date index.

	Args:
		df (pd.DataFrame): The DataFrame containing asset data.
		asset_type (list of str): A list of asset names (e.g., ['Stocks', 'Crypto', 'Cash']).
		date (int, optional): The row index corresponding to the desired date (default is -1, which represents the latest date).

	Returns:
		dict: A dictionary where keys are asset names and values are their corresponding values for the specified date.
	"""
	assets = {}
	for asset in asset_type:
		assets[asset] = df[asset].iloc[date]
		# If NaN, set it to 0
		if pd.isna(assets[asset]):
			assets[asset] = 0
	return assets
