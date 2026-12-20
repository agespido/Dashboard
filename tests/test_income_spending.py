import io
import unittest

import pandas as pd

from app.utils.income_spending import (
	read_income_spending_workbook,
	summarize_transactions,
)


class IncomeSpendingTests(unittest.TestCase):
	def _workbook(self):
		buffer = io.BytesIO()
		with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
			pd.DataFrame(
				{
					"Notes": ["salary", "investment"],
					"Amount": [3000, 250],
					"Category": ["Salary", "Investment - stocks"],
					"Transaction date": ["2026-01-05", "2026-01-15"],
					"Currency": ["EUR", "EUR"],
					"Unused detail": ["x" * 1000, "y" * 1000],
				}
			).to_excel(writer, sheet_name="Income", index=False, startrow=1)
			pd.DataFrame(
				{
					"Fecha": ["2026-01-20"],
					"Categoría": ["Food"],
					"Importe": [-80],
					"Extra": ["z" * 1000],
				}
			).to_excel(writer, sheet_name="Gastos", index=False)
			pd.DataFrame({"Unrelated": ["not a transaction"]}).to_excel(
				writer, sheet_name="Notes", index=False
			)
		buffer.seek(0)
		return buffer

	def test_reads_only_transaction_columns_from_relevant_sheets(self):
		transactions = read_income_spending_workbook(self._workbook())

		self.assertEqual(
			transactions["Category"].tolist(),
			["Salary", "Investment - stocks", "Food"],
		)
		self.assertEqual(transactions["Amount"].tolist(), [3000, 250, 80])
		self.assertEqual(transactions["Workbook type"].tolist(), ["Income", "Income", "Spending"])
		self.assertEqual(transactions["Currency"].tolist()[:2], ["EUR", "EUR"])
		self.assertNotIn("Unused detail", transactions.columns)
		self.assertNotIn("Extra", transactions.columns)

	def test_summarize_filters_date_range_without_mutating_input(self):
		transactions = read_income_spending_workbook(self._workbook())

		summary, monthly = summarize_transactions(
			transactions,
			["Investment - stocks"],
			start_date=pd.Timestamp("2026-01-10").date(),
			end_date=pd.Timestamp("2026-01-31").date(),
		)

		self.assertEqual(summary["Category"].tolist(), ["Investment - stocks", "Food"])
		self.assertEqual(summary["Type"].tolist(), ["Investment", "Spending"])
		self.assertEqual(monthly[["Income", "Spending", "Investment"]].iloc[0].tolist(), [0, 80, 250])
		self.assertNotIn("Type", transactions.columns)
		self.assertNotIn("Month", transactions.columns)

	def test_summarize_handles_empty_date_range(self):
		transactions = read_income_spending_workbook(self._workbook())

		summary, monthly = summarize_transactions(
			transactions,
			[],
			start_date=pd.Timestamp("2025-01-01").date(),
			end_date=pd.Timestamp("2025-01-31").date(),
		)

		self.assertTrue(summary.empty)
		self.assertEqual(
			monthly.columns.tolist(),
			["Month", "Income", "Spending", "Investment"],
		)


if __name__ == "__main__":
	unittest.main()
