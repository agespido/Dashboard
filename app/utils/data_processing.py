import pandas as pd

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
