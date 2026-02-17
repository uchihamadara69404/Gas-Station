# parser.py
import pandas as pd
import numpy as np
import re
from io import BytesIO

DATE_RE = re.compile(r"\b(\d{1,2}[./-]\d{1,2}[./-]\d{2,4})\b", re.I)

LABEL_SYNONYMS = {
    "opening_balance": ["opening balance", "opening"],
    "total_receipt": ["total receipt", "total"],
    "closing_cash_balance": ["cash balance", "closing cash balance", "cash"],
}

def _clean_cell(x):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return ""
    s = str(x).strip()
    s = re.sub(r"\s+", " ", s)
    return s

def to_float(x):
    s = _clean_cell(x)
    if s == "" or s.lower() in {"nan", "none"}:
        return np.nan
    s = s.replace(",", "")
    try:
        return float(s)
    except:
        return np.nan

def row_contains(df, r, needle):
    needle = needle.lower()
    for c in range(df.shape[1]):
        v = _clean_cell(df.iat[r, c]).lower()
        if v and needle in v:
            return True
    return False

def find_first_date_in_rows(df, r_start, r_end):
    for r in range(max(0, r_start), min(r_end, len(df))):
        for c in range(df.shape[1]):
            v = _clean_cell(df.iat[r, c])
            if not v:
                continue
            m = DATE_RE.search(v)
            if not m:
                continue
            dt = pd.to_datetime(m.group(1), dayfirst=True, errors="coerce")
            if pd.notna(dt):
                return dt
    return pd.NaT

def find_label_amount_in_block(df, r_start, r_end, label):
    label_l = label.lower()
    for r in range(r_start, min(r_end, len(df))):
        label_cols = []
        for c in range(df.shape[1]):
            s = _clean_cell(df.iat[r, c]).lower()
            if not s:
                continue
            if s == label_l or label_l in s:
                label_cols.append(c)

        if not label_cols:
            continue

        # numeric to the right
        for c0 in label_cols:
            for c in range(c0 + 1, df.shape[1]):
                val = to_float(df.iat[r, c])
                if not np.isnan(val):
                    return val

        # fallback any numeric in row
        for c in range(df.shape[1]):
            val = to_float(df.iat[r, c])
            if not np.isnan(val):
                return val

    return np.nan

def find_amount_by_any_label(df, r_start, r_end, labels):
    for lab in labels:
        v = find_label_amount_in_block(df, r_start, r_end, lab)
        if not np.isnan(v):
            return v
    return np.nan

# -----------------------------
# SALES DETAILS (nozzles)
# -----------------------------
def _find_header_row_with_tokens(df, r_start, r_end, tokens):
    tokens = [t.lower() for t in tokens]
    for r in range(r_start, min(r_end, len(df))):
        row_text = " | ".join(_clean_cell(df.iat[r, c]).lower() for c in range(df.shape[1]))
        if all(t in row_text for t in tokens):
            return r
    return None

def _map_tokens_to_cols(df, r, tokens):
    # returns {token: col_index} for the first match in that row
    out = {}
    tokens_l = [t.lower() for t in tokens]
    for c in range(df.shape[1]):
        s = _clean_cell(df.iat[r, c]).lower()
        if not s:
            continue
        for t, tl in zip(tokens, tokens_l):
            if tl == s:  # exact match is safest
                out[t] = c
    return out

def _find_row_by_label(df, r_start, r_end, label):
    label_l = label.lower()
    for r in range(r_start, min(r_end, len(df))):
        for c in range(df.shape[1]):
            s = _clean_cell(df.iat[r, c]).lower()
            if s == label_l or (s and label_l in s):
                return r
    return None

def parse_sales_details_in_segment(df, r0, r1, dt, sheet_name):
    records = []

    # locate "Sales Details" section
    sales_hdr = None
    for r in range(r0, r1):
        if row_contains(df, r, "sales details"):
            sales_hdr = r
            break
    if sales_hdr is None:
        return records

    # MS block: expect P1 P2 P3 P4 (Total often exists too)
    ms_header_row = _find_header_row_with_tokens(df, sales_hdr, min(sales_hdr + 40, r1), tokens=["p1", "p2", "p3", "p4"])
    if ms_header_row is not None:
        ms_cols = _map_tokens_to_cols(df, ms_header_row, tokens=["P1", "P2", "P3", "P4", "Total", "PE20"])
        for metric_label in ["Sales", "Pump Test", "Net Sales"]:
            rr = _find_row_by_label(df, ms_header_row, min(ms_header_row + 12, r1), metric_label)
            if rr is None:
                continue
            for nozzle in ["P1", "P2", "P3", "P4", "Total", "PE20"]:
                if nozzle not in ms_cols:
                    continue
                liters = to_float(df.iat[rr, ms_cols[nozzle]])
                if np.isnan(liters):
                    continue
                records.append({
                    "date": dt,
                    "sheet": sheet_name,
                    "fuel_group": "MS",
                    "nozzle": nozzle,
                    "metric": metric_label.lower().replace(" ", "_"),
                    "liters": float(liters),
                })

    # HSD block: expect D1 D2 D3
    hsd_header_row = _find_header_row_with_tokens(df, sales_hdr, min(sales_hdr + 60, r1), tokens=["d1", "d2", "d3"])
    if hsd_header_row is not None:
        hsd_cols = _map_tokens_to_cols(df, hsd_header_row, tokens=["D1", "D2", "D3", "Total"])
        for metric_label in ["Sales", "Pump Test", "Net Sales"]:
            rr = _find_row_by_label(df, hsd_header_row, min(hsd_header_row + 12, r1), metric_label)
            if rr is None:
                continue
            for nozzle in ["D1", "D2", "D3", "Total"]:
                if nozzle not in hsd_cols:
                    continue
                liters = to_float(df.iat[rr, hsd_cols[nozzle]])
                if np.isnan(liters):
                    continue
                records.append({
                    "date": dt,
                    "sheet": sheet_name,
                    "fuel_group": "HSD",
                    "nozzle": nozzle,
                    "metric": metric_label.lower().replace(" ", "_"),
                    "liters": float(liters),
                })

    return records

# -----------------------------
# SALES SUMMARY (products)
# -----------------------------
def parse_sales_summary_in_segment(df, r0, r1, dt, sheet_name):
    out = []

    # find "Sales Summary" header
    ss_hdr = None
    for r in range(r0, r1):
        if row_contains(df, r, "sales summary"):
            ss_hdr = r
            break
    if ss_hdr is None:
        return out

    # find header row with Product + Amount
    header_row = _find_header_row_with_tokens(df, ss_hdr, min(ss_hdr + 25, r1), tokens=["product", "amount"])
    if header_row is None:
        return out

    # map columns by header names (allows extra columns like "Display stock")
    col_map = {}
    for c in range(df.shape[1]):
        s = _clean_cell(df.iat[header_row, c]).lower()
        if s in {"sl.no.", "sl.no", "slno", "sl"}:
            col_map["slno"] = c
        elif s == "product":
            col_map["product"] = c
        elif s == "rate":
            col_map["rate"] = c
        elif s in {"op.stock", "op stock", "opening stock"}:
            col_map["op_stock"] = c
        elif s == "receipt":
            col_map["receipt"] = c
        elif s == "total":
            col_map["total"] = c
        elif s == "sales":
            col_map["sales"] = c
        elif s == "balance":
            col_map["balance"] = c
        elif s == "amount":
            col_map["amount"] = c

    if "product" not in col_map:
        return out

    # read rows until "Total" line or until a blank run
    for r in range(header_row + 1, min(header_row + 60, r1)):
        product = _clean_cell(df.iat[r, col_map["product"]])
        if not product:
            continue
        if product.strip().lower() == "total":
            break

        out.append({
            "date": dt,
            "sheet": sheet_name,
            "product": product,
            "rate": to_float(df.iat[r, col_map.get("rate", -1)]) if "rate" in col_map else np.nan,
            "sales_qty": to_float(df.iat[r, col_map.get("sales", -1)]) if "sales" in col_map else np.nan,
            "amount": to_float(df.iat[r, col_map.get("amount", -1)]) if "amount" in col_map else np.nan,
        })

    return out

# -----------------------------
# INCOME & EXPENSE (lines)
# -----------------------------
def parse_income_expense_in_segment(df, r0, r1, dt, sheet_name):
    out = []

    ie_hdr = None
    for r in range(r0, r1):
        if row_contains(df, r, "income and expense statement"):
            ie_hdr = r
            break
    if ie_hdr is None:
        return out

    # find a table header row containing "Particulars" and (Credit/Debit)
    header_row = _find_header_row_with_tokens(df, ie_hdr, min(ie_hdr + 25, r1), tokens=["particular"])
    if header_row is None:
        return out

    # locate credit/debit columns if present
    credit_col = None
    debit_col = None
    part_col = None

    for c in range(df.shape[1]):
        s = _clean_cell(df.iat[header_row, c]).lower()
        if s == "particulars":
            part_col = c
        elif s == "credit":
            credit_col = c
        elif s == "debit":
            debit_col = c

    if part_col is None:
        part_col = 0  # fallback

    # parse lines until we hit next section or daily cash balance etc.
    stop_words = ["daily cash balance", "sales summary", "sales details", "daily statement"]
    for r in range(header_row + 1, min(header_row + 120, r1)):
        # stop if next section starts
        if any(row_contains(df, r, w) for w in stop_words):
            break

        particular = _clean_cell(df.iat[r, part_col])
        if not particular:
            continue

        credit = to_float(df.iat[r, credit_col]) if credit_col is not None else np.nan
        debit = to_float(df.iat[r, debit_col]) if debit_col is not None else np.nan

        # If credit/debit cols are missing due to merges, fall back: scan row for up to 2 numbers
        if np.isnan(credit) and np.isnan(debit):
            nums = []
            for c in range(df.shape[1]):
                v = to_float(df.iat[r, c])
                if not np.isnan(v):
                    nums.append(v)
            # heuristic: if only one number, treat "By ..." as credit else "To ..." as debit
            if len(nums) == 1:
                if particular.strip().lower().startswith("by"):
                    credit = nums[0]
                elif particular.strip().lower().startswith("to"):
                    debit = nums[0]

        if np.isnan(credit) and np.isnan(debit):
            continue

        out.append({
            "date": dt,
            "sheet": sheet_name,
            "particular": particular,
            "credit": credit,
            "debit": debit,
        })

    return out

# -----------------------------
# CASH BALANCE (your existing)
# -----------------------------
def parse_cash_in_segment(df, r0, r1, dt, sheet_name):
    cash_hdr = None
    for r in range(r0, r1):
        if row_contains(df, r, "daily cash balance"):
            cash_hdr = r
            break
    if cash_hdr is None:
        return None

    r_start, r_end = cash_hdr, cash_hdr + 35
    opening = find_amount_by_any_label(df, r_start, r_end, LABEL_SYNONYMS["opening_balance"])
    closing = find_amount_by_any_label(df, r_start, r_end, LABEL_SYNONYMS["closing_cash_balance"])
    total_receipt = find_amount_by_any_label(df, r_start, r_end, LABEL_SYNONYMS["total_receipt"])

    return {
        "date": dt,
        "opening_balance": opening,
        "closing_cash_balance": closing,
        "total_receipt": total_receipt,
        "sheet": sheet_name,
    }

def extract_from_sheet(df, sheet_name):
    cash_records = []
    sales_details_records = []
    sales_summary_records = []
    income_records = []

    statement_rows = [r for r in range(len(df)) if row_contains(df, r, "daily statement")]

    for i, r0 in enumerate(statement_rows):
        r1 = statement_rows[i + 1] if i + 1 < len(statement_rows) else len(df)

        dt = find_first_date_in_rows(df, r0, r0 + 8)
        if pd.isna(dt):
            continue

        cash = parse_cash_in_segment(df, r0, r1, dt, sheet_name)
        if cash:
            cash_records.append(cash)

        sales_details_records.extend(parse_sales_details_in_segment(df, r0, r1, dt, sheet_name))
        sales_summary_records.extend(parse_sales_summary_in_segment(df, r0, r1, dt, sheet_name))
        income_records.extend(parse_income_expense_in_segment(df, r0, r1, dt, sheet_name))

    return cash_records, sales_details_records, sales_summary_records, income_records

def run_pipeline(uploaded_file):
    bio = BytesIO(uploaded_file.getvalue())
    sheets = pd.read_excel(bio, sheet_name=None, header=None, dtype=str, engine="openpyxl")

    cash_all, sales_det_all, sales_sum_all, income_all = [], [], [], []
    for sheet_name, df in sheets.items():
        c, sd, ss, inc = extract_from_sheet(df, sheet_name)
        cash_all.extend(c)
        sales_det_all.extend(sd)
        sales_sum_all.extend(ss)
        income_all.extend(inc)

    # ---- CASH outputs (daily/monthly/yearly) ----
    cash_daily = pd.DataFrame(cash_all).sort_values("date").reset_index(drop=True)
    if not cash_daily.empty:
        cash_daily["_nn"] = cash_daily[["opening_balance", "closing_cash_balance", "total_receipt"]].notna().sum(axis=1)
        cash_daily = (cash_daily.sort_values(["date", "_nn"], ascending=[True, False])
                              .drop_duplicates(subset=["date"], keep="first")
                              .drop(columns=["_nn"])
                              .reset_index(drop=True))

    cash_daily["year"] = cash_daily["date"].dt.year
    cash_daily["month"] = cash_daily["date"].dt.to_period("M").astype(str)

    for c in ["opening_balance", "closing_cash_balance", "total_receipt"]:
        cash_daily[c] = pd.to_numeric(cash_daily[c], errors="coerce").round(2)

    cash_monthly = (cash_daily.sort_values(["month", "date"])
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

    cash_yearly = (cash_daily.sort_values("date")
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

    # ---- SALES DETAILS long ----
    sales_details_long = pd.DataFrame(sales_det_all)
    if not sales_details_long.empty:
        sales_details_long["liters"] = pd.to_numeric(sales_details_long["liters"], errors="coerce").round(2)

    # ---- SALES SUMMARY long ----
    sales_summary_long = pd.DataFrame(sales_sum_all)
    if not sales_summary_long.empty:
        for c in ["rate", "sales_qty", "amount"]:
            sales_summary_long[c] = pd.to_numeric(sales_summary_long[c], errors="coerce").round(2)

    # ---- INCOME lines ----
    income_lines = pd.DataFrame(income_all)
    if not income_lines.empty:
        income_lines["credit"] = pd.to_numeric(income_lines["credit"], errors="coerce").round(2)
        income_lines["debit"] = pd.to_numeric(income_lines["debit"], errors="coerce").round(2)

    return cash_daily, cash_monthly, cash_yearly, sales_details_long, sales_summary_long, income_lines
