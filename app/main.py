import json
import streamlit as st
from pathlib import Path
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from streamlit_echarts import JsCode, st_echarts

from utils.add_record import display_new_record_window, display_raw_data_window
from utils.data_processing import get_csv_to_df
from utils.inputs import get_date_from_slider, get_monthly_expenses_from_slider
from utils.kpis import format_kpi_value
from utils.income_spending import display_income_spending_window
from utils.forecasting import MODEL_NAMES, forecast_net_worth
from utils.main_chart_options import build_asset_composition_options, build_component_change_options
from utils.advanced_wealth_charts import (
	build_composition_chart_options,
	build_distribution_chart_options,
	build_drawdown_chart_options,
	build_liquidity_chart_options,
)


CHART_HEIGHT = 390


@st.cache_data(ttl=300, max_entries=1, show_spinner=False)
def _load_wealth_history(csv_path, modified_ns, file_size):
	return get_csv_to_df(csv_path)


@st.cache_data(max_entries=4, show_spinner=False)
def _cached_forecast_net_worth(history, horizon):
	return forecast_net_worth(history, horizon=horizon)


def _style_wealth_chart(figure, height=CHART_HEIGHT):
	figure.update_layout(
		template="plotly_white",
		height=height,
		font={"family": "Inter, -apple-system, BlinkMacSystemFont, sans-serif", "color": "#334155"},
		paper_bgcolor="rgba(0,0,0,0)",
		plot_bgcolor="rgba(0,0,0,0)",
		margin={"l": 16, "r": 18, "t": 68, "b": 18},
		title={"font": {"size": 17, "color": "#0f172a"}, "x": 0.02, "xanchor": "left"},
		legend={"orientation": "h", "y": 1.04, "x": 0, "title": None,
			"bgcolor": "rgba(255,255,255,0.82)", "borderwidth": 0},
		hoverlabel={"bgcolor": "#0f172a", "font": {"color": "white", "size": 12}},
		hovermode="x unified",
		bargap=0.28,
	)
	figure.update_xaxes(showgrid=False, zeroline=False, linecolor="#e2e8f0",
		fixedrange=False, showspikes=True, spikemode="across", spikesnap="cursor",
		spikecolor="#94a3b8", spikethickness=1)
	figure.update_yaxes(gridcolor="#edf2f7", zeroline=False, tickformat=",.2f",
		fixedrange=False, showspikes=True, spikemode="across", spikesnap="cursor",
		spikecolor="#94a3b8", spikethickness=1)
	return figure


def _show_wealth_chart(st, figure, height=CHART_HEIGHT):
	st.plotly_chart(
		_style_wealth_chart(figure, height),
		width="stretch",
		config={"displaylogo": False, "responsive": True},
	)


def _last_snapshot_on_or_before(history, cutoff):
	eligible = history.loc[pd.to_datetime(history["Date"]) <= cutoff]
	return eligible.iloc[-1] if not eligible.empty else None


def _build_wealth_analysis(history):
	analysis = history.copy()
	analysis["Peak net worth"] = analysis["Total"].cummax()
	analysis["Drawdown"] = analysis["Total"] - analysis["Peak net worth"]
	analysis["Drawdown (%)"] = (
		analysis["Drawdown"].div(analysis["Peak net worth"].where(analysis["Peak net worth"] != 0)) * 100
	)
	analysis["Debt"] = analysis["Debt"].abs() if "Debt" in analysis else 0
	analysis["Home equity"] = (
		analysis["Home Equity"]
		if "Home Equity" in analysis
		else analysis.get("House", 0) - analysis["Debt"]
	)
	analysis["Liquid assets"] = sum(
		(analysis[column].clip(lower=0) for column in ("Cash", "Stocks", "Crypto") if column in analysis),
		start=pd.Series(0, index=analysis.index, dtype=float),
	)
	asset_components = [
		column for column in ("Cash", "Stocks", "Crypto", "House", "Blocked")
		if column in analysis
	]
	analysis["Gross assets"] = analysis[asset_components].clip(lower=0).sum(axis=1)
	analysis["Debt / assets (%)"] = (
		analysis["Debt"].div(analysis["Gross assets"].where(analysis["Gross assets"] != 0)) * 100
	)
	analysis["Debt / liquid assets (%)"] = (
		analysis["Debt"].div(analysis["Liquid assets"].where(analysis["Liquid assets"] != 0)) * 100
	)
	analysis["Snapshot change"] = analysis["Total"].diff()
	analysis["Snapshot change (%)"] = analysis["Total"].pct_change(fill_method=None) * 100
	return analysis


def display_main_window(st, df):
	st.markdown("## Your net worth")
	st.caption("A snapshot of your financial position, how it has changed, and what makes it up.")

	settings_col, expenses_col = st.columns([1.5, 1])
	with settings_col:
		date = get_date_from_slider(df)
	with expenses_col:
		monthly_expenses = get_monthly_expenses_from_slider()
	if date is None or df.empty:
		st.warning("No wealth snapshot is available for the selected date.")
		return

	history = df.iloc[:date + 1].copy()
	current = history.iloc[-1]
	previous = history.iloc[-2] if len(history) > 1 else None
	net_worth = float(current["Total"])
	previous_net_worth = float(previous["Total"]) if previous is not None else None
	net_worth_change = net_worth - previous_net_worth if previous_net_worth is not None else None
	debt = abs(float(current.get("Debt", 0)))
	asset_columns = [
		column for column in ("Cash", "Stocks", "Crypto", "House", "Blocked")
		if column in history.columns
	]
	gross_assets = sum(max(float(current[column]), 0) for column in asset_columns)
	previous_gross_assets = (
		sum(max(float(previous[column]), 0) for column in asset_columns)
		if previous is not None
		else None
	)
	gross_assets_change = (
		gross_assets - previous_gross_assets
		if previous_gross_assets is not None
		else None
	)
	previous_debt = abs(float(previous.get("Debt", 0))) if previous is not None else None
	debt_change = debt - previous_debt if previous_debt is not None else None
	fire_target = monthly_expenses * 12 * 25
	financial_independence_months = net_worth / monthly_expenses
	previous_financial_independence_months = (
		previous_net_worth / monthly_expenses if previous_net_worth is not None else None
	)
	financial_independence_change = (
		financial_independence_months - previous_financial_independence_months
		if previous_financial_independence_months is not None
		else None
	)

	st.markdown("#### Wealth snapshot")
	metrics = st.columns(4)
	with metrics[0]:
		with st.container(border=True):
			st.metric(
				"Net worth",
				format_kpi_value(net_worth),
				format_kpi_value(net_worth_change) if net_worth_change is not None else None,
				help="Total wealth as recorded in your workbook. The delta compares with the previous snapshot.",
			)
			st.caption(f"Snapshot · {pd.to_datetime(current['Date']):%d %b %Y}")
	with metrics[1]:
		with st.container(border=True):
			st.metric(
				"Gross assets",
				format_kpi_value(gross_assets),
				format_kpi_value(gross_assets_change) if gross_assets_change is not None else None,
			)
			st.caption("Positive asset balances")
	with metrics[2]:
		with st.container(border=True):
			st.metric(
				"Debt",
				format_kpi_value(debt),
				format_kpi_value(debt_change) if debt_change is not None else None,
				delta_color="inverse",
			)
			debt_ratio = debt / gross_assets * 100 if gross_assets else 0
			st.caption(f"{debt_ratio:.2f}% of identified gross assets")
	with metrics[3]:
		with st.container(border=True):
			st.metric(
				"Financial independence",
				f"{financial_independence_months / 12:,.2f} years",
				(
					f"{financial_independence_change / 12:+,.2f} years"
					if financial_independence_change is not None
					else None
				),
			)
			st.caption(f"{financial_independence_months:,.2f} months at your selected expense level")

	progress = min(max(net_worth / fire_target, 0), 1) if fire_target else 0
	progress_col, target_col = st.columns([2, 1])
	with progress_col:
		st.markdown("**Progress toward your FIRE target**")
		st.progress(progress, text=f"{progress:.2%} of {format_kpi_value(fire_target)}")
	with target_col:
		remaining = max(fire_target - net_worth, 0)
		st.metric("Remaining to target", format_kpi_value(remaining))

	with st.expander("Plan a custom wealth goal", expanded=False):
		goal_col, horizon_col = st.columns(2)
		with goal_col:
			goal_target = st.number_input(
				"Target net worth",
				min_value=0.0,
				value=max(float(net_worth) * 1.25, 1000.0),
				step=1000.0,
				format="%.2f",
			)
		with horizon_col:
			goal_months = st.number_input("Target horizon (months)", min_value=1, max_value=360, value=12, step=1)
		goal_gap = max(goal_target - net_worth, 0)
		required_monthly = goal_gap / goal_months
		goal_progress = min(max(net_worth / goal_target, 0), 1) if goal_target else 0
		goal_progress_col, goal_result_col = st.columns([2, 1])
		with goal_progress_col:
			st.progress(goal_progress, text=f"{goal_progress:.2%} of {format_kpi_value(goal_target)}")
		with goal_result_col:
			if goal_gap <= 0:
				st.success("Goal already reached")
			else:
				st.metric("Required monthly growth", format_kpi_value(required_monthly), help="Net of deposits and withdrawals needed each month")

	st.markdown("#### Net worth over time")
	chart_col, allocation_col = st.columns([1.65, 1])
	with chart_col:
		with st.container(border=True):
			rolling_average = history["Total"].rolling(12, min_periods=1).mean()
			wealth_chart_config = Path(__file__).resolve().parent / "utils"
			with (wealth_chart_config / "wealth_chart_options.json").open(encoding="utf-8") as config_file:
				wealth_history_options = json.load(config_file)
			wealth_history_base = wealth_history_options["baseOption"]
			wealth_history_base["tooltip"]["formatter"] = JsCode(
				(wealth_chart_config / "wealth_chart_tooltip.js").read_text(encoding="utf-8")
			).js_code
			wealth_history_base["xAxis"]["data"] = pd.to_datetime(history["Date"]).dt.strftime("%b %Y").tolist()
			wealth_history_base["series"][0]["data"] = history["Total"].tolist()
			wealth_history_base["series"][1]["data"] = rolling_average.tolist()
			st_echarts(
				options=wealth_history_options,
				height=f"clamp(260px, 60vw, {CHART_HEIGHT}px)",
				width="100%",
			)
	with allocation_col:
		with st.container(border=True):
			allocation = pd.DataFrame(
				[
					{"Asset": label, "Value": max(float(current[column]), 0)}
					for label, column in (
						("Cash", "Cash"),
						("Stocks", "Stocks"),
						("Crypto", "Crypto"),
						("Home equity", "Home Equity"),
						("Blocked", "Blocked"),
					)
					if column in current.index and float(current[column]) > 0
				]
			)
			if not allocation.empty:
				st_echarts(
					options=build_asset_composition_options(allocation),
					height=f"{CHART_HEIGHT}px",
					width="100%",
				)
			else:
				st.info("No positive asset balances are available for this snapshot.")

	st.markdown("#### What changed")
	change_col, balance_col = st.columns([1, 1])
	with change_col:
		with st.container(border=True):
			components = [
				("Cash", "Cash"),
				("Stocks", "Stocks"),
				("Crypto", "Crypto"),
				("Home equity", "Home Equity"),
				("Debt", "Debt"),
				("Blocked", "Blocked"),
			]
			change_data = []
			for label, column in components:
				if column not in history.columns:
					continue
				value = float(current[column])
				old_value = float(previous[column]) if previous is not None else 0
				change_data.append({"Component": label, "Change": round(value - old_value, 2)})
			if change_data:
				st_echarts(
					options=build_component_change_options(change_data),
					height=f"{CHART_HEIGHT}px",
					width="100%",
				)
	with balance_col:
		if "Balance of the month" in history.columns:
			with st.container(border=True):
				balance = history[["Date", "Balance of the month"]].copy()
				balance["Average"] = balance["Balance of the month"].rolling(12, min_periods=1).mean()
				chart_config = Path(__file__).resolve().parent / "utils"
				with (chart_config / "monthly_balance_chart_options.json").open(encoding="utf-8") as config_file:
					balance_options = json.load(config_file)
				balance_base = balance_options["baseOption"]
				balance_base["tooltip"]["formatter"] = JsCode(
					(chart_config / "wealth_chart_tooltip.js").read_text(encoding="utf-8")
				).js_code
				balance_base["xAxis"]["data"] = pd.to_datetime(balance["Date"]).dt.strftime("%b %Y").tolist()
				balance_base["series"][0]["data"] = [
					{
						"value": value,
						"itemStyle": {"color": "#10b981" if value >= 0 else "#ef4444"},
					}
					for value in balance["Balance of the month"].tolist()
				]
				balance_base["series"][1]["data"] = balance["Average"].tolist()
				st_echarts(
					options=balance_options,
					height=f"{CHART_HEIGHT}px",
					width="100%",
				)

	with st.expander("Snapshot details"):
		details = pd.DataFrame(
			[
				{"Measure": label, "Value": float(current[column])}
				for label, column in (
					("Net worth", "Total"),
					("Cash", "Cash"),
					("Stocks", "Stocks"),
					("Crypto", "Crypto"),
					("House", "House"),
					("Debt", "Debt"),
					("Blocked", "Blocked"),
					("Home equity", "Home Equity"),
				)
				if column in current.index
			]
		)
		st.dataframe(
			details,
			hide_index=True,
			width="stretch",
			column_config={"Value": st.column_config.NumberColumn(format="%.2f €")},
		)
		snapshot_export = history.copy()
		snapshot_export["Date"] = pd.to_datetime(snapshot_export["Date"]).dt.strftime("%Y-%m-%d")
		st.download_button(
			"Download visible history as CSV",
			data=snapshot_export.to_csv(index=False, float_format="%.2f").encode("utf-8"),
			file_name="wealth_history.csv",
			mime="text/csv",
			width="stretch",
		)

	st.markdown("#### Advanced wealth insights")
	st.caption(
		"Historical drawdowns, liquidity and wealth composition. Snapshot changes are "
		"not investment returns: they can include savings, withdrawals and asset valuations."
	)
	analysis = _build_wealth_analysis(history)
	valid_drawdowns = analysis["Drawdown (%)"].dropna()
	max_drawdown = valid_drawdowns.min() if not valid_drawdowns.empty else 0
	current_drawdown = (
		analysis["Drawdown (%)"].iloc[-1]
		if pd.notna(analysis["Drawdown (%)"].iloc[-1])
		else 0
	)
	initial_net_worth = float(analysis["Total"].iloc[0])
	elapsed_years = (
		(analysis["Date"].iloc[-1] - analysis["Date"].iloc[0]).days / 365.25
		if len(analysis) > 1
		else 0
	)
	annualized_growth = None
	if initial_net_worth > 0 and net_worth > 0 and elapsed_years > 0:
		annualized_growth = ((net_worth / initial_net_worth) ** (1 / elapsed_years) - 1) * 100
	snapshot_changes = analysis["Snapshot change"].dropna()
	change_volatility = snapshot_changes.std() if len(snapshot_changes) > 1 else None

	current_date = pd.to_datetime(current["Date"])
	current_month_end = current_date + pd.offsets.MonthEnd(0)
	previous_month_end = current_date - pd.DateOffset(years=1)
	previous_month_end = previous_month_end + pd.offsets.MonthEnd(0)
	two_years_ago_month_end = current_date - pd.DateOffset(years=2)
	two_years_ago_month_end = two_years_ago_month_end + pd.offsets.MonthEnd(0)

	previous_year_snapshot = _last_snapshot_on_or_before(analysis, previous_month_end)
	two_years_ago_snapshot = _last_snapshot_on_or_before(analysis, two_years_ago_month_end)

	last_year_change = (
		net_worth - float(previous_year_snapshot["Total"])
		if previous_year_snapshot is not None
		else None
	)
	previous_year_change = (
		float(previous_year_snapshot["Total"])
		- float(two_years_ago_snapshot["Total"])
		if previous_year_snapshot is not None and two_years_ago_snapshot is not None
		else None
	)
	change_difference = (
		last_year_change - previous_year_change
		if last_year_change is not None and previous_year_change is not None
		else None
	)

	analysis_metrics = st.columns(4)
	with analysis_metrics[0]:
		with st.container(border=True):
			st.metric(
				"Change during the last year",
				format_kpi_value(last_year_change) if last_year_change is not None else "—",
				format_kpi_value(change_difference) if change_difference is not None else None,
				help="The big number compares Dec 2025 with Dec 2026. The green text is the difference between that change and the Dec 2024–Dec 2025 change.",
			)
			st.caption(
				f"Dec 2024–Dec 2025 difference: {format_kpi_value(previous_year_change)}"
				if previous_year_change is not None
				else "Previous-year comparison unavailable"
			)
	with analysis_metrics[1]:
		with st.container(border=True):
			st.metric(
				"Annualized wealth growth",
				f"{annualized_growth:+.2f}%" if annualized_growth is not None else "—",
			)
			st.caption("CAGR; not adjusted for deposits or withdrawals")
	with analysis_metrics[2]:
		with st.container(border=True):
			st.metric("Largest drawdown", f"{max_drawdown:.2f}%", delta_color="inverse")
			st.caption(f"Current drawdown: {current_drawdown:.2f}% from peak")
	with analysis_metrics[3]:
		with st.container(border=True):
			st.metric("Snapshot change volatility", format_kpi_value(change_volatility) if change_volatility is not None else "—")
			st.caption("Standard deviation of wealth changes between snapshots")

	drawdown_col, composition_col = st.columns([1, 1.25])
	with drawdown_col:
		with st.container(border=True):
			st_echarts(
				options=build_drawdown_chart_options(analysis),
				height=f"{CHART_HEIGHT}px",
				width="100%",
			)
	with composition_col:
		with st.container(border=True):
			st_echarts(
				options=build_composition_chart_options(analysis),
				height=f"{CHART_HEIGHT}px",
				width="100%",
			)

	liquidity_col, distribution_col = st.columns([1, 1.25])
	with liquidity_col:
		with st.container(border=True):
			st_echarts(
				options=build_liquidity_chart_options(analysis),
				height=f"{CHART_HEIGHT}px",
				width="100%",
			)
	with distribution_col:
		with st.container(border=True):
			change_history = analysis.dropna(subset=["Snapshot change"]).copy()
			if not change_history.empty:
				st_echarts(
					options=build_distribution_chart_options(change_history),
					height=f"{CHART_HEIGHT}px",
					width="100%",
				)
			else:
				st.info("At least two snapshots are needed to analyze wealth changes.")

def display_forecast_window(st, df):
	st.markdown("## Net worth forecast lab")
	st.caption(
		"Compare trend-based scenarios, see how they performed on recent history, "
		"and inspect the projected portfolio path."
	)
	settings, model_column = st.columns([1, 1.5])
	with settings:
		horizon = st.slider(
			"Forecast horizon",
			min_value=3,
			max_value=36,
			value=12,
			step=3,
			format="%.2f months",
		)

	try:
		result = _cached_forecast_net_worth(df[["Date", "Total"]], horizon)
	except ValueError as error:
		st.warning(str(error))
		return
	except (ArithmeticError, FloatingPointError) as error:
		st.error(f"The forecast could not be calculated: {error}")
		return

	metrics = result["metrics"].set_index("Model")
	best_model = metrics.drop(index="Last value baseline")["RMSE"].idxmin()
	with model_column:
		selected_model = st.selectbox(
			"Model to highlight",
			options=list(MODEL_NAMES),
			index=list(MODEL_NAMES).index(best_model),
			help="Defaults to the model with the lowest RMSE on the held-out backtest.",
		)

	projection = result["projection"]
	last_value = result["last_observed"]
	projected_value = float(projection[selected_model].iloc[-1])
	model_score = metrics.loc[selected_model]

	summary = st.columns(4)
	with summary[0]:
		with st.container(border=True):
			st.metric("Latest net worth", format_kpi_value(last_value))
			st.caption(f"Observed · {result['last_date']:%b %Y}")
	with summary[1]:
		with st.container(border=True):
			st.metric(
				f"Projected in {horizon} months",
				format_kpi_value(projected_value),
				format_kpi_value(projected_value - last_value),
			)
			st.caption(selected_model)
	with summary[2]:
		with st.container(border=True):
			st.metric("Backtest RMSE", format_kpi_value(model_score["RMSE"]))
			st.caption(f"{result['holdout_months']} held-out months")
	with summary[3]:
		with st.container(border=True):
			st.metric("Backtest sMAPE", f"{model_score['sMAPE (%)']:.2f}%")
			st.caption("Symmetric percentage error")

	with st.expander("Scenario stress test", expanded=False):
		shock_col, contribution_col = st.columns(2)
		with shock_col:
			shock = st.slider("Market shock", -50, 50, 0, 5, format="%.2f%%", key="forecast_market_shock")
		with contribution_col:
			monthly_contribution = st.number_input(
				"Monthly net contribution",
				min_value=-100000.0,
				max_value=100000.0,
				value=0.0,
				step=100.0,
				format="%.2f",
				key="forecast_monthly_contribution",
			)
		scenario_value = projected_value * (1 + shock / 100) + monthly_contribution * horizon
		scenario_gap = scenario_value - projected_value
		scenario_cols = st.columns(2)
		with scenario_cols[0]:
			st.metric("Scenario in " + str(horizon) + " months", format_kpi_value(scenario_value), format_kpi_value(scenario_gap))
		with scenario_cols[1]:
			st.caption("Scenario combines a one-time market shock with steady monthly net contributions or withdrawals.")

	st.info(
		"These are scenarios based only on historical net-worth patterns. They do not "
		"account for future contributions, withdrawals, property changes, or market shocks."
	)

	history = result["history"]
	backtest = result["backtest"]
	model_colors = {
		"Linear regression": "#2563eb",
		"Holt linear trend": "#8b5cf6",
		"Last value baseline": "#94a3b8",
	}

	projection_chart = go.Figure()
	projection_chart.add_trace(
		go.Scatter(
			x=history.index,
			y=history.values,
			name="Observed net worth",
			mode="lines",
			line={"color": "#334155", "width": 3},
		)
	)
	for model_name in MODEL_NAMES:
		projection_chart.add_trace(
			go.Scatter(
				x=projection["Date"],
				y=projection[model_name],
				name=model_name,
				mode="lines",
				line={
					"color": model_colors[model_name],
					"width": 4 if model_name == selected_model else 2,
					"dash": "solid" if model_name == selected_model else "dash",
				},
			)
		)
	projection_chart.add_trace(
		go.Scatter(
			x=projection["Date"],
			y=projection["Model consensus"],
			name="Model consensus",
			mode="lines",
			line={"color": "#0f172a", "width": 2, "dash": "dot"},
		)
	)
	projection_chart.add_shape(
		type="line",
		x0=result["last_date"],
		x1=result["last_date"],
		y0=0,
		y1=1,
		xref="x",
		yref="paper",
		line={"width": 1, "dash": "dot", "color": "#94a3b8"},
	)
	projection_chart.add_annotation(
		x=result["last_date"],
		y=1,
		xref="x",
		yref="paper",
		text="Forecast starts",
		showarrow=False,
		xanchor="left",
		yanchor="bottom",
		font={"color": "#64748b", "size": 11},
	)
	projection_chart.update_layout(
		title="Historical net worth and model scenarios",
		hovermode="x unified",
		yaxis_title="Net worth (€)",
		xaxis={"tickformat": "%b %Y"},
	)
	projection_chart.update_traces(
		hovertemplate="%{x|%b %Y}<br>%{y:,.2f} €<extra>%{fullData.name}</extra>",
	)
	_show_wealth_chart(st, projection_chart, height=CHART_HEIGHT)

	st.markdown("#### Held-out backtest")
	st.caption(
		f"Each forecast model was fit without the final {result['holdout_months']} months, "
		"then recursively projected across that unseen period. Lower errors indicate a closer fit."
	)
	st.caption(
		"Snapshots are reduced to each month's last recorded net worth. Missing months "
		"between observations are linearly interpolated."
	)

	backtest_chart = go.Figure()
	backtest_chart.add_trace(
		go.Scatter(
			x=backtest["Date"],
			y=backtest["Actual"],
			name="Actual",
			mode="lines+markers",
			line={"color": "#0f172a", "width": 3},
			marker={"size": 7},
		)
	)
	for name in [*MODEL_NAMES, "Last value baseline"]:
		backtest_chart.add_trace(
			go.Scatter(
				x=backtest["Date"],
				y=backtest[name],
				name=name,
				mode="lines",
				line={
					"color": model_colors[name],
					"width": 2,
					"dash": "dot" if name == "Last value baseline" else "solid",
				},
			)
		)
	backtest_chart.update_layout(
		title="Predicted vs. actual net worth",
		hovermode="x unified",
		yaxis_title="Net worth (€)",
		xaxis={"tickformat": "%b %Y"},
	)
	backtest_chart.update_traces(
		hovertemplate="%{x|%b %Y}<br>%{y:,.2f} €<extra>%{fullData.name}</extra>",
	)

	backtest_columns = st.columns([1.2, 1])
	with backtest_columns[0]:
		with st.container(border=True):
			_show_wealth_chart(st, backtest_chart, height=CHART_HEIGHT)
	with backtest_columns[1]:
		with st.container(border=True):
			st.dataframe(
				result["metrics"],
				hide_index=True,
				width="stretch",
				column_config={
					"MAE": st.column_config.NumberColumn(format="%.2f €"),
					"RMSE": st.column_config.NumberColumn(format="%.2f €"),
					"sMAPE (%)": st.column_config.NumberColumn(format="%.2f%%"),
				},
			)
			st.caption("MAE and RMSE are measured in euros.")

	with st.expander("Forecast values"):
		st.dataframe(
			projection[["Date", *MODEL_NAMES, "Model consensus"]],
			hide_index=True,
			width="stretch",
			column_config={
				name: st.column_config.NumberColumn(format="%.2f €")
				for name in [*MODEL_NAMES, "Model consensus"]
			},
		)


def main():
	"""
	Main function for creating a financial dashboard using Streamlit.

	Returns:
		None
	"""
	# Set the page configuration
	st.set_page_config(layout="wide", page_title="My Money Dashboard", page_icon="💰")

	# Load the wealth history from CSV
	csv_file = Path(__file__).resolve().parent / "database" / "data.csv"
	csv_stat = csv_file.stat()
	df = _load_wealth_history(
		str(csv_file),
		csv_stat.st_mtime_ns,
		csv_stat.st_size,
	)

	# Add a column for the difference between the house value and the mortgage
	df['Home Equity'] = abs(df['House']) - abs(df['Debt'])

	logo_center = st.columns([1, 2, 1])[1]
	with logo_center:
		st.image(
			str(Path(__file__).resolve().parent / "assets" / "logo.jpeg"),
			width="stretch",
		)

	# Create the dashboard tabs
	tab1, tab2, tab3, tab4, tab5 = st.tabs(
		["Main", "Forecast", "Add new record", "Raw data", "Income vs. spending vs. investment"]
	)
	with tab1:
		display_main_window(st, df)	
	with tab2:
		display_forecast_window(st, df)
	with tab3:
		display_new_record_window(st)
	with tab4:
		display_raw_data_window(st)
	with tab5:
		display_income_spending_window(st)

if __name__ == '__main__':
	main()
