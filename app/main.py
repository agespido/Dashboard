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


CHART_HEIGHT = 390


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
		use_container_width=True,
		config={"displaylogo": False, "responsive": True},
	)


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
		column for column in ("Cash", "Stocks", "Crypto", "Home equity", "Blocked")
		if column in analysis
	]
	analysis["Gross assets"] = analysis[asset_components].clip(lower=0).sum(axis=1)
	analysis["Debt / assets (%)"] = (
		analysis["Debt"].div(analysis["Gross assets"].where(analysis["Gross assets"] != 0)) * 100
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
				treemap = px.treemap(
					allocation,
					path=["Asset"],
					values="Value",
					color="Asset",
					color_discrete_map={
						"Cash": "#14b8a6",
						"Stocks": "#3b82f6",
						"Crypto": "#8b5cf6",
						"Home equity": "#f59e0b",
						"Blocked": "#94a3b8",
					},
					title="Asset composition",
				)
				treemap.update_traces(
					texttemplate="<b>%{label}</b><br>%{value:,.2f} €<br>%{percentRoot:.2%}",
					hovertemplate="%{label}<br>%{value:,.2f} €<extra></extra>",
				)
				_show_wealth_chart(st, treemap, height=CHART_HEIGHT)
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
				component_change = px.bar(
					pd.DataFrame(change_data).sort_values("Change"),
					x="Change",
					y="Component",
					orientation="h",
					color="Change",
					color_continuous_scale=["#ef4444", "#e2e8f0", "#10b981"],
					color_continuous_midpoint=0,
					title="Change since previous snapshot",
					labels={"Change": "Change (€)", "Component": ""},
				)
				component_change.update_layout(coloraxis_showscale=False)
				component_change.update_layout(
					xaxis={
						"zeroline": True,
						"zerolinewidth": 2,
						"zerolinecolor": "#94a3b8",
						"tickformat": ",.2f",
					},
				)
				component_change.update_traces(
					texttemplate="%{x:+,.2f} €",
					textposition="outside",
					cliponaxis=False,
					hovertemplate="%{y}<br>%{x:+,.2f} €<extra></extra>",
				)
				_show_wealth_chart(st, component_change, height=CHART_HEIGHT)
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
			use_container_width=True,
			column_config={"Value": st.column_config.NumberColumn(format="%.2f €")},
		)
		snapshot_export = history.copy()
		snapshot_export["Date"] = pd.to_datetime(snapshot_export["Date"]).dt.strftime("%Y-%m-%d")
		st.download_button(
			"Download visible history as CSV",
			data=snapshot_export.to_csv(index=False, float_format="%.2f").encode("utf-8"),
			file_name="wealth_history.csv",
			mime="text/csv",
			use_container_width=True,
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
	period_change = net_worth - initial_net_worth
	period_change_pct = (
		(net_worth / initial_net_worth - 1) * 100 if initial_net_worth != 0 else None
	)
	analysis_metrics = st.columns(4)
	with analysis_metrics[0]:
		with st.container(border=True):
			st.metric("Net worth change", format_kpi_value(period_change))
			st.caption(f"{period_change_pct:+.2f}% since {analysis['Date'].iloc[0]:%b %Y}" if period_change_pct is not None else "Percentage change unavailable")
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
			drawdown_chart = go.Figure()
			drawdown_chart.add_trace(
				go.Scatter(
					x=analysis["Date"],
					y=analysis["Drawdown (%)"],
					name="Drawdown",
					mode="lines",
					line={"color": "#ef4444", "width": 2},
					fill="tozeroy",
					fillcolor="rgba(239, 68, 68, 0.16)",
					hovertemplate="%{x|%b %Y}<br>Below prior peak: %{y:.2f}%<extra></extra>",
				)
			)
			drawdown_chart.update_layout(
				title="Peak-to-trough drawdown",
				yaxis_title="Below previous peak (%)",
				yaxis_ticksuffix="%",
				hovermode="x unified",
				xaxis={"tickformat": "%b %Y"},
			)
			drawdown_chart.add_hline(y=0, line_width=1, line_dash="dot", line_color="#94a3b8")
			_show_wealth_chart(st, drawdown_chart, height=CHART_HEIGHT)
	with composition_col:
		with st.container(border=True):
			composition_columns = [
				(column, label) for column, label in (
					("Cash", "Cash"),
					("Stocks", "Stocks"),
					("Crypto", "Crypto"),
					("Home equity", "Home equity"),
					("Blocked", "Blocked"),
				)
				if column in analysis
			]
			composition = analysis[["Date"] + [column for column, _ in composition_columns]].melt(
				id_vars="Date",
				var_name="Component",
				value_name="Value",
			)
			component_names = dict(composition_columns)
			composition["Component"] = composition["Component"].map(component_names)
			composition_chart = px.area(
				composition,
				x="Date",
				y="Value",
				color="Component",
				groupnorm="",
				title="Wealth composition over time",
				color_discrete_map={
					"Cash": "#14b8a6",
					"Stocks": "#3b82f6",
					"Crypto": "#8b5cf6",
					"Home equity": "#f59e0b",
					"Blocked": "#94a3b8",
				},
				labels={"Value": "Value (€)"},
			)
			composition_chart.update_layout(
				hovermode="x unified",
				xaxis={"tickformat": "%b %Y"},
				uniformtext={"mode": "hide", "minsize": 10},
			)
			composition_chart.update_traces(
				hovertemplate="%{x|%b %Y}<br>%{fullData.name}: %{y:,.2f} €<extra></extra>",
				line={"width": 0.5},
			)
			_show_wealth_chart(st, composition_chart, height=CHART_HEIGHT)

	liquidity_col, distribution_col = st.columns([1, 1.25])
	with liquidity_col:
		with st.container(border=True):
			liquidity_chart = go.Figure()
			liquidity_chart.add_trace(
				go.Scatter(
					x=analysis["Date"],
					y=analysis["Liquid assets"],
					name="Cash + stocks + crypto",
					mode="lines",
					line={"color": "#0ea5e9", "width": 3},
					fill="tozeroy",
					fillcolor="rgba(14, 165, 233, 0.12)",
				)
			)
			liquidity_chart.add_trace(
				go.Scatter(
					x=analysis["Date"],
					y=analysis["Debt"],
					name="Debt",
					mode="lines",
					line={"color": "#ef4444", "width": 2},
				)
			)
			liquidity_chart.update_layout(
				title="Liquid assets vs. debt",
				hovermode="x unified",
				yaxis_title="Value (€)",
				xaxis={"tickformat": "%b %Y"},
			)
			liquidity_chart.add_hline(y=0, line_width=1, line_dash="dot", line_color="#94a3b8")
			_show_wealth_chart(st, liquidity_chart, height=CHART_HEIGHT)
	with distribution_col:
		with st.container(border=True):
			change_history = analysis.dropna(subset=["Snapshot change"]).copy()
			if not change_history.empty:
				change_history["Direction"] = change_history["Snapshot change"].map(
					lambda value: "Increase" if value >= 0 else "Decrease"
				)
				change_chart = px.histogram(
					change_history,
					x="Snapshot change",
					color="Direction",
					nbins=min(20, max(5, len(change_history) // 3)),
					barmode="overlay",
					opacity=0.78,
					color_discrete_map={"Increase": "#10b981", "Decrease": "#ef4444"},
					title="Distribution of snapshot changes",
					labels={"Snapshot change": "Change in net worth (€)", "count": "Snapshots"},
				)
				change_chart.update_layout(
					hovermode="x unified",
					xaxis={"title": "Change in net worth (€)", "zeroline": True, "zerolinewidth": 2, "zerolinecolor": "#94a3b8"},
					bargap=0.08,
				)
				change_chart.update_traces(
					opacity=0.72,
					marker={"line": {"width": 0.5, "color": "white"}},
				)
				_show_wealth_chart(st, change_chart, height=CHART_HEIGHT)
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
		result = forecast_net_worth(df, horizon=horizon)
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
				use_container_width=True,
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
			use_container_width=True,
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
	df = get_csv_to_df(str(csv_file))

	# Add a column for the difference between the house value and the mortgage
	df['Home Equity'] = abs(df['House']) - abs(df['Debt'])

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
