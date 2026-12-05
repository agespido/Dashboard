import datetime
import json
import os
import re
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from .data_backup import commit_and_push_database
from .data_processing import recalculate_monthly_balance


ACCOUNT_TYPES = ("Cash", "Stocks", "Crypto", "Other", "Debt", "House", "Blocked")


def get_today_date():
	return datetime.date.today().strftime("%Y-%m-%d")


def load_json(file_path):
	with open(file_path, "r", encoding="utf-8") as file:
		return json.load(file)


def _write_json(file_path, data):
	directory = os.path.dirname(file_path) or "."
	with tempfile.NamedTemporaryFile(
		"w",
		encoding="utf-8",
		dir=directory,
		delete=False,
	) as temporary_file:
		json.dump(data, temporary_file, ensure_ascii=False, indent=4)
		temporary_file.write("\n")
	temporary_path = temporary_file.name
	try:
		os.replace(temporary_path, file_path)
	except OSError:
		os.unlink(temporary_path)
		raise
	commit_and_push_database(
		Path(file_path).resolve().parent,
		f"Update {Path(file_path).name}",
	)


def _format_snapshot_values(data):
	return {
		key: value
		if key == "Date"
		else f"{float(str(value).replace(',', '.')):.2f}".replace(".", ",")
		for key, value in data.items()
	}


def _account_type_totals(accounts, account_values, columns):
	totals = {column: 0.0 for column in columns if column != "Date"}
	for account in accounts:
		account_type = account["type"]
		if account_type == "Other":
			account_type = "Blocked"
		if account_type not in totals:
			raise ValueError(f"The '{account_type}' total column is missing from the CSV.")
		totals[account_type] += float(account_values.get(account["name"], 0))
	return totals


def _build_snapshot_row(accounts, account_values, snapshot_date, history, replace_last=False):
	previous_history = history.iloc[:-1] if replace_last else history
	new_row = {column: 0.0 for column in history.columns}
	new_row["Date"] = snapshot_date
	new_row.update(_account_type_totals(accounts, account_values, history.columns))
	total_columns = ("Cash", "Stocks", "Crypto", "House", "Debt", "Blocked")
	new_row["Total"] = round(sum(float(new_row[column]) for column in total_columns), 2)
	new_row["Balance of the month"] = round(
		new_row["Total"] - float(previous_history.iloc[-1]["Total"])
		if not previous_history.empty
		else 0,
		2,
	)
	new_row["MA 12m"] = (
		pd.concat(
			[
				previous_history["Balance of the month"].iloc[1:],
				pd.Series([new_row["Balance of the month"]]),
			],
			ignore_index=True,
		)
		.tail(12)
		.mean()
	)
	new_row["MA 12m"] = round(float(new_row["MA 12m"]), 2)
	return new_row


def _write_snapshot_pair(csv_path, history_path, csv_history, records):
	targets = (Path(csv_path), Path(history_path))
	contents = (
		csv_history.to_csv(index=False, float_format="%.2f", lineterminator="\n"),
		json.dumps(records, ensure_ascii=False, indent=4) + "\n",
	)
	originals = {path: path.read_bytes() for path in targets}
	temporary_paths = []
	replaced_paths = []
	try:
		for target, content in zip(targets, contents):
			with tempfile.NamedTemporaryFile("wb", dir=target.parent, delete=False) as temporary_file:
				temporary_file.write(content.encode("utf-8"))
			temporary_paths.append(Path(temporary_file.name))
		for temporary_path, target in zip(temporary_paths, targets):
			os.replace(temporary_path, target)
			replaced_paths.append(target)
	except OSError as error:
		rollback_errors = []
		for target in reversed(replaced_paths):
			try:
				with tempfile.NamedTemporaryFile("wb", dir=target.parent, delete=False) as temporary_file:
					temporary_file.write(originals[target])
				os.replace(temporary_file.name, target)
			except OSError as rollback_error:
				rollback_errors.append(f"{target}: {rollback_error}")
		if rollback_errors:
			raise OSError(
				f"Could not update both snapshot files ({error}); rollback failed for "
				+ "; ".join(rollback_errors)
			) from error
		raise
	finally:
		for temporary_path in temporary_paths:
			if temporary_path.exists():
				temporary_path.unlink()
	try:
		commit_and_push_database(targets[0].parent, "Update snapshot data")
	except (OSError, ValueError) as error:
		raise OSError(
			f"Snapshot data was saved locally, but the Git backup failed: {error}"
		) from error


def _save_new_snapshot(csv_path, history_path, data, snapshot_date, record):
	csv_history = pd.read_csv(csv_path)
	dates = pd.to_datetime(csv_history["Date"], format="%Y-%m-%d", errors="coerce")
	if dates.isna().any():
		raise ValueError(f"{csv_path} contains invalid dates.")
	if snapshot_date in dates.dt.strftime("%Y-%m-%d").values:
		raise ValueError(f"A wealth snapshot already exists for {snapshot_date}.")

	records = _read_record_history(history_path)
	if len(records) != len(csv_history):
		raise ValueError(
			"JSON and CSV snapshot counts differ; resolve the mismatch before adding "
			"a snapshot."
		)
	if any(str(item.get("Date", "")) == snapshot_date for item in records):
		raise ValueError(f"A wealth snapshot already exists for {snapshot_date}.")

	derived_columns = {"Balance of the month", "MA 12m"}
	for column in csv_history.columns:
		if column != "Date" and column not in derived_columns:
			csv_history[column] = pd.to_numeric(
				csv_history[column], errors="raise"
			).astype(float)
	csv_history = recalculate_monthly_balance(csv_history)
	account_values = {account["name"]: account["value"] for account in data}
	new_row = _build_snapshot_row(data, account_values, snapshot_date, csv_history)
	updated_csv = pd.concat(
		[csv_history, pd.DataFrame([new_row])],
		ignore_index=True,
	)
	updated_csv = recalculate_monthly_balance(updated_csv)
	updated_records = [*records, _format_snapshot_values(record)]
	_write_snapshot_pair(csv_path, history_path, updated_csv, updated_records)


def _validate_latest_snapshot(history, csv_history):
	if not history or csv_history.empty:
		raise ValueError("There is no snapshot to edit.")
	json_date = str(history[-1].get("Date", ""))
	csv_date = pd.Timestamp(csv_history.iloc[-1]["Date"]).strftime("%Y-%m-%d")
	if json_date != csv_date:
		raise ValueError(
			"The latest JSON and CSV snapshots have different dates; "
			"resolve the mismatch before editing."
		)


def _update_latest_snapshot(
	csv_path, history_path, accounts, records, csv_history, snapshot_date, account_values
):
	_validate_latest_snapshot(records, csv_history)
	derived_columns = {"Balance of the month", "MA 12m"}
	for column in csv_history.columns:
		if column != "Date" and column not in derived_columns:
			csv_history[column] = pd.to_numeric(
				csv_history[column], errors="raise"
			).astype(float)
	csv_history = recalculate_monthly_balance(csv_history)
	parsed_date = pd.to_datetime(snapshot_date, format="%Y-%m-%d", errors="coerce")
	if pd.isna(parsed_date):
		raise ValueError("Enter a valid snapshot date.")
	if len(csv_history) > 1:
		previous_date = pd.to_datetime(csv_history.iloc[-2]["Date"], format="%Y-%m-%d")
		if parsed_date <= previous_date:
			raise ValueError("The edited date must be later than the previous snapshot.")
	other_dates = {str(record.get("Date", "")) for record in records[:-1]}
	if snapshot_date in other_dates:
		raise ValueError(f"A snapshot already exists for {snapshot_date}.")

	record = {"Date": snapshot_date, **account_values}
	formatted_record = _format_snapshot_values(record)
	new_row = _build_snapshot_row(
		accounts,
		account_values,
		snapshot_date,
		csv_history,
		replace_last=True,
	)
	updated_csv = csv_history.copy()
	for column, value in new_row.items():
		updated_csv.at[updated_csv.index[-1], column] = value
	updated_csv = recalculate_monthly_balance(updated_csv)
	updated_records = [*records[:-1], formatted_record]
	_write_snapshot_pair(csv_path, history_path, updated_csv, updated_records)


def _delete_snapshot_at_index(csv_path, history_path, records, csv_history, index):
	if len(records) != len(csv_history):
		raise ValueError(
			"JSON and CSV snapshot counts differ; resolve the mismatch before deleting."
		)
	if index < 0 or index >= len(records):
		raise ValueError("The selected snapshot no longer exists.")
	if len(records) <= 1 or len(csv_history) <= 1:
		raise ValueError("The last remaining snapshot cannot be deleted.")
	_write_snapshot_pair(
		csv_path,
		history_path,
		recalculate_monthly_balance(
			csv_history.drop(csv_history.index[index]).reset_index(drop=True)
		),
		records[:index] + records[index + 1:],
	)


def _validate_accounts(accounts):
	if not isinstance(accounts, list):
		raise ValueError("The account list must be a JSON list.")
	names = []
	for account in accounts:
		if not isinstance(account, dict) or not {"name", "type", "currency"} <= account.keys():
			raise ValueError("Each account needs name, type, and currency metadata.")
		name = str(account["name"]).strip()
		if not name:
			raise ValueError("Account names cannot be empty.")
		if account["type"] not in ACCOUNT_TYPES:
			raise ValueError(
				f"Unsupported account type '{account['type']}'. "
				f"Choose from {', '.join(ACCOUNT_TYPES)}."
			)
		names.append(name.casefold())
	if len(names) != len(set(names)):
		raise ValueError("Account names must be unique.")


def _read_record_history(file_path):
	if not os.path.exists(file_path):
		return []
	history = load_json(file_path)
	if not isinstance(history, list) or any(not isinstance(record, dict) for record in history):
		raise ValueError(f"{file_path} must contain a list of record objects.")
	return history


def _latest_account_balances(history, accounts):
	account_names = {account["name"] for account in accounts}
	latest_balances = {}
	for record in sorted(
		history,
		key=lambda item: str(item.get("Date", "")),
		reverse=True,
	):
		for name in account_names - latest_balances.keys():
			if name not in record or record[name] in (None, ""):
				continue
			try:
				latest_balances[name] = float(str(record[name]).replace(",", "."))
			except ValueError as error:
				raise ValueError(
					f"Invalid historical balance for account '{name}'."
				) from error
	return latest_balances


def _display_account_manager(accounts, account_path, history_path):
	st.markdown("#### Accounts")
	title, add_column = st.columns([1, 0.28])
	with title:
		st.caption("Type and currency are saved as account metadata.")
	with add_column:
		if st.button("+ Add account", key="add_account_button", use_container_width=True):
			st.session_state["account_action"] = ("add", None)

	for account in accounts:
		name_col, type_col, currency_col, edit_col, delete_col = st.columns(
			[4, 1.4, 1, 0.45, 0.45]
		)
		name_col.markdown(f"**{account['name']}**")
		type_col.caption(account["type"])
		currency_col.caption(account["currency"])
		if edit_col.button("✏️", key=f"edit_{account['name']}", help=f"Edit {account['name']}"):
			st.session_state["account_action"] = ("edit", account["name"])
		if delete_col.button("🗑️", key=f"delete_{account['name']}", help=f"Delete {account['name']}"):
			st.session_state["account_action"] = ("delete", account["name"])

	action = st.session_state.get("account_action")
	if not action:
		return

	action_type, selected_name = action
	selected_account = next(
		(account for account in accounts if account["name"] == selected_name),
		None,
	)
	if action_type != "add" and selected_account is None:
		st.session_state.pop("account_action", None)
		return

	if action_type == "delete":
		st.warning(f"Delete **{selected_name}** from future entries? Saved snapshots will be kept.")
		confirm_col, cancel_col = st.columns([1, 8])
		if confirm_col.button("Delete", type="primary", key="confirm_delete_account"):
			try:
				_write_json(
					account_path,
					[account for account in accounts if account["name"] != selected_name],
				)
			except OSError as error:
				st.error(f"Could not delete account: {error}")
			else:
				st.session_state.pop("account_action", None)
				st.rerun()
		if cancel_col.button("Cancel", key="cancel_delete_account"):
			st.session_state.pop("account_action", None)
			st.rerun()
		return

	is_editing = action_type == "edit"
	with st.container(border=True):
		st.markdown("**Edit account**" if is_editing else "**New account**")
		name_value = selected_account["name"] if is_editing else ""
		type_value = selected_account["type"] if is_editing else ACCOUNT_TYPES[0]
		currency_value = selected_account["currency"] if is_editing else "EUR"
		with st.form("account_editor_form", clear_on_submit=not is_editing):
			name_col, type_col, currency_col = st.columns([2, 1, 1])
			with name_col:
				account_name = st.text_input("Name", value=name_value)
			with type_col:
				account_type = st.selectbox(
					"Type",
					options=ACCOUNT_TYPES,
					index=ACCOUNT_TYPES.index(type_value),
				)
			with currency_col:
				account_currency = st.text_input(
					"Currency",
					value=currency_value,
					max_chars=3,
				)
			save_col, cancel_col = st.columns([1, 1])
			with save_col:
				save_account = st.form_submit_button(
					"Save changes" if is_editing else "Add account",
					type="primary",
					use_container_width=True,
				)
			with cancel_col:
				cancel_account = st.form_submit_button("Cancel", use_container_width=True)

		if cancel_account:
			st.session_state.pop("account_action", None)
			st.rerun()
		if save_account:
			clean_name = account_name.strip()
			clean_currency = account_currency.strip().upper()
			conflict = any(
				account["name"].casefold() == clean_name.casefold()
				and account["name"] != selected_name
				for account in accounts
			)
			if not clean_name:
				st.error("Enter an account name.")
			elif conflict:
				st.error("An account with that name already exists.")
			elif not re.fullmatch(r"[A-Z]{3}", clean_currency):
				st.error("Enter a three-letter currency code, such as EUR or USD.")
			else:
				updated_accounts = [
					{
						**account,
						"name": clean_name,
						"type": account_type,
						"currency": clean_currency,
					}
					if is_editing and account["name"] == selected_name
					else account
					for account in accounts
				]
				if not is_editing:
					updated_accounts.append({
						"name": clean_name,
						"type": account_type,
						"currency": clean_currency,
					})
				try:
					_validate_accounts(updated_accounts)
					if is_editing and clean_name != selected_name:
						history = _read_record_history(history_path)
						if any(clean_name in record and selected_name in record for record in history):
							raise ValueError(
								"Historical records already contain both names; "
								"resolve that name collision before renaming."
							)
						updated_history = [
							{
								clean_name if key == selected_name else key: value
								for key, value in record.items()
							}
							for record in history
						]
						if os.path.exists(history_path):
							_write_json(history_path, updated_history)
					_write_json(account_path, updated_accounts)
				except (OSError, ValueError) as error:
					st.error(f"Could not save account: {error}")
				else:
					st.session_state.pop("account_action", None)
					st.rerun()


def display_new_record_window(st):
	database_path = Path(__file__).resolve().parent.parent / "database"
	account_path = str(database_path / "account_list.json")
	history_path = str(database_path / "data_record.json")
	csv_path = str(database_path / "data.csv")
	try:
		accounts = load_json(account_path)
		_validate_accounts(accounts)
	except (OSError, json.JSONDecodeError, ValueError) as error:
		st.error(f"Could not load account configuration: {error}")
		return
	try:
		history = _read_record_history(history_path)
		balance_suggestions = _latest_account_balances(history, accounts)
	except (OSError, json.JSONDecodeError, ValueError) as error:
		st.error(f"Could not load balance suggestions: {error}")
		return
	if "House" not in balance_suggestions and os.path.exists(csv_path):
		wealth_history = pd.read_csv(csv_path)
		if "House" in wealth_history.columns and not wealth_history.empty:
			balance_suggestions["House"] = float(wealth_history.iloc[-1]["House"])

	st.markdown("## Add a wealth snapshot")
	st.markdown("#### Record balances")
	st.caption(
		"Enter each account's current balance. Accounts with the same type are "
		"combined in the historical wealth totals. Currency is stored as metadata; "
		"no foreign-exchange conversion is applied to balances. Enter debt balances "
		"as negative values. Leave a field empty to keep its suggested last value; "
		"enter 0 to record zero."
	)
	if st.button("Retry Git backup", key="retry_snapshot_backup"):
		try:
			commit_and_push_database(database_path, "Retry snapshot data backup")
		except (OSError, ValueError) as error:
			st.error(f"Could not back up local data: {error}")
		else:
			st.success("Local data was committed and pushed to the backup repository.")
	today = get_today_date()
	json_out_values = {"Date": today}
	record_accounts = []
	with st.form("wealth_snapshot_form", clear_on_submit=True):
		left, right = st.columns(2)
		for index, account in enumerate(accounts):
			column = left if index % 2 == 0 else right
			with column:
				suggestion = balance_suggestions.get(account["name"])
				entered_value = st.number_input(
					f"{account['name']} · {account['type']} ({account['currency']})",
					key=f"balance_suggestion_{account['name']}",
					format="%.02f",
					value=None,
					placeholder=(
						f"{suggestion:.2f}" if suggestion is not None else None
					),
				)
			value = suggestion if entered_value is None and suggestion is not None else entered_value
			value = 0.0 if value is None else value
			record_accounts.append({**account, "value": value})
			json_out_values[account["name"]] = f"{value:.2f}".replace(".", ",")
		submitted = st.form_submit_button("Save snapshot", type="primary")

	if submitted:
		try:
			history = _read_record_history(history_path)
			if any(str(record.get("Date", "")) == today for record in history):
				raise ValueError(f"A wealth snapshot already exists for {today}.")
			_save_new_snapshot(
				csv_path,
				history_path,
				record_accounts,
				today,
				json_out_values,
			)
		except (OSError, ValueError, KeyError, pd.errors.ParserError) as error:
			st.error(f"Could not save snapshot: {error}")
			return
		st.success("Wealth snapshot saved.")
		st.dataframe(
			pd.DataFrame(
				[
					{"Account": account["name"], "Type": account["type"], "Balance": account["value"]}
					for account in record_accounts
				]
			),
			hide_index=True,
			use_container_width=True,
			column_config={"Balance": st.column_config.NumberColumn(format="%.2f")},
		)

	st.divider()
	_display_account_manager(accounts, account_path, history_path)


def display_raw_data_window(st):
	database_path = Path(__file__).resolve().parent.parent / "database"
	account_path = database_path / "account_list.json"
	history_path = database_path / "data_record.json"
	csv_path = database_path / "data.csv"
	try:
		accounts = load_json(account_path)
		_validate_accounts(accounts)
		records = _read_record_history(str(history_path))
		csv_history = pd.read_csv(csv_path)
		csv_dates = pd.to_datetime(
			csv_history["Date"], format="%Y-%m-%d", errors="coerce"
		)
		if csv_dates.isna().any():
			raise ValueError(f"{csv_path} contains invalid dates.")
		csv_history["Date"] = csv_dates.dt.strftime("%Y-%m-%d")
		csv_history = recalculate_monthly_balance(csv_history)
	except (OSError, json.JSONDecodeError, pd.errors.ParserError, ValueError) as error:
		st.error(f"Could not load raw snapshot data: {error}")
		return

	st.markdown("## Raw data")
	st.caption(
		"Only the latest snapshot can be edited. Edit account balances here; its "
		"CSV totals will be recalculated from the configured account types. Any "
		"snapshot can be deleted from both files."
	)
	display_history = csv_history.copy()
	if len(records) != len(csv_history):
		st.dataframe(display_history, hide_index=True, use_container_width=True)
		st.error(
			"Snapshot counts differ between files; raw editing is disabled until "
			"the mismatch is resolved."
		)
		return
	display_history.insert(1, "JSON date", [str(record.get("Date", "")) for record in records])
	st.dataframe(
		display_history,
		hide_index=True,
		use_container_width=True,
		column_config={
			column: st.column_config.NumberColumn(format="%.2f")
			for column in display_history.columns
			if column not in ("Date", "JSON date")
		},
	)
	if not records or csv_history.empty:
		st.info("There are no snapshots to edit.")
		return
	try:
		_validate_latest_snapshot(records, csv_history)
		latest_record = records[-1]
		latest_date = pd.to_datetime(
			latest_record["Date"], format="%Y-%m-%d", errors="raise"
		).date()
		configured_names = {account["name"] for account in accounts}
		unconfigured_accounts = sorted(
			set(latest_record) - {"Date"} - configured_names
		)
		account_values = _latest_account_balances(
			[latest_record],
			[*accounts, *[{"name": name} for name in unconfigured_accounts]],
		)
	except (KeyError, ValueError) as error:
		st.error(f"Could not prepare the latest snapshot for editing: {error}")
		return

	with st.form("raw_latest_snapshot_form"):
		snapshot_date = st.date_input("Snapshot date", value=latest_date)
		unconfigured_account_types = {}
		if unconfigured_accounts:
			st.caption("Choose a type for each account not in the account configuration.")
			for name in unconfigured_accounts:
				unconfigured_account_types[name] = st.selectbox(
					f"{name} · account type",
					options=ACCOUNT_TYPES,
					index=None,
					placeholder="Choose an account type",
					key=f"raw_account_type_{name}",
				)
		editor_accounts = [
			*accounts,
			*[
				{
					"name": name,
					"type": unconfigured_account_types[name] or "Unassigned",
					"currency": "EUR",
				}
				for name in unconfigured_accounts
			],
		]
		left, right = st.columns(2)
		for index, account in enumerate(editor_accounts):
			column = left if index % 2 == 0 else right
			with column:
				account_type = account["type"]
				type_label = (
					"Choose type"
					if account_type == "Unassigned"
					else account_type
				)
				account_values[account["name"]] = st.number_input(
					f"{account['name']} · {type_label} ({account['currency']})",
					value=account_values.get(account["name"], 0.0),
					format="%.02f",
					key=f"raw_balance_{account['name']}",
				)
		save_changes = st.form_submit_button("Save changes", type="primary")

	if save_changes:
		unassigned_accounts = [
			name
			for name, account_type in unconfigured_account_types.items()
			if account_type is None
		]
		if unassigned_accounts:
			st.error(
				"Choose an account type for: " + ", ".join(unassigned_accounts)
			)
		else:
			try:
				_update_latest_snapshot(
					str(csv_path),
					str(history_path),
					editor_accounts,
					records,
					csv_history,
					snapshot_date.isoformat(),
					account_values,
				)
			except (OSError, ValueError, KeyError) as error:
				st.error(f"Could not update the latest snapshot: {error}")
			else:
				st.success("The latest snapshot was updated in both data files.")
				st.rerun()

	st.divider()
	selected_index = st.selectbox(
		"Snapshot to delete",
		options=range(len(records)),
		index=len(records) - 1,
		format_func=lambda index: (
			f"CSV {csv_history.iloc[index]['Date']} · "
			f"JSON {records[index].get('Date', '')}"
		),
	)
	selected_csv_date = csv_history.iloc[selected_index]["Date"]
	selected_json_date = records[selected_index].get("Date", "")
	st.warning(
		f"Deleting CSV {selected_csv_date} and JSON {selected_json_date} removes "
		"the corresponding row at this position from both files."
	)
	confirm_delete = st.checkbox(
		"Confirm deletion of the selected snapshot.",
		key=f"confirm_delete_snapshot_{selected_index}",
	)
	if st.button(
		"Delete selected snapshot",
		disabled=not confirm_delete,
		key=f"delete_snapshot_{selected_index}",
	):
		try:
			_delete_snapshot_at_index(
				str(csv_path),
				str(history_path),
				records,
				csv_history,
				selected_index,
			)
		except (OSError, ValueError) as error:
			st.error(f"Could not delete the selected snapshot: {error}")
		else:
			st.success("The selected snapshot was deleted from both data files.")
			st.rerun()
