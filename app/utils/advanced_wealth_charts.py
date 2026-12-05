import json
from pathlib import Path

import numpy as np
import pandas as pd
from streamlit_echarts import JsCode


_CHART_CONFIG_DIR = Path(__file__).resolve().parent


def _load_chart_options(config_name, tooltip_name="wealth_chart_tooltip.js"):
	with (_CHART_CONFIG_DIR / config_name).open(encoding="utf-8") as config_file:
		options = json.load(config_file)
	options["baseOption"]["tooltip"]["formatter"] = JsCode(
		(_CHART_CONFIG_DIR / tooltip_name).read_text(encoding="utf-8")
	).js_code
	return options


def _date_labels(dates):
	return pd.to_datetime(dates).dt.strftime("%b %Y").tolist()


def build_drawdown_chart_options(analysis):
	options = _load_chart_options(
		"advanced_drawdown_chart_options.json",
		"wealth_percentage_tooltip.js",
	)
	options["baseOption"]["xAxis"]["data"] = _date_labels(analysis["Date"])
	drawdown = analysis["Drawdown (%)"].astype(object)
	options["baseOption"]["series"][0]["data"] = drawdown.where(drawdown.notna(), None).tolist()
	return options


def build_composition_chart_options(analysis):
	options = _load_chart_options("advanced_composition_chart_options.json")
	columns = [
		("Cash", "Cash"),
		("Stocks", "Stocks"),
		("Crypto", "Crypto"),
		("Home equity", "Home equity"),
		("Blocked", "Blocked"),
	]
	available = {label: column for column, label in columns if column in analysis}
	options["baseOption"]["xAxis"]["data"] = _date_labels(analysis["Date"])
	options["baseOption"]["series"] = [
		{**series, "data": analysis[available[series["name"]]].tolist()}
		for series in options["baseOption"]["series"]
		if series["name"] in available
	]
	return options


def build_liquidity_chart_options(analysis):
	options = _load_chart_options("advanced_liquidity_chart_options.json")
	options["baseOption"]["xAxis"]["data"] = _date_labels(analysis["Date"])
	options["baseOption"]["series"][0]["data"] = analysis["Gross assets"].tolist()
	options["baseOption"]["series"][1]["data"] = analysis["Liquid assets"].tolist()
	options["baseOption"]["series"][2]["data"] = analysis["Debt"].tolist()
	return options


def build_distribution_chart_options(change_history):
	options = _load_chart_options(
		"advanced_distribution_chart_options.json",
		"wealth_distribution_tooltip.js",
	)
	changes = change_history["Snapshot change"].to_numpy(dtype=float)
	interval = 500 if changes.max() - changes.min() <= 10_000 else 1000
	start = np.floor(changes.min() / interval) * interval
	end = np.ceil(changes.max() / interval) * interval
	if start == end:
		end += interval
	bin_edges = np.arange(start, end + interval, interval)
	counts_increase, _ = np.histogram(changes[changes >= 0], bins=bin_edges)
	counts_decrease, _ = np.histogram(changes[changes < 0], bins=bin_edges)
	bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2
	standard_deviation = changes.std()
	if standard_deviation > 0:
		standardized = (bin_centers - changes.mean()) / standard_deviation
		gaussian_counts = (
			len(changes)
			* interval
			* np.exp(-0.5 * standardized**2)
			/ (standard_deviation * np.sqrt(2 * np.pi))
		)
	else:
		gaussian_counts = np.zeros_like(bin_centers)
	options["baseOption"]["xAxis"]["data"] = [
		f"{left:,.0f} to {right:,.0f}" for left, right in zip(bin_edges[:-1], bin_edges[1:])
	]
	options["baseOption"]["series"][0]["data"] = counts_increase.tolist()
	options["baseOption"]["series"][1]["data"] = counts_decrease.tolist()
	options["baseOption"]["series"][2]["data"] = gaussian_counts.tolist()
	return options
