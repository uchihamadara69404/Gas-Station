import streamlit as st
import plotly.express as px
import pandas as pd
from io import BytesIO

from parser import run_pipeline

st.set_page_config(page_title="Petrol Station Dashboard", layout="wide")
st.title("Petrol Station Dashboard")

uploaded = st.file_uploader("Upload DS Excel (.xlsx)", type=["xlsx"])  # [web:186]

if uploaded:
    with st.spinner("Processing..."):
        daily, monthly, yearly = run_pipeline(uploaded)

    if daily.empty:
        st.error("No data extracted. Check that the file has 'DAILY STATEMENT' + 'Daily Cash Balance' blocks.")
        st.stop()

    c1, c2, c3 = st.columns(3)
    c1.metric("Days", len(daily))
    c2.metric("Years", daily["year"].nunique())
    c3.metric("Date range", f"{daily['date'].min().date()} → {daily['date'].max().date()}")

    st.subheader("Daily trends")
    st.plotly_chart(
        px.line(daily, x="date", y=["total_receipt", "closing_cash_balance"], title="Daily totals"),
        use_container_width=True
    )

    st.subheader("Monthly totals")
    st.plotly_chart(
        px.bar(monthly, x="month", y="Total_Receipt_Sum", title="Monthly Total Receipt"),
        use_container_width=True
    )

    st.subheader("Yearly totals")
    st.plotly_chart(
        px.bar(yearly, x="year", y="Total_Receipt_Sum", title="Yearly Total Receipt"),
        use_container_width=True
    )

    with st.expander("Tables"):
        st.dataframe(daily, use_container_width=True)
        st.dataframe(monthly, use_container_width=True)
        st.dataframe(yearly, use_container_width=True)

    st.subheader("Download outputs")
    st.download_button("Daily CSV", daily.to_csv(index=False), "daily.csv", "text/csv")  # [web:90]
    st.download_button("Monthly CSV", monthly.to_csv(index=False), "monthly.csv", "text/csv")  # [web:90]
    st.download_button("Yearly CSV", yearly.to_csv(index=False), "yearly.csv", "text/csv")  # [web:90]

    out = BytesIO()
    with pd.ExcelWriter(out, engine="xlsxwriter") as writer:
        daily.to_excel(writer, index=False, sheet_name="daily")
        monthly.to_excel(writer, index=False, sheet_name="monthly")
        yearly.to_excel(writer, index=False, sheet_name="yearly")

    st.download_button(
        "Download all (Excel)",
        out.getvalue(),
        "outputs.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )  # [web:90]
