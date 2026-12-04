import streamlit as st
from datetime import datetime
import pandas as pd

def get_monthly_expenses_from_slider():
	with st.container(border=True):
		# Slider with values from 0 to 3000 eur
		monthly_expenses = st.slider('Monthly expenses', 0, 3000, 1000, step=50)
	return monthly_expenses if monthly_expenses > 0 else 1

def get_date_from_slider(df):
	"""
	Creates a Streamlit slider to select a date from a DataFrame and returns the index of the selected date.

	Args:
		df (pd.DataFrame): DataFrame containing the dates.

	Returns:
		int: The row index corresponding to the selected date.
	"""
	try:
		# Ensure the 'Date' column exists
		if 'Date' not in df.columns:
			raise ValueError("The column 'Date' does not exist in the DataFrame.")

		# Convert the 'Date' column to datetime format
		df['Date'] = pd.to_datetime(df['Date'], errors='coerce')
		if df['Date'].isnull().any():
			raise ValueError("Some values in the 'Date' column could not be converted to datetime.")

		# Convert dates to a list of strings for display
		date_labels = df['Date'].dt.strftime('%Y-%m-%d').tolist()

		with st.container(border=True):
			# Create a slider to select the index
			selected_index = st.slider(
				"Select the date",
				min_value=0,
				max_value=len(date_labels) - 1,
				value=len(date_labels) - 1,
				step=1,
				format=None  # No need for a specific format, as we handle labels manually
			)

			# Get the corresponding label for the selected index
			selected_date_label = date_labels[selected_index]
			selected_date_label = datetime.strptime(selected_date_label, '%Y-%m-%d').strftime('%m/%Y')
			
			# Print the selected date label (for debugging purposes)
			st.metric("Selected date", selected_date_label)

		# Return the index of the selected date
		return selected_index

	except ValueError as e:
		st.error(f"Error: {e}")
		return None
	except Exception as e:
		st.error(f"Unexpected error: {e}")
		return None