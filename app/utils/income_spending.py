import calendar
from io import BytesIO
import re
import unicodedata
from zipfile import BadZipFile

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st


def _normalize_text(value):
	if pd.isna(value):
		return ""
	text = unicodedata.normalize("NFKD", str(value))
	text = "".join(character for character in text if not unicodedata.combining(character))
	return re.sub(r"\s+", " ", text).strip().lower()


def _sheet_type(sheet_name):
	name = _normalize_text(sheet_name)
	if any(term in name for term in ("gasto", "expense", "spend")):
		return "Spending"
	if any(term in name for term in ("ingreso", "income", "earning")):
		return "Income"
	return None


def _column_index(header, kind):
	normalized = [_normalize_text(value) for value in header]
	if kind == "date":
		candidates = ("fecha y hora", "fecha", "date", "datetime", "transaction date")
	elif kind == "category":
		candidates = ("categoria", "category")
	elif kind == "currency":
		candidates = ("divisa predeterminada", "default currency", "currency")
	else:
		candidates = (
			"cantidad en la divisa predeterminada",
			"amount",
			"importe",
			"monto",
			"value",
		)
	for candidate in candidates:
		for index, value in enumerate(normalized):
			if value == candidate or (kind == "amount" and candidate in value):
				return index
	return None


@st.cache_data(show_spinner=False, ttl=3600, max_entries=1)
def _parse_income_spending_workbook(workbook_bytes):
	transactions = []
	found_types = set()

	with pd.ExcelFile(BytesIO(workbook_bytes)) as workbook:
		for sheet_name in workbook.sheet_names:
			transaction_type = _sheet_type(sheet_name)
			if transaction_type is None:
				continue

			header_sample = workbook.parse(
				sheet_name,
				header=None,
				nrows=10,
			)
			header_row = None
			column_indexes = None
			for row_index in range(len(header_sample)):
				header = header_sample.iloc[row_index].tolist()
				indexes = {
					kind: _column_index(header, kind)
					for kind in ("date", "category", "amount", "currency")
				}
				if all(indexes[kind] is not None for kind in ("date", "category", "amount")):
					header_row = row_index
					column_indexes = indexes
					break

			if header_row is None:
				raise ValueError(
					f"Could not find date, category, and amount columns in the "
					f"'{sheet_name}' sheet."
				)

			selected_columns = [
				(kind, index) for kind, index in column_indexes.items() if index is not None
			]
			selected_by_index = sorted(selected_columns, key=lambda item: item[1])
			data = workbook.parse(
				sheet_name,
				header=None,
				skiprows=header_row + 1,
				usecols=[index for _, index in selected_by_index],
				names=[kind.title() for kind, _ in selected_by_index],
			)
			data = data[[kind.title() for kind, _ in selected_columns]]
			data["Date"] = pd.to_datetime(data["Date"], errors="coerce")
			data["Amount"] = pd.to_numeric(data["Amount"], errors="coerce")
			has_transaction_data = data[["Date", "Category", "Amount"]].notna().any(axis=1)
			invalid_rows = has_transaction_data & (data["Date"].isna() | data["Amount"].isna())
			if invalid_rows.any():
				raise ValueError(
					f"The '{sheet_name}' sheet has {int(invalid_rows.sum())} transaction "
					"row(s) with an invalid date or amount."
				)
			data = data.loc[has_transaction_data].copy()
			data["Category"] = data["Category"].fillna("Uncategorized").astype(str).str.strip()
			data["Amount"] = data["Amount"].abs()
			data["Workbook type"] = transaction_type
			transactions.append(data)
			found_types.add(transaction_type)

	if not transactions or found_types != {"Income", "Spending"}:
		raise ValueError(
			"Workbook must contain income and spending sheets (for example, "
			"'Ingresos' and 'Gastos')."
		)

	return pd.concat(transactions, ignore_index=True)


def read_income_spending_workbook(uploaded_file):
	"""Read income and spending sheets from an uploaded financial workbook."""
	return _parse_income_spending_workbook(uploaded_file.getvalue())


def get_investment_categories(transactions):
	return sorted(
		category for category in transactions["Category"].dropna().unique()
		if any(term in _normalize_text(category) for term in ("invers", "invest"))
	)


def summarize_transactions(
	transactions,
	investment_categories,
	start_date=None,
	end_date=None,
):
	investment_categories = {_normalize_text(category) for category in investment_categories}
	summary = transactions.copy()
	is_investment = summary["Category"].map(
		lambda category: _normalize_text(category) in investment_categories
	)
	summary["Type"] = summary["Workbook type"]
	summary.loc[is_investment, "Type"] = "Investment"
	summary["Month"] = summary["Date"].dt.to_period("M").dt.to_timestamp()

	monthly = (
		summary.groupby(["Month", "Type"])["Amount"]
		.sum()
		.unstack(fill_value=0)
		.reindex(columns=["Income", "Spending", "Investment"], fill_value=0)
	)
	first_month = pd.Timestamp(start_date or summary["Date"].min()).to_period("M").to_timestamp()
	last_month = pd.Timestamp(end_date or summary["Date"].max()).to_period("M").to_timestamp()
	month_index = pd.date_range(first_month, last_month, freq="MS", name="Month")
	monthly = monthly.reindex(month_index, fill_value=0).reset_index()
	return summary, monthly


def create_funds_flow_chart(summary):
	"""Build an illustrative allocation flow, balancing any deficit with prior savings."""
	income_by_category = (
		summary[summary["Type"] == "Income"]
		.groupby("Category")["Amount"]
		.sum()
		.sort_values(ascending=False)
	)
	spending_by_category = (
		summary[summary["Type"] == "Spending"]
		.groupby("Category")["Amount"]
		.sum()
		.sort_values(ascending=False)
	)
	income_total = income_by_category.sum()
	spending_total = spending_by_category.sum()
	investment_total = summary.loc[summary["Type"] == "Investment", "Amount"].sum()
	outflows = spending_total + investment_total

	if income_total == 0 and outflows == 0:
		return None

	income_sources = income_by_category.head(6)
	if len(income_by_category) > len(income_sources):
		income_sources.loc["Other income"] = income_by_category.iloc[6:].sum()

	spending_destinations = spending_by_category.head(6)
	if len(spending_by_category) > len(spending_destinations):
		spending_destinations.loc["Other spending"] = spending_by_category.iloc[6:].sum()

	labels = []
	node_colors = []

	def add_node(label, color):
		if label not in labels:
			labels.append(label)
			node_colors.append(color)
		return labels.index(label)

	sources = []
	targets = []
	values = []
	links = []
	income_color = "#1abc9c"
	spending_color = "#e74c3c"
	investment_color = "#3498db"
	hub = add_node("Available funds", "#64748b")

	for category, amount in income_sources.items():
		source = add_node(f"Income · {category}", income_color)
		sources.append(source)
		targets.append(hub)
		values.append(float(amount))
		links.append(income_color)

	prior_savings = max(outflows - income_total, 0)
	if prior_savings > 0:
		source = add_node("Prior savings / other funds", "#94a3b8")
		sources.append(source)
		targets.append(hub)
		values.append(float(prior_savings))
		links.append("#94a3b8")

	for category, amount in spending_destinations.items():
		target = add_node(f"Spending · {category}", spending_color)
		sources.append(hub)
		targets.append(target)
		values.append(float(amount))
		links.append(spending_color)

	if investment_total > 0:
		target = add_node("Investments", investment_color)
		sources.append(hub)
		targets.append(target)
		values.append(float(investment_total))
		links.append(investment_color)

	surplus = max(income_total - outflows, 0)
	if surplus > 0:
		target = add_node("Remaining / surplus", "#a78bfa")
		sources.append(hub)
		targets.append(target)
		values.append(float(surplus))
		links.append("#a78bfa")

	figure = go.Figure(
		go.Sankey(
			arrangement="snap",
			node={
				"label": labels,
				"color": node_colors,
				"pad": 18,
				"thickness": 18,
				"line": {"color": "white", "width": 0.5},
			},
			link={
				"source": sources,
				"target": targets,
				"value": values,
				"color": links,
				"customdata": [f"{value:,.2f}" for value in values],
				"hovertemplate": "<b>%{source.label}</b> → <b>%{target.label}</b><br>%{customdata} €<extra></extra>",
			},
		)
	)
	figure.update_layout(
		title="Illustrative allocation of income",
		height=max(420, 32 * len(labels)),
		margin={"l": 8, "r": 8, "t": 48, "b": 8},
	)
	return figure


def _style_chart(figure, height=380):
	figure.update_layout(
		template="plotly_white",
		height=height,
		font={"family": "Inter, -apple-system, BlinkMacSystemFont, sans-serif", "color": "#334155"},
		paper_bgcolor="rgba(0,0,0,0)",
		plot_bgcolor="rgba(0,0,0,0)",
		margin={"l": 16, "r": 18, "t": 82, "b": 22},
		title={"font": {"size": 17, "color": "#0f172a"}, "x": 0.02, "y": 1, "xanchor": "left"},
		legend={"orientation": "h", "y": 0.96, "x": 0, "title": None,
			"bgcolor": "rgba(255,255,255,0.82)", "borderwidth": 0},
		hoverlabel={"bgcolor": "#0f172a", "font": {"color": "white", "size": 12}},
		hovermode="x unified",
		bargap=0.22,
	)
	figure.update_xaxes(showgrid=False, zeroline=False, linecolor="#e2e8f0",
		showspikes=True, spikemode="across", spikesnap="cursor",
		spikecolor="#94a3b8", spikethickness=1)
	figure.update_yaxes(
		gridcolor="#edf2f7",
		zeroline=False,
		linecolor="#e2e8f0",
		tickformat=",.2f",
		showspikes=True, spikemode="across", spikesnap="cursor",
		spikecolor="#94a3b8", spikethickness=1,
	)
	return figure


def _show_chart(st, figure, height=380):
	st.plotly_chart(
		_style_chart(figure, height),
		width="stretch",
		config={"displaylogo": False, "responsive": True},
	)


def display_income_spending_window(st):
	st.markdown("## Income, spending & investments")
	st.caption("A clearer picture of where your money comes from, where it goes, and what you invest.")
	with st.container(border=True):
		upload_col, info_col = st.columns([1.2, 1])
		with upload_col:
			uploaded_file = st.file_uploader(
				"Choose your Excel workbook",
				type=["xlsx"],
				help="The workbook needs income and spending sheets, such as 'Ingresos' and 'Gastos'.",
				key="income_spending_workbook",
			)
		with info_col:
			st.markdown("**Workbook-ready analysis**")
			st.caption("Upload an `.xlsx` file with separate income and spending sheets. Investments are classified separately.")
	if uploaded_file is None:
		st.info("Upload a workbook above to open your personalized financial overview.")
		return

	try:
		transactions = read_income_spending_workbook(uploaded_file)
	except (ValueError, KeyError, OSError, ImportError, BadZipFile) as error:
		st.error(f"Could not read this workbook: {error}")
		return

	min_date = transactions["Date"].min().date()
	max_date = transactions["Date"].max().date()
	with st.container(border=True):
		st.markdown("#### Analysis settings")
		filter_col, category_col = st.columns([1, 1.5])
		with filter_col:
			selected_dates = st.date_input(
				"Date range",
				value=(min_date, max_date),
				min_value=min_date,
				max_value=max_date,
				key=f"transaction_dates_{uploaded_file.name}",
			)
		with category_col:
			categories = sorted(transactions["Category"].dropna().unique())
			default_investment_categories = get_investment_categories(transactions)
			investment_categories = st.multiselect(
				"Categories treated as investments",
				options=categories,
				default=default_investment_categories,
				key=f"investment_categories_{uploaded_file.name}",
				help="Selected categories are shown as investments, never as spending.",
			)
	if not isinstance(selected_dates, (tuple, list)) or len(selected_dates) != 2:
		st.info("Select both a start and end date to display the analysis.")
		return
	start_date, end_date = selected_dates
	if start_date > end_date:
		st.error("The start date must be on or before the end date.")
		return
	filtered_transactions = transactions[
		transactions["Date"].dt.date.between(start_date, end_date)
	].copy()
	if filtered_transactions.empty:
		st.warning("No transactions were found in this date range.")
		return

	summary, monthly = summarize_transactions(
		filtered_transactions,
		investment_categories,
		start_date=start_date,
		end_date=end_date,
	)
	monthly["Year"] = monthly["Month"].dt.year
	monthly["Month number"] = monthly["Month"].dt.month
	monthly["Net after spending & investments"] = (
		monthly["Income"] - monthly["Spending"] - monthly["Investment"]
	)

	totals = summary.groupby("Type")["Amount"].sum()
	income_total = totals.get("Income", 0)
	spending_total = totals.get("Spending", 0)
	investment_total = totals.get("Investment", 0)
	currencies = (
		transactions["Currency"].dropna().astype(str).str.strip().unique()
		if "Currency" in transactions.columns
		else []
	)
	currency = f" {currencies[0]}" if len(currencies) == 1 else ""
	if len(currencies) > 1:
		st.warning("Multiple currencies were found; totals are shown without currency conversion.")

	st.markdown("#### At a glance")
	metric_columns = st.columns(4)
	metrics = [
		("Income", income_total, "All incoming transactions"),
		("Spending", spending_total, "Investments excluded"),
		("Invested", investment_total, "Tracked separately"),
		("Net cash flow", income_total - spending_total - investment_total, "Income less spending & investing"),
	]
	for column, (label, amount, help_text) in zip(metric_columns, metrics):
		with column:
			with st.container(border=True):
				st.metric(label, f"{amount:,.2f}{currency}")
				st.caption(help_text)
	st.caption(f"Period: {start_date:%d %b %Y} — {end_date:%d %b %Y}")
	export_transactions = summary.copy()
	export_transactions["Date"] = export_transactions["Date"].dt.strftime("%Y-%m-%d")
	st.download_button(
		"Download filtered transactions",
		data=export_transactions.to_csv(index=False).encode("utf-8"),
		file_name="filtered_transactions.csv",
		mime="text/csv",
		width="content",
	)

	monthly_count = max(len(monthly), 1)
	average_income = income_total / monthly_count
	average_spending = spending_total / monthly_count
	average_investment = investment_total / monthly_count
	savings_rate = (
		(income_total - spending_total - investment_total) / income_total * 100
		if income_total
		else 0
	)
	investment_rate = investment_total / income_total * 100 if income_total else 0

	st.markdown("#### Monthly averages")
	average_columns = st.columns(4)
	average_metrics = [
		("Avg. income", average_income, "per calendar month"),
		("Avg. spending", average_spending, "per calendar month"),
		("Avg. invested", average_investment, "per calendar month"),
		("Savings rate", savings_rate, "after spending & investing"),
	]
	for column, (label, amount, description) in zip(average_columns, average_metrics):
		with column:
			with st.container(border=True):
				st.metric(
					label,
					f"{amount:.2f}%" if label == "Savings rate" else f"{amount:,.2f}{currency}",
				)
				st.caption(description)

	top_category = (
		summary.loc[summary["Type"] == "Spending"]
		.groupby("Category")["Amount"]
		.sum()
		.sort_values(ascending=False)
	)
	banner_columns = st.columns([1.2, 1, 1])
	with banner_columns[0]:
		if income_total == 0:
			st.info("No income was recorded in this period, so a savings rate cannot be calculated.")
		elif savings_rate < 0:
			deficit = abs(income_total - spending_total - investment_total)
			st.warning(f"Outflows exceeded income by {deficit:,.2f}{currency} across the selected period.")
		else:
			st.success(f"You kept **{savings_rate:.2f}%** of income after spending and investing.")
	with banner_columns[1]:
		if top_category.empty or spending_total == 0:
			st.info("No spending recorded in this period.")
		else:
			category_share = top_category.iloc[0] / spending_total * 100
			st.info(
				f"**{top_category.index[0]}** is your top spending category "
				f"at {category_share:.2f}% of expenses."
			)
	with banner_columns[2]:
		if income_total:
			st.info(f"Investments account for **{investment_rate:.2f}%** of income.")
		else:
			st.info("Investment rate is unavailable without recorded income.")

	st.markdown("#### Monthly cash flow")
	st.caption("Compare your monthly totals and see how income is split between spending and investing.")
	left, right = st.columns(2)
	with left:
		with st.container(border=True):
			monthly_bar = px.bar(
				monthly,
				x="Month",
				y=["Income", "Spending", "Investment"],
				barmode="group",
				title="Monthly income, spending, and investments",
				labels={"value": "Amount", "variable": "Type", "Month": "Month"},
				color_discrete_map={
					"Income": "#1abc9c",
					"Spending": "#e74c3c",
					"Investment": "#3498db",
				},
			)
			monthly_bar.update_traces(
				marker={"line": {"width": 0.5, "color": "white"}},
				texttemplate="%{y:,.2f}",
				textposition="outside",
				cliponaxis=False,
			)
			monthly_bar.update_layout(
				xaxis={"tickformat": "%b %Y"},
				uniformtext={"mode": "hide", "minsize": 8},
			)
			_show_chart(st, monthly_bar, height=380)
	with right:
		with st.container(border=True):
			monthly_area = px.area(
				monthly,
				x="Month",
				y=["Income", "Spending", "Investment"],
				title="Monthly cash-flow mix",
				labels={"value": "Amount", "variable": "Type", "Month": "Month"},
				color_discrete_map={
					"Income": "#1abc9c",
					"Spending": "#e74c3c",
					"Investment": "#3498db",
				},
			)
			monthly_area.update_traces(line={"width": 2.5})
			monthly_area.update_layout(xaxis={"tickformat": "%b %Y"})
			_show_chart(st, monthly_area, height=380)

	st.markdown("#### Spending breakdown")
	st.caption("Investments are kept out of this view so you can focus on actual expenses.")
	spending_by_category = (
		summary[summary["Type"] == "Spending"]
		.groupby("Category", as_index=False)["Amount"]
		.sum()
		.sort_values("Amount", ascending=True)
	)
	if not spending_by_category.empty:
		with st.container(border=True):
			spending_chart = px.bar(
					spending_by_category,
					x="Amount",
					y="Category",
					orientation="h",
					title="Spending by category",
					color="Amount",
					color_continuous_scale=["#dbeafe", "#2563eb"],
					labels={"Amount": "Total spent", "Category": ""},
				)
			spending_chart.update_traces(
				text=spending_by_category["Amount"],
				texttemplate="%{x:,.2f}",
				textposition="outside",
				cliponaxis=False,
				hovertemplate="%{y}<br>%{x:,.2f}<extra></extra>",
			)
			spending_chart.update_layout(
				showlegend=False,
				coloraxis_showscale=False,
				xaxis={"rangemode": "tozero", "tickformat": ",.2f", "title": "Amount"},
				yaxis={"categoryorder": "array", "categoryarray": spending_by_category["Category"]},
			)
			_show_chart(
				st,
				spending_chart,
				height=max(380, 34 * len(spending_by_category) + 100),
			)

	st.subheader("Year and seasonality comparisons")
	st.caption("Compare annual patterns and spot recurring peaks or changes over time.")
	annual = (
		monthly.groupby("Year", as_index=False)[["Income", "Spending", "Investment"]]
		.sum()
		.sort_values("Year")
	)
	with st.container(border=True):
		annual_chart = px.line(
				annual,
				x="Year",
				y=["Income", "Spending", "Investment"],
				markers=True,
				line_shape="spline",
				title="Annual income, spending & investing",
				labels={"value": "Amount", "variable": "Type", "Year": "Year"},
				color_discrete_map={
					"Income": "#1abc9c",
					"Spending": "#e74c3c",
					"Investment": "#3498db",
				},
			)
		annual_chart.update_traces(
			line={"width": 3},
			marker={"size": 9, "line": {"width": 1.5, "color": "white"}},
			hovertemplate="%{x}<br>%{y:,.2f}<extra>%{fullData.name}</extra>",
		)
		annual_chart.update_layout(xaxis={"dtick": 1})
		_show_chart(st, annual_chart, height=420)

	metric_to_compare = st.selectbox(
		"Metric for same-month comparison",
		["Spending", "Income", "Investment", "Net after spending & investments"],
		key=f"seasonality_metric_{uploaded_file.name}",
	)
	monthly_comparison = (
		monthly.groupby(["Year", "Month number"], as_index=False)[metric_to_compare]
		.sum()
		.sort_values(["Year", "Month number"])
	)
	monthly_comparison["Month name"] = monthly_comparison["Month number"].map(
		lambda month: calendar.month_abbr[month]
	)
	with st.container(border=True):
		_show_chart(st, px.line(
				monthly_comparison,
				x="Month name",
				y=metric_to_compare,
				color="Year",
				markers=True,
				category_orders={"Month name": list(calendar.month_abbr[1:])},
				title=f"Same-month comparison · {metric_to_compare}",
				labels={"Month name": "Month", metric_to_compare: "Amount"},
				color_discrete_sequence=px.colors.qualitative.Safe,
			), height=420)

	year_change = annual.copy()
	for metric in ("Income", "Spending", "Investment"):
		change = annual[metric].pct_change(fill_method=None) * 100
		year_change[f"{metric} change"] = change.replace(
			[float("inf"), float("-inf")], float("nan")
		)
	if len(annual) > 1:
		change_columns = ["Income change", "Spending change", "Investment change"]
		change_values = year_change.iloc[1:][change_columns].to_numpy(dtype=float)
		change_labels = [
			[f"{value:+.2f}%" if pd.notna(value) else "—" for value in row]
			for row in change_values
		]
		change_values = change_values.clip(-100, 100)
		heatmap = go.Figure(
			go.Heatmap(
				z=change_values.T,
				x=year_change.iloc[1:]["Year"],
				y=["Income", "Spending", "Investment"],
				text=[list(row) for row in zip(*change_labels)],
				texttemplate="%{text}",
				colorscale=[
					[0, "#ef4444"],
					[0.5, "#f8fafc"],
					[1, "#10b981"],
				],
				zmin=-100,
				zmax=100,
				zmid=0,
				colorbar={"title": "Change", "ticksuffix": "%"},
				hovertemplate="%{y}<br>%{x}: %{text}<extra></extra>",
			)
		)
		heatmap.update_layout(
			title="Year-over-year change",
			xaxis_title="Compared with previous year",
			yaxis_title=None,
		)
		with st.container(border=True):
			_show_chart(st, heatmap, height=280)
	else:
		st.info("Select a date range covering at least two years to see year-over-year change.")

	st.markdown("#### Monthly variability")
	st.caption(
		"Each box shows the spread of monthly totals: the center line is the median, "
		"the box covers the middle half, and points represent individual months."
	)
	monthly_distribution = monthly.melt(
		id_vars=["Month"],
		value_vars=["Income", "Spending", "Investment"],
		var_name="Type",
		value_name="Monthly amount",
	)
	with st.container(border=True):
		distribution_chart = px.box(
			monthly_distribution,
			x="Type",
			y="Monthly amount",
			color="Type",
			points="all",
			color_discrete_map={
				"Income": "#1abc9c",
				"Spending": "#e74c3c",
				"Investment": "#3498db",
			},
			title="How much do monthly totals vary?",
			hover_data={"Month": True},
		)
		distribution_chart.update_traces(
			jitter=0.28,
			pointpos=0,
			marker={"size": 6, "opacity": 0.65},
		)
		distribution_chart.update_layout(
			showlegend=False,
			yaxis={"title": "Monthly amount", "zeroline": True, "zerolinecolor": "#94a3b8"},
		)
		_show_chart(st, distribution_chart, height=410)

	monthly_statistics = (
		monthly[
			["Income", "Spending", "Investment", "Net after spending & investments"]
		]
		.agg(["mean", "median", "std", "min", "max"])
		.rename(
			index={
				"mean": "Average",
				"median": "Median",
				"std": "Standard deviation",
				"min": "Lowest month",
				"max": "Highest month",
			}
		)
	)
	with st.expander("Advanced monthly statistics"):
		st.caption(
			"Standard deviation measures month-to-month dispersion. A larger value means "
			"the monthly amount varies more around its average."
		)
		st.dataframe(
			monthly_statistics,
			width="stretch",
			column_config={
				column: st.column_config.NumberColumn(format="%.2f")
				for column in monthly_statistics.columns
			},
		)

	st.subheader("Where the money went")
	st.caption("A high-level flow from income through spending and investments.")
	sankey = create_funds_flow_chart(summary)
	if sankey is not None:
		with st.container(border=True):
			_show_chart(st, sankey, height=max(450, 32 * len(sankey.data[0].node.label)))
		with st.expander("How to read this flow"):
			st.caption(
				"This is an illustrative allocation, not account-level transaction tracing. "
				"If spending and investments exceed income in the selected period, the "
				"difference is shown as prior savings or other funds."
			)

	with st.expander("View monthly data"):
		st.dataframe(
			monthly.drop(columns=["Year", "Month number"])
			.set_index("Month")
			.sort_index(ascending=False),
			width="stretch",
			column_config={
				column: st.column_config.NumberColumn(format="%.2f")
				for column in (
					"Income",
					"Spending",
					"Investment",
					"Net after spending & investments",
				)
			},
		)
