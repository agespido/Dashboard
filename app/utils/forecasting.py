import numpy as np
import pandas as pd
import streamlit as st
from sklearn.linear_model import LinearRegression
from statsmodels.tsa.holtwinters import ExponentialSmoothing


MODEL_NAMES = {
	"Linear regression": "Linear regression",
	"Holt linear trend": "Holt linear trend",
}


def monthly_net_worth(df):
	"""Return a monthly net-worth series, filling only gaps between observations."""
	history = df[["Date", "Total"]].copy()
	history["Date"] = pd.to_datetime(history["Date"], errors="coerce")
	history["Total"] = pd.to_numeric(history["Total"], errors="coerce")
	history = history.dropna(subset=["Date", "Total"]).sort_values("Date")
	if history.empty:
		return pd.Series(dtype=float, name="Net worth")

	history["Month"] = history["Date"].dt.to_period("M")
	monthly = history.groupby("Month")["Total"].last().astype(float)
	full_index = pd.period_range(monthly.index.min(), monthly.index.max(), freq="M")
	monthly = monthly.reindex(full_index).interpolate(method="linear", limit_area="inside")
	monthly.index = monthly.index.to_timestamp()
	monthly.name = "Net worth"
	return monthly


def _features(values, target_index):
	return np.array(
		[
			target_index,
			values[target_index - 1],
			values[target_index - 2],
			values[target_index - 3],
			values[target_index - 6],
			values[target_index - 12],
			np.mean(values[target_index - 3:target_index]),
			np.mean(values[target_index - 6:target_index]),
			np.std(values[target_index - 6:target_index]),
		],
		dtype=float,
	)


def _make_model(name):
	if name == "Linear regression":
		return LinearRegression()
	raise ValueError(f"Unknown forecast model: {name}")


def _training_data(values, end_index):
	target_indexes = range(12, end_index)
	features = np.vstack([_features(values, index) for index in target_indexes])
	targets = np.asarray([values[index] for index in target_indexes], dtype=float)
	return features, targets


def _recursive_forecast(model, history, steps):
	values = list(np.asarray(history, dtype=float))
	predictions = []
	for _ in range(steps):
		prediction = float(model.predict(_features(values, len(values)).reshape(1, -1))[0])
		values.append(prediction)
		predictions.append(prediction)
	return np.asarray(predictions)


def _forecast_model(name, history, steps):
	history = np.asarray(history, dtype=float)
	if name == "Holt linear trend":
		model = ExponentialSmoothing(
			history,
			trend="add",
			damped_trend=False,
			initialization_method="estimated",
		).fit(
			smoothing_level=0.5,
			smoothing_trend=0.1,
			optimized=False,
		)
		return np.asarray(model.forecast(steps), dtype=float)

	model = _make_model(name)
	features, targets = _training_data(history, len(history))
	model.fit(features, targets)
	return _recursive_forecast(model, history, steps)


@st.cache_data(show_spinner=False, max_entries=8)
def forecast_net_worth(df, horizon=12):
	"""Backtest and forecast net worth using linear regression and Holt trend."""
	monthly = monthly_net_worth(df)
	if len(monthly) < 24:
		raise ValueError(
			"At least 24 monthly net-worth observations are needed for a reliable "
			"training and backtest split."
		)
	if horizon < 1:
		raise ValueError("Forecast horizon must be at least one month.")

	values = monthly.to_numpy(dtype=float)
	holdout = min(12, max(3, len(values) // 5))
	cutoff = len(values) - holdout
	if cutoff <= 12:
		raise ValueError("There are not enough observations before the backtest period.")

	backtest_dates = pd.date_range(
		start=monthly.index[cutoff],
		periods=holdout,
		freq="MS",
	)
	actual = values[cutoff:]
	backtest_predictions = {}
	metrics = []

	for name in MODEL_NAMES:
		predictions = _forecast_model(name, values[:cutoff], holdout)
		backtest_predictions[name] = predictions
		errors = predictions - actual
		denominator = np.abs(predictions) + np.abs(actual)
		smape_values = np.divide(
			2 * np.abs(errors),
			denominator,
			out=np.zeros_like(errors),
			where=denominator != 0,
		)
		metrics.append(
			{
				"Model": name,
				"MAE": float(np.mean(np.abs(errors))),
				"RMSE": float(np.sqrt(np.mean(errors ** 2))),
				"sMAPE (%)": float(np.mean(smape_values) * 100),
			}
		)
	baseline_predictions = np.repeat(values[cutoff - 1], holdout)
	baseline_errors = baseline_predictions - actual
	baseline_denominator = np.abs(baseline_predictions) + np.abs(actual)
	baseline_smape = np.divide(
		2 * np.abs(baseline_errors),
		baseline_denominator,
		out=np.zeros_like(baseline_errors),
		where=baseline_denominator != 0,
	)
	backtest_predictions["Last value baseline"] = baseline_predictions
	metrics.append(
		{
			"Model": "Last value baseline",
			"MAE": float(np.mean(np.abs(baseline_errors))),
			"RMSE": float(np.sqrt(np.mean(baseline_errors ** 2))),
			"sMAPE (%)": float(np.mean(baseline_smape) * 100),
		}
	)

	future_forecasts = {}
	for name in MODEL_NAMES:
		future_forecasts[name] = _forecast_model(name, values, horizon)

	future_dates = pd.date_range(
		start=monthly.index[-1] + pd.offsets.MonthBegin(1),
		periods=horizon,
		freq="MS",
	)
	backtest = pd.DataFrame(
		{
			"Date": backtest_dates,
			"Actual": actual,
			**backtest_predictions,
		}
	)
	projection = pd.DataFrame(
		{
			"Date": future_dates,
			**future_forecasts,
		}
	)
	projection["Model consensus"] = projection[list(MODEL_NAMES)].median(axis=1)

	return {
		"history": monthly,
		"backtest": backtest,
		"metrics": pd.DataFrame(metrics).sort_values("RMSE"),
		"projection": projection,
		"last_observed": float(values[-1]),
		"last_date": monthly.index[-1],
		"holdout_months": holdout,
	}
