"""Streamlit entry point. Orchestration and display only; no analysis logic here."""
import streamlit as st

st.set_page_config(page_title="DataPulse", page_icon="🩺", layout="wide")
st.title("DataPulse")
st.caption("Dataset health and change-impact monitor")

# TODO (Member B):
# 1. Sidebar: upload old CSV, new CSV, optional .py/.ipynb
# 2. Run analyzers -> trace_impact -> health_score -> explain
# 3. Show gauge, severity counts, findings table, drift charts, code references
# 4. Download buttons for Markdown / JSON report
st.info("Scaffold only. Upload flow coming on the build days.")
