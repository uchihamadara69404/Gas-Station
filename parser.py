# parser.py
import pandas as pd
import numpy as np
import re
from io import BytesIO

DATE_RE = re.compile(r"\b(\d{1,2}[./-]\d{1,2}[./-]\d{2,4})\b", re.I)

LABEL_SYNONYMS = {
    "opening_balance": ["opening balance", "opening"],
    "total_receipt": ["total receipt", "total"],  # Total == Total Receipt
    "closing_cash_balance": ["cash balance", "closing cash balance", "cash"],
}

def to_float(x):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return np.nan
    s = str(x).strip()
    if s == "" or s.lower() in {"nan", "none"}:
        return np.nan
    s = s.replace(",", "")
    try:
        return float(s)
    except:
        return np.nan

def find_first_date_in_rows(df, r_start, r_end):
    for r in range(r_start, min(r_end, len(df))):
        for c in range(df.shape[1]):
            v = df.iat[r, c]
            if pd.isna(v):
                continue
            m = DATE_RE.search(str(v))
            if not m:
                continue
            dt = pd.to_datetime(m.group(1), dayfirst=True, errors="coerce")
            if pd.notna(dt):
                return dt
    return pd.NaT

def row_contains(df, r, needle):
    needle = needle.lower()
    for c in range(df.shape[1]):
        v = df.iat[r, c]
        if pd.isna(v):
            continue
        if needle in str(v).strip().lower():
            return True
    return False

def find_label_amount_in_block(df, r_start, r_end, label):
    label_l = label.lower()
    for r in range(r_start, min(r_end, len(df))):
        label_cols = []
        for c in range(df.shape[1]):
            v = df.iat[r, c]
            if pd.isna(v):
                continue
            s = str(v).strip().lower()
            if s == label_l or label_l in s:
                label_cols.append(c)

        if not label_cols:
            continue

        for c0 in label_cols:  # numeric to the right
            for c in range(c0 + 1, df.shape[1]):
                val = to_float(df.iat[r, c])
                if not np.isnan(val):
                    return val

        for c in range(df.shape[1]):  # fallback any numeric
            val = to_float(df.iat[r, c])
            if not np.isnan(val):
                return val

    return np.nan

def find_amount_by_any_label(df, r_start, r_end, labels):
    for lab in labels:
        val = find_label_amount_in_block(df, r_start, r_end, lab)
        if not np.isnan(val):
            return val
    return np.nan

def extract_from_sheet(df, sheet_name):
    records = []
    statement_rows = [r for r in range(len(df)) if row_contains(df, r, "daily statement")]

    for i, r0 in enumerate(statement_rows):
        r1 = statement_rows[i + 1] if i + 1 < len(statement_rows) else len(df)

        dt = find_first_date_in_rows(df, r0, r0 + 6)  # slightly wider window
        if pd.isna(dt):
            continue

        cash_hdr = None
        for r in range(r0, r1):
            if row_contains(df, r, "daily cash balance"):
                cash_hdr = r
                break
        if cash_hdr is None:
            continue

        r_start, r_end = cash_hdr, cash_hdr + 35

        opening = find_amount_by_any_label(df, r_start, r_end, LABEL_SYNONYMS["opening_balance"])
        closing = find_amount_by_any_label(df, r_start, r_end, LABEL_SYNONYMS["closing_cash_balance"])
        total_receipt = find_amount_by_any_label(df, r_start, r_end, LABEL_SYNONYMS["total_receipt"])

        records.append({
            "date": dt,
            "opening_balance": opening,
            "closing_cash_balance": closing,
            "total_receipt": total_receipt,
            "sheet": sheet_name,
        })

    return records

def run_pipeline(uploaded_file):
    # Streamlit UploadedFile -> bytes -> BytesIO (safe to reread) [web:186]
    bio = BytesIO(uploaded_file.getvalue())

    # pandas can read from file-like objects [web:99]
    sheets = pd.read_excel(bio, sheet_name=None, header=None, dtype=str, engine="openpyxl")

    all_records = []
    for sheet_name, df in sheets.items():
        all_records.extend(extract_from_sheet(df, sheet_name))

    daily = pd.DataFrame(all_records).sort_values("date").reset_index(drop=True)

    if not daily.empty:
        daily["_nn"] = daily[["opening_balance", "closing_cash_balance", "total_receipt"]].notna().sum(axis=1)
        daily = (daily.sort_values(["date", "_nn"], ascending=[True, False])
                      .drop_duplicates(subset=["date"], keep="first")
                      .drop(columns=["_nn"])
                      .reset_index(drop=True))

    daily["year"] = daily["date"].dt.year
    daily["month"] = daily["date"].dt.to_period("M").astype(str)  # string is friendlier for charts

    for c in ["opening_balance", "closing_cash_balance", "total_receipt"]:
        daily[c] = pd.to_numeric(daily[c], errors="coerce").round(2)

    monthly = (daily.sort_values(["month", "date"])
                    .groupby("month")
                    .agg(
                        Month_Opening_Start=("opening_balance", "first"),
                        Month_Closing_End=("closing_cash_balance", "last"),
                        Opening_Balance_Sum=("opening_balance", lambda s: s.sum(min_count=1)),
                        Closing_Cash_Balance_Sum=("closing_cash_balance", lambda s: s.sum(min_count=1)),
                        Total_Receipt_Sum=("total_receipt", lambda s: s.sum(min_count=1)),
                    )
                    .round(2)
                    .reset_index())

    yearly = (daily.sort_values("date")
                   .groupby("year")
                   .agg(
                       Year_Opening_Start=("opening_balance", "first"),
                       Year_Closing_End=("closing_cash_balance", "last"),
                       Opening_Balance_Sum=("opening_balance", lambda s: s.sum(min_count=1)),
                       Closing_Cash_Balance_Sum=("closing_cash_balance", lambda s: s.sum(min_count=1)),
                       Total_Receipt_Sum=("total_receipt", lambda s: s.sum(min_count=1)),
                   )
                   .round(2)
                   .reset_index())

    return daily, monthly, yearly
