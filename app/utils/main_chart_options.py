import json
from pathlib import Path

from streamlit_echarts import JsCode


_CHART_CONFIG_DIR = Path(__file__).resolve().parent


def _load_options(config_file, formatter_file):
	with (_CHART_CONFIG_DIR / config_file).open(encoding="utf-8") as file:
		options = json.load(file)
	options["baseOption"]["tooltip"]["formatter"] = JsCode(
		(_CHART_CONFIG_DIR / formatter_file).read_text(encoding="utf-8")
	).js_code
	return options


def build_asset_composition_options(allocation):
	options = _load_options("asset_composition_chart_options.json", "asset_composition_tooltip.js")
	options["baseOption"]["series"][0]["label"]["formatter"] = JsCode(
		(_CHART_CONFIG_DIR / "asset_composition_label.js").read_text(encoding="utf-8")
	).js_code
	total = float(allocation["Value"].sum())
	colors = {
		"Cash": "#14b8a6",
		"Stocks": "#3b82f6",
		"Crypto": "#8b5cf6",
		"Home equity": "#f59e0b",
		"Blocked": "#94a3b8",
	}
	options["baseOption"]["series"][0]["data"] = [
		{
			"name": row.Asset,
			"value": float(row.Value),
			"percent": float(row.Value) / total * 100,
			"itemStyle": {"color": colors[row.Asset]},
		}
		for row in allocation.itertuples(index=False)
	]
	return options


def build_component_change_options(change_data):
	options = _load_options("component_change_chart_options.json", "component_change_tooltip.js")
	options["baseOption"]["series"][0]["label"]["formatter"] = JsCode(
		(_CHART_CONFIG_DIR / "component_change_label.js").read_text(encoding="utf-8")
	).js_code
	changes = sorted(change_data, key=lambda item: item["Change"])
	values = [item["Change"] for item in changes]
	maximum = max(abs(value) for value in values) if values else 0
	padding = maximum * 0.24 if maximum else 1
	options["baseOption"]["yAxis"]["data"] = [item["Component"] for item in changes]
	options["baseOption"]["xAxis"]["min"] = min(0, min(values, default=0)) - padding
	options["baseOption"]["xAxis"]["max"] = max(0, max(values, default=0)) + padding

	options["baseOption"]["series"][0]["data"] = [
		{
			"value": item["Change"],
			"label": {"position": "left" if item["Change"] < 0 else "right"},
			"itemStyle": {
				"color": "#ef4444" if item["Change"] < 0 else "#10b981",
			},
		}
		for item in changes
	]
	return options
