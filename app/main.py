import streamlit as st
from datetime import datetime, timedelta
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from utils import *

from utils.income_spending import display_income_spending_window


def _style_wealth_chart(figure, height=390):
	figure.update_layout(
		template="plotly_white",
		height=height,
		font={"family": "Inter, -apple-system, BlinkMacSystemFont, sans-serif", "color": "#334155"},
		paper_bgcolor="rgba(0,0,0,0)",
		plot_bgcolor="rgba(0,0,0,0)",
		margin={"l": 12, "r": 12, "t": 62, "b": 18},
		title={"font": {"size": 17, "color": "#0f172a"}, "x": 0.02, "xanchor": "left"},
		legend={"orientation": "h", "y": 1.08, "x": 0, "title": None},
		hoverlabel={"bgcolor": "#0f172a", "font": {"color": "white"}},
	)
	figure.update_xaxes(showgrid=False, zeroline=False, linecolor="#e2e8f0")
	figure.update_yaxes(gridcolor="#edf2f7", zeroline=False, tickformat=",.0f")
	return figure


def _show_wealth_chart(st, figure, height=390):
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
			st.caption(f"{debt_ratio:.1f}% of identified gross assets")
	with metrics[3]:
		with st.container(border=True):
			st.metric(
				"Financial independence",
				f"{financial_independence_months / 12:,.1f} years",
				(
					f"{financial_independence_change / 12:+,.1f} years"
					if financial_independence_change is not None
					else None
				),
			)
			st.caption(f"{financial_independence_months:,.0f} months at your selected expense level")

	progress = min(max(net_worth / fire_target, 0), 1) if fire_target else 0
	progress_col, target_col = st.columns([2, 1])
	with progress_col:
		st.markdown("**Progress toward your FIRE target**")
		st.progress(progress, text=f"{progress:.1%} of {format_kpi_value(fire_target)}")
	with target_col:
		remaining = max(fire_target - net_worth, 0)
		st.metric("Remaining to target", format_kpi_value(remaining))

	st.markdown("#### Net worth over time")
	chart_col, allocation_col = st.columns([1.65, 1])
	with chart_col:
		with st.container(border=True):
			rolling_average = history["Total"].rolling(12, min_periods=1).mean()
			wealth_history = go.Figure()
			wealth_history.add_trace(
				go.Scatter(
					x=history["Date"],
					y=history["Total"],
					name="Net worth",
					mode="lines",
					line={"color": "#2563eb", "width": 3},
					fill="tozeroy",
					fillcolor="rgba(37, 99, 235, 0.10)",
					hovertemplate="%{x|%b %Y}<br>Net worth: %{y:,.0f} €<extra></extra>",
				)
			)
			wealth_history.add_trace(
				go.Scatter(
					x=history["Date"],
					y=rolling_average,
					name="12-month average",
					mode="lines",
					line={"color": "#f59e0b", "width": 2, "dash": "dash"},
					hovertemplate="%{x|%b %Y}<br>Average: %{y:,.0f} €<extra></extra>",
				)
			)
			wealth_history.update_layout(
				title="Net worth trend",
				hovermode="x unified",
				yaxis_title="Value (€)",
			)
			_show_wealth_chart(st, wealth_history, height=440)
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
					texttemplate="<b>%{label}</b><br>%{value:,.0f} €<br>%{percentRoot:.0%}",
					hovertemplate="%{label}<br>%{value:,.2f} €<extra></extra>",
				)
				_show_wealth_chart(st, treemap, height=440)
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
				change_data.append({"Component": label, "Change": value - old_value})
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
				component_change.update_traces(
					hovertemplate="%{y}<br>%{x:+,.0f} €<extra></extra>"
				)
				_show_wealth_chart(st, component_change, height=360)
	with balance_col:
		if "Balance of the month" in history.columns:
			with st.container(border=True):
				balance = history[["Date", "Balance of the month"]].copy()
				balance["Average"] = balance["Balance of the month"].rolling(12, min_periods=1).mean()
				balance_chart = go.Figure()
				balance_chart.add_trace(
					go.Bar(
						x=balance["Date"],
						y=balance["Balance of the month"],
						name="Monthly balance",
						marker_color=[
							"#10b981" if value >= 0 else "#ef4444"
							for value in balance["Balance of the month"]
						],
						hovertemplate="%{x|%b %Y}<br>Balance: %{y:,.0f} €<extra></extra>",
					)
				)
				balance_chart.add_trace(
					go.Scatter(
						x=balance["Date"],
						y=balance["Average"],
						name="12-month average",
						mode="lines",
						line={"color": "#0f172a", "width": 2},
					)
				)
				balance_chart.update_layout(
					title="Monthly balance & average",
					hovermode="x unified",
					yaxis_title="Value (€)",
				)
				_show_wealth_chart(st, balance_chart, height=360)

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
			st.caption(f"{period_change_pct:+.1f}% since {analysis['Date'].iloc[0]:%b %Y}" if period_change_pct is not None else "Percentage change unavailable")
	with analysis_metrics[1]:
		with st.container(border=True):
			st.metric(
				"Annualized wealth growth",
				f"{annualized_growth:+.1f}%" if annualized_growth is not None else "—",
			)
			st.caption("CAGR; not adjusted for deposits or withdrawals")
	with analysis_metrics[2]:
		with st.container(border=True):
			st.metric("Largest drawdown", f"{max_drawdown:.1f}%", delta_color="inverse")
			st.caption(f"Current drawdown: {current_drawdown:.1f}% from peak")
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
					hovertemplate="%{x|%b %Y}<br>Below prior peak: %{y:.1f}%<extra></extra>",
				)
			)
			drawdown_chart.update_layout(
				title="Peak-to-trough drawdown",
				yaxis_title="Below previous peak (%)",
				yaxis_ticksuffix="%",
				hovermode="x unified",
			)
			_show_wealth_chart(st, drawdown_chart, height=390)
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
			composition_chart.update_layout(hovermode="x unified")
			_show_wealth_chart(st, composition_chart, height=390)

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
			)
			_show_wealth_chart(st, liquidity_chart, height=390)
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
				change_chart.update_layout(hovermode="x")
				_show_wealth_chart(st, change_chart, height=390)
			else:
				st.info("At least two snapshots are needed to analyze wealth changes.")

def display_forecast_window(st, df):
	# Three sliders for the ARIMA model in 3 columns
	# col1, col2, col3 = st.columns(3)
	# with col1:
	# 	p = st.slider("Number of AR terms (p)", 0, 5, 1)
	# with col2:
	# 	d = st.slider("Number of Differences (d)", 0, 2, 1)
	# with col3:
	# 	q = st.slider("Number of MA terms (q)", 0, 5, 1)
	# df_forecast, aic, bic = total_asset_forecast_line_chart(df, p, d, q)
	# col1, col2, col3 = st.columns(3)
	# with col1:
	# 	with st.container(border=True):
	# 		forecast_1y = df_forecast['predicted_assets'].iloc[-1]
	# 		current_nw = df['Total'].iloc[-1]
	# 		diff = forecast_1y - current_nw
	# 		st.metric("In one year you will have", format_kpi_value(forecast_1y), format_kpi_value(diff))
	# with col2:
	# 	with st.container(border=True):
	# 		str_value = f"{aic:,.2f}"
	# 		str_value = str_value.replace(".", "|").replace(",", ".").replace("|", ",")
	# 		st.metric("AIC: Akaike Information Criterion", "{}".format(str_value))
	# with col3:
	# 	with st.container(border=True):
	# 		str_value = f"{bic:,.2f}"
	# 		str_value = str_value.replace(".", "|").replace(",", ".").replace("|", ",")
	# 		st.metric("BIC: Bayesian Information Criterion", "{}".format(str_value))
	pass


def main():
	"""
	Main function for creating a financial dashboard using Streamlit.

	Returns:
		None
	"""
	# Set the page configuration
	st.set_page_config(layout="wide", page_title="My Money Dashboard", page_icon="💰")

	# Load the data from an Excel file
	xls_file = 'My_Money.xlsx'
	df = get_excel_to_df(xls_file)

	# Add a column for the difference between the house value and the mortgage
	df['Home Equity'] = abs(df['House']) - abs(df['Debt'])

	# Create the dashboard with two windows
	tab1, tab2, tab3, tab4 = st.tabs(["Main", "Forecast", "Add new record", "Income vs. spending vs. investment"])
	with tab1:
		display_main_window(st, df)	
	with tab2:
		display_forecast_window(st, df)
	with tab3:
		display_new_record_window(st)
	with tab4:
		display_income_spending_window(st)

if __name__ == '__main__':
	main()
