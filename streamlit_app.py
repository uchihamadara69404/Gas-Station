# streamlit_app.py
import streamlit as st
import plotly.express as px
import pandas as pd
from io import BytesIO

from parser import run_pipeline

st.set_page_config(page_title="Petrol Station Dashboard", layout="wide")
st.title("Petrol Station Dashboard")
st.caption("Upload DS Excel (.xlsx) to generate cash, sales, and income/expense analytics.")

# Clean legend labels
METRIC_LABELS = {
    "opening_balance": "Opening balance",
    "closing_cash_balance": "Closing cash balance",
    "total_receipt": "Total receipt",
    "Opening_Balance_Sum": "Opening sum",
    "Closing_Cash_Balance_Sum": "Closing sum",
    "Total_Receipt_Sum": "Receipt sum",
    "sales": "Sales",
    "pump_test": "Pump test",
    "net_sales": "Net sales",
}

uploaded = st.file_uploader("Upload DS Excel (.xlsx)", type=["xlsx"])

if uploaded:
    with st.spinner("Processing..."):
        cash_daily, cash_monthly, cash_yearly, sales_details, sales_summary, income = run_pipeline(uploaded)

    if cash_daily.empty:
        st.error("No data extracted. Check that the file has 'DAILY STATEMENT' + the needed blocks.")
        st.stop()

    # -----------------------------
    # Sidebar filters (cash_daily date range + years)
    # -----------------------------
    st.sidebar.header("Filters")

    years = sorted(cash_daily["year"].dropna().unique().tolist())
    selected_years = st.sidebar.multiselect("Years", options=years, default=years)

    dmin = cash_daily["date"].min().date()
    dmax = cash_daily["date"].max().date()
    date_range = st.sidebar.date_input("Date range", value=(dmin, dmax))
    if isinstance(date_range, tuple) and len(date_range) == 2:
        start_date, end_date = date_range
    else:
        start_date, end_date = dmin, dmax

    cash_f = cash_daily.copy()
    cash_f = cash_f[cash_f["year"].isin(selected_years)]
    cash_f = cash_f[(cash_f["date"].dt.date >= start_date) & (cash_f["date"].dt.date <= end_date)]
    cash_f = cash_f.sort_values("date")

    # apply same date filter to other tables (if present)
    def _filter_by_date(df, date_col="date"):
        if df is None or df.empty or date_col not in df.columns:
            return df
        dff = df.copy()
        dff = dff[(dff[date_col].dt.date >= start_date) & (dff[date_col].dt.date <= end_date)]
        return dff

    sales_details_f = _filter_by_date(sales_details, "date")
    sales_summary_f = _filter_by_date(sales_summary, "date")
    income_f = _filter_by_date(income, "date")

    # -----------------------------
    # Tabs
    # -----------------------------
    tab_cash, tab_sales, tab_income, tab_tables, tab_downloads = st.tabs(
        ["Cash", "Sales", "Income/Expense", "Tables", "Downloads"]
    )  # st.tabs [web:347]

    # =============================
    # CASH TAB
    # =============================
    with tab_cash:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Days (filtered)", len(cash_f))
        c2.metric("Years (filtered)", cash_f["year"].nunique())
        c3.metric("From", str(cash_f["date"].min().date()) if len(cash_f) else "-")
        c4.metric("To", str(cash_f["date"].max().date()) if len(cash_f) else "-")

        miss_open = cash_f["opening_balance"].isna().mean()
        miss_close = cash_f["closing_cash_balance"].isna().mean()
        miss_receipt = cash_f["total_receipt"].isna().mean()
        if max(miss_open, miss_close, miss_receipt) > 0.10:
            st.warning(
                "Some values are missing after parsing. "
                f"Missing % → opening: {miss_open:.0%}, closing: {miss_close:.0%}, receipt: {miss_receipt:.0%}."
            )

        st.subheader("Daily trends")
        series_options = {
            "Total receipt": "total_receipt",
            "Closing cash balance": "closing_cash_balance",
            "Opening balance": "opening_balance",
        }
        selected_series = st.multiselect(
            "Show lines",
            options=list(series_options.keys()),
            default=list(series_options.keys()),
        )
        y_cols = [series_options[s] for s in selected_series]
        if not y_cols:
            st.info("Select at least one line to display.")
        else:
            fig_daily = px.line(
                cash_f,
                x="date",
                y=y_cols,
                title="Daily totals",
                labels={c: METRIC_LABELS.get(c, c) for c in y_cols},
            )
            st.plotly_chart(fig_daily, use_container_width=True)  # st.plotly_chart [web:108]

        st.subheader("Monthly sums (filtered)")
        monthly_f = (cash_f.groupby("month", as_index=False)
                       .agg(
                           Opening_Balance_Sum=("opening_balance", lambda s: s.sum(min_count=1)),
                           Closing_Cash_Balance_Sum=("closing_cash_balance", lambda s: s.sum(min_count=1)),
                           Total_Receipt_Sum=("total_receipt", lambda s: s.sum(min_count=1)),
                       )
                       .round(2))

        monthly_long = monthly_f.melt(
            id_vars=["month"],
            value_vars=["Opening_Balance_Sum", "Closing_Cash_Balance_Sum", "Total_Receipt_Sum"],
            var_name="Metric",
            value_name="Amount",
        )
        monthly_long["Metric"] = monthly_long["Metric"].map(METRIC_LABELS).fillna(monthly_long["Metric"])

        fig_monthly = px.bar(
            monthly_long,
            x="month",
            y="Amount",
            color="Metric",
            barmode="group",
            title="Monthly sums",
            category_orders={"Metric": ["Opening sum", "Closing sum", "Receipt sum"]},
        )
        st.plotly_chart(fig_monthly, use_container_width=True)

        st.subheader("Yearly sums (filtered)")
        yearly_f = (cash_f.groupby("year", as_index=False)
                      .agg(
                          Opening_Balance_Sum=("opening_balance", lambda s: s.sum(min_count=1)),
                          Closing_Cash_Balance_Sum=("closing_cash_balance", lambda s: s.sum(min_count=1)),
                          Total_Receipt_Sum=("total_receipt", lambda s: s.sum(min_count=1)),
                      )
                      .round(2))

        yearly_long = yearly_f.melt(
            id_vars=["year"],
            value_vars=["Opening_Balance_Sum", "Closing_Cash_Balance_Sum", "Total_Receipt_Sum"],
            var_name="Metric",
            value_name="Amount",
        )
        yearly_long["Metric"] = yearly_long["Metric"].map(METRIC_LABELS).fillna(yearly_long["Metric"])

        fig_yearly = px.bar(
            yearly_long,
            x="year",
            y="Amount",
            color="Metric",
            barmode="group",
            title="Yearly sums",
            category_orders={"Metric": ["Opening sum", "Closing sum", "Receipt sum"]},
        )
        st.plotly_chart(fig_yearly, use_container_width=True)

    # =============================
    # SALES TAB
    # =============================
    with tab_sales:
        st.subheader("Fuel liters (Sales Details)")

        if sales_details_f is None or sales_details_f.empty:
            st.info("No Sales Details parsed for this file.")
        else:
            metric_choice = st.selectbox("Metric", ["net_sales", "sales", "pump_test"], index=0)
            metric_label = METRIC_LABELS.get(metric_choice, metric_choice)

            sd = sales_details_f[sales_details_f["metric"] == metric_choice].copy()
            # avoid double counting if sheet contains a "Total" nozzle
            sd = sd[~sd["nozzle"].astype(str).str.lower().eq("total")]

            fuel_daily = (sd.groupby(["date", "fuel_group"], as_index=False)["liters"]
                            .sum()
                            .sort_values("date"))

            fig_liters = px.line(
                fuel_daily,
                x="date",
                y="liters",
                color="fuel_group",
                title=f"Daily liters by fuel ({metric_label})",
                labels={"liters": "Liters", "fuel_group": "Fuel"},
            )
            st.plotly_chart(fig_liters, use_container_width=True)

            nozzle_top = (sd.groupby(["fuel_group", "nozzle"], as_index=False)["liters"]
                            .sum()
                            .sort_values("liters", ascending=False)
                            .head(15))
            fig_nozzles = px.bar(
                nozzle_top,
                x="liters",
                y="nozzle",
                color="fuel_group",
                orientation="h",
                title=f"Top nozzles by total liters ({metric_label})",
                labels={"liters": "Liters", "nozzle": "Nozzle", "fuel_group": "Fuel"},
            )
            st.plotly_chart(fig_nozzles, use_container_width=True)

        st.subheader("Product amount (Sales Summary)")
        if sales_summary_f is None or sales_summary_f.empty:
            st.info("No Sales Summary parsed for this file.")
        else:
            top_products = (sales_summary_f.groupby("product", as_index=False)["amount"]
                                         .sum()
                                         .sort_values("amount", ascending=False)
                                         .head(20))
            fig_prod = px.bar(
                top_products,
                x="amount",
                y="product",
                orientation="h",
                title="Top products by amount",
                labels={"amount": "Amount", "product": "Product"},
            )
            st.plotly_chart(fig_prod, use_container_width=True)

    # =============================
    # INCOME / EXPENSE TAB
    # =============================
    with tab_income:
        st.subheader("Income & Expense lines")

        if income_f is None or income_f.empty:
            st.info("No Income & Expense lines parsed for this file.")
        else:
            inc = income_f.copy()
            inc["month"] = inc["date"].dt.to_period("M").astype(str)

            monthly_totals = (inc.groupby("month", as_index=False)
                                .agg(credit=("credit", "sum"), debit=("debit", "sum"))
                                .round(2))
            monthly_totals["net"] = (monthly_totals["credit"] - monthly_totals["debit"]).round(2)

            st.plotly_chart(
                px.bar(monthly_totals, x="month", y="debit", title="Monthly total debit (expenses)"),
                use_container_width=True
            )
            st.plotly_chart(
                px.bar(monthly_totals, x="month", y="credit", title="Monthly total credit"),
                use_container_width=True
            )
            st.plotly_chart(
                px.line(monthly_totals, x="month", y="net", title="Monthly net (credit - debit)"),
                use_container_width=True
            )

            st.caption("Tip: Add a category mapping later (Bank, Salary, Supplier, Shortage, Utilities) for cleaner charts.")

    # =============================
    # TABLES TAB
    # =============================
    with tab_tables:
        st.subheader("Filtered tables")
        st.write("Cash (daily)")
        st.dataframe(cash_f, use_container_width=True)

        st.write("Sales Details (long)")
        if sales_details_f is not None and not sales_details_f.empty:
            st.dataframe(sales_details_f, use_container_width=True)
        else:
            st.info("No Sales Details table to show.")

        st.write("Sales Summary (long)")
        if sales_summary_f is not None and not sales_summary_f.empty:
            st.dataframe(sales_summary_f, use_container_width=True)
        else:
            st.info("No Sales Summary table to show.")

        st.write("Income & Expense lines")
        if income_f is not None and not income_f.empty:
            st.dataframe(income_f, use_container_width=True)
        else:
            st.info("No Income/Expense table to show.")

    # =============================
    # DOWNLOADS TAB
    # =============================
    with tab_downloads:
        st.subheader("Download outputs")

        st.download_button("cash_daily.csv", cash_daily.to_csv(index=False), "cash_daily.csv", "text/csv")
        st.download_button("cash_monthly.csv", cash_monthly.to_csv(index=False), "cash_monthly.csv", "text/csv")
        st.download_button("cash_yearly.csv", cash_yearly.to_csv(index=False), "cash_yearly.csv", "text/csv")

        st.download_button("sales_details_long.csv", sales_details.to_csv(index=False), "sales_details_long.csv", "text/csv")
        st.download_button("sales_summary_long.csv", sales_summary.to_csv(index=False), "sales_summary_long.csv", "text/csv")
        st.download_button("income_lines.csv", income.to_csv(index=False), "income_lines.csv", "text/csv")

        out = BytesIO()
        with pd.ExcelWriter(out, engine="xlsxwriter") as writer:
            cash_daily.to_excel(writer, index=False, sheet_name="cash_daily")
            cash_monthly.to_excel(writer, index=False, sheet_name="cash_monthly")
            cash_yearly.to_excel(writer, index=False, sheet_name="cash_yearly")
            sales_details.to_excel(writer, index=False, sheet_name="sales_details_long")
            sales_summary.to_excel(writer, index=False, sheet_name="sales_summary_long")
            income.to_excel(writer, index=False, sheet_name="income_lines")

        st.download_button(
            "Download all outputs (Excel)",
            out.getvalue(),
            "outputs.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )  # BytesIO download pattern [web:355]
