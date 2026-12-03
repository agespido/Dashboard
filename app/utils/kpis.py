import pandas as pd


def format_kpi_value(value):
	"""Format a value as a localized euro amount."""
	if value > 1000 or value < -1000:
		str_value = f"{value:,.2f}"
	elif pd.isna(value):
		return "0,00 €"
	else:
		str_value = f"{value:.2f}"
	str_value = str_value.replace(".", "|").replace(",", ".").replace("|", ",")
	return f"{str_value} €"
