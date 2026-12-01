import datetime
import json
import os
import re
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st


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


def _format_snapshot_values(data):
	return {
		key: value
		if key == "Date"
		else f"{float(str(value).replace(',', '.')):.2f}".replace(".", ",")
		for key, value in data.items()
	}


def save_to_json(file_path, data):
	if os.path.exists(file_path):
		existing_data = load_json(file_path)
		if not isinstance(existing_data, list):
			raise ValueError(f"{file_path} must contain a JSON list.")
	else:
		existing_data = []
	existing_data.append(_format_snapshot_values(data))
	_write_json(file_path, existing_data)


def save_to_csv(file_path, data, today):
	df = pd.read_csv(file_path)
	dates = pd.to_datetime(df["Date"], errors="coerce").dt.strftime("%Y-%m-%d")
	if today in dates.values:
		raise ValueError(f"A wealth snapshot already exists for {today}.")
	new_row = {column: 0 for column in df.columns}
	new_row["Date"] = today

	for account in data:
		account_type = account["type"]
		if account_type == "Other":
			account_type = "Blocked"
		if account_type not in df.columns:
			raise ValueError(
				f"The '{account_type}' total column is missing from {file_path}. "
				"Add the column before recording this account type."
			)
		new_row[account_type] += float(account["value"])

	total_columns = ("Cash", "Stocks", "Crypto", "House", "Debt", "Blocked")
	new_row["Total"] = round(sum(float(new_row[column]) for column in total_columns), 2)
	new_row["Balance of the month"] = round(
		new_row["Total"] - float(df.iloc[-1]["Total"]) if not df.empty else 0,
		2,
	)
	new_row["MA 12m"] = (
		pd.concat(
			[
				df["Balance of the month"].iloc[1:],
				pd.Series([new_row["Balance of the month"]]),
			],
			ignore_index=True,
		)
		.tail(12)
		.mean()
	)
	new_row["MA 12m"] = round(float(new_row["MA 12m"]), 2)
	for column in df.columns:
		if column != "Date":
			df[column] = pd.to_numeric(df[column], errors="raise").astype(float)
	df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
	df.to_csv(file_path, index=False, float_format="%.2f")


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
			save_to_csv(csv_path, record_accounts, today)
			save_to_json(history_path, json_out_values)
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
