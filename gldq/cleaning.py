"""Cleaning pipeline: pandas transformations that mirror the Power Query steps an
analyst would build (Table.TransformColumns, DateTime.FromText, Table.Distinct,
Table.NestedJoin ...).

Every step is logged with rows in / rows out / rows touched so the dashboard can
show exactly what the pipeline did and why numbers change between stages.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import RAW_DIR

# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
DATE_PATTERNS = [
    (r"^\d{4}-\d{2}-\d{2}$", "%Y-%m-%d", "yyyy-mm-dd"),
    (r"^\d{2}/\d{2}/\d{4}$", "%d/%m/%Y", "dd/mm/yyyy"),
    (r"^\d{2}\.\d{2}\.\d{4}$", "%d.%m.%Y", "dd.mm.yyyy"),
    (r"^\d{2}-[A-Za-z]{3}-\d{4}$", "%d-%b-%Y", "dd-Mon-yyyy"),
    (r"^\d{4}/\d{2}/\d{2}$", "%Y/%m/%d", "yyyy/mm/dd"),
]


def detect_date_format(s: pd.Series) -> pd.Series:
    """Label each raw date string with the pattern it follows (or 'unknown')."""
    s = s.astype(str).str.strip()
    out = pd.Series("unknown", index=s.index, dtype=object)
    for rx, _fmt, label in DATE_PATTERNS:
        out[s.str.match(rx)] = label
    return out


def parse_mixed_dates(s: pd.Series) -> pd.Series:
    """Parse a column with several date notations. Impossible dates (30/02/2026,
    00/04/2026, 2026-13-05) become NaT instead of raising."""
    s = s.astype(str).str.strip()
    parts = []
    for rx, fmt, _label in DATE_PATTERNS:
        m = s.str.match(rx)
        if m.any():
            parts.append(pd.to_datetime(s[m], format=fmt, errors="coerce"))
    if not parts:
        return pd.Series(pd.NaT, index=s.index)
    out = pd.concat(parts).reindex(s.index)
    return pd.to_datetime(out)


def clean_amount(s: pd.Series) -> pd.Series:
    """'5,208,000' -> 5208000.0 ; '(4,184,900)' -> -4184900.0 (accounting negative) ; junk -> NaN."""
    t = s.astype(str).str.strip()
    neg = t.str.match(r"^\(.*\)$")
    t = t.str.replace(r"[(),\s]", "", regex=True)
    num = pd.to_numeric(t, errors="coerce")
    return num.where(~neg, -num)


def standardize_cost_center(s: pd.Series) -> pd.Series:
    """cc1003 / 'CC1003 ' / CC-1003 / 1003 -> CC1003. Blank stays blank."""
    t = s.astype(str).str.strip().str.upper().str.replace(r"[\s\-_]", "", regex=True)
    t = t.str.replace(r"^CC", "", regex=True)
    is_num = t.str.fullmatch(r"\d{4}")
    return np.where(is_num, "CC" + t, np.where(t == "", "", "CC" + t))


def standardize_gl(s: pd.Series) -> pd.Series:
    """'6150.0' / ' 6150' -> 6150 (nullable Int64)."""
    n = pd.to_numeric(s.astype(str).str.strip(), errors="coerce")
    return n.round().astype("Int64")


def standardize_currency(s: pd.Series) -> pd.Series:
    t = s.astype(str).str.strip().str.upper()
    return t.replace({"RP": "IDR", "IDR.": "IDR"})


# --------------------------------------------------------------------------- #
# step log
# --------------------------------------------------------------------------- #
@dataclass
class StepLog:
    steps: list = field(default_factory=list)
    samples: dict = field(default_factory=dict)

    def add(self, key, title, pq, pandas_code, rows_in, rows_out, touched, note, sample=None):
        self.steps.append(dict(
            step=len(self.steps) + 1, key=key, title=title, power_query=pq,
            pandas=pandas_code, rows_in=int(rows_in), rows_out=int(rows_out),
            rows_touched=int(touched), note=note))
        if sample is not None and len(sample):
            self.samples[key] = sample.reset_index(drop=True)

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.steps)


# --------------------------------------------------------------------------- #
# main entry
# --------------------------------------------------------------------------- #
def load_masters():
    cc = pd.read_csv(RAW_DIR / "master_cost_center.csv", dtype=str)
    gl = pd.read_csv(RAW_DIR / "master_gl_account.csv")
    gl["gl_account"] = gl["gl_account"].astype(int)
    fx = pd.read_csv(RAW_DIR / "fx_rates.csv")
    return cc, gl, fx


def run_cleaning():
    """Return (cleaned_df, step_log). cleaned_df holds ALL input rows (duplicates
    are flagged, not dropped) so downstream DQ rules can still report them."""
    log = StepLog()
    raw = pd.read_csv(RAW_DIR / "raw_gl_export.csv", dtype=str, keep_default_na=False)
    cc_master, gl_master, fx = load_masters()
    n0 = len(raw)

    df = raw.copy()
    df["doc_number"] = df["doc_number"].astype("int64")
    df["row_id"] = np.arange(1, n0 + 1)

    log.add("load", "Load raw GL export", "Csv.Document + Table.PromoteHeaders (semua kolom Text)",
            "pd.read_csv(dtype=str, keep_default_na=False)", n0, n0, 0,
            "Semua kolom dibaca sebagai teks agar tidak ada konversi tipe otomatis yang menyembunyikan masalah.")

    # ---- fiscal period -------------------------------------------------------
    df["fiscal_period_raw"] = df["fiscal_period"]
    mm_yyyy = df["fiscal_period"].str.match(r"^\d{2}/\d{4}$")
    df["fiscal_period"] = np.where(
        mm_yyyy, df["fiscal_period"].str[3:7] + "-" + df["fiscal_period"].str[0:2], df["fiscal_period"])
    log.add("period", "Standarisasi fiscal period", "Table.ReplaceValue / Text.Combine (MM/YYYY -> YYYY-MM)",
            "regex MM/YYYY -> YYYY-MM", n0, n0, mm_yyyy.sum(),
            f"{int(mm_yyyy.sum())} baris memakai notasi MM/YYYY; disatukan ke YYYY-MM.",
            df.loc[mm_yyyy, ["doc_number", "fiscal_period_raw", "fiscal_period"]].head(6))
    df["period_start"] = pd.to_datetime(df["fiscal_period"] + "-01")
    df["period_end"] = df["period_start"] + pd.offsets.MonthEnd(0)

    # ---- posting date --------------------------------------------------------
    df["posting_date_raw"] = df["posting_date"]
    df["posting_date_format"] = detect_date_format(df["posting_date_raw"])
    parsed = parse_mixed_dates(df["posting_date_raw"])
    df["posting_date_invalid"] = parsed.isna()
    df["entry_date"] = pd.to_datetime(df["entry_date"], errors="coerce")
    entry_in_period = (df["entry_date"] >= df["period_start"]) & (df["entry_date"] <= df["period_end"])
    fallback = pd.Series(np.where(entry_in_period, df["entry_date"], df["period_start"]), index=df.index)
    df["posting_date"] = parsed.where(~df["posting_date_invalid"], pd.to_datetime(fallback))
    n_fmt = int((df["posting_date_format"] != "yyyy-mm-dd").sum())
    log.add("date", "Parse tanggal posting campur-campur",
            "DateTime.FromText dengan culture + try ... otherwise (per pola)",
            "regex pola -> pd.to_datetime(format=...), invalid -> NaT -> isi dari fiscal period",
            n0, n0, n_fmt,
            f"5 notasi tanggal ditemukan; {n_fmt} baris bukan ISO. {int(df['posting_date_invalid'].sum())} tanggal mustahil "
            "(30/02, 00/04, bulan 13) diisi dari fiscal period.",
            df.loc[df["posting_date_format"] != "yyyy-mm-dd",
                   ["doc_number", "posting_date_raw", "posting_date_format", "posting_date"]].head(8))

    # ---- amount --------------------------------------------------------------
    df["amount_raw"] = df["amount_local"]
    df["amount_local"] = clean_amount(df["amount_raw"])
    has_sep = df["amount_raw"].str.contains(",", regex=False)
    n_paren = int(df["amount_raw"].str.match(r"^\(.*\)$").sum())
    log.add("amount", "Bersihkan angka bertipe teks", "Text.Replace(\",\", \"\") -> Number.FromText",
            "str.replace(',', '') -> pd.to_numeric", n0, n0, has_sep.sum(),
            f"{int(has_sep.sum())} angka memakai pemisah ribuan; {n_paren} nominal negatif akuntansi '(1,234)' (credit note) "
            f"dikonversi ke minus; {int(df['amount_local'].isna().sum())} nilai gagal dikonversi.",
            df.loc[has_sep | df["amount_raw"].str.match(r"^\(.*\)$"), ["doc_number", "amount_raw", "amount_local"]].head(8))

    # ---- cost center ---------------------------------------------------------
    df["cost_center_raw"] = df["cost_center"]
    df["cost_center"] = standardize_cost_center(df["cost_center_raw"])
    cc_variant = (df["cost_center_raw"] != "") & (df["cost_center_raw"] != df["cost_center"])
    df["cc_format_variant"] = cc_variant
    log.add("cc", "Trim & standarisasi cost center", "Text.Trim, Text.Upper, Text.Replace -> pola CCnnnn",
            "strip/upper/regex -> 'CC'+4 digit", n0, n0, cc_variant.sum(),
            f"{int(cc_variant.sum())} variasi (huruf kecil, spasi, 'CC-', tanpa prefix) dinormalisasi; "
            f"{int((df['cost_center_raw'] == '').sum())} baris kosong dibiarkan kosong untuk di-raise.",
            df.loc[cc_variant, ["doc_number", "cost_center_raw", "cost_center"]].head(8))

    # ---- GL account ----------------------------------------------------------
    df["gl_raw"] = df["gl_account"]
    df["gl_account"] = standardize_gl(df["gl_raw"])
    gl_variant = df["gl_raw"] != df["gl_account"].astype(str)
    df["gl_format_variant"] = gl_variant
    log.add("gl", "Trim & standarisasi GL account", "Text.Trim -> Number.FromText -> Int64.Type",
            "pd.to_numeric(strip) -> Int64", n0, n0, gl_variant.sum(),
            f"{int(gl_variant.sum())} akun berformat '6150.0' atau berspasi diseragamkan ke integer.",
            df.loc[gl_variant, ["doc_number", "gl_raw", "gl_account"]].head(8))

    # ---- currency ------------------------------------------------------------
    df["currency_raw"] = df["currency"]
    df["currency"] = standardize_currency(df["currency_raw"])
    ccy_variant = df["currency_raw"] != df["currency"]
    df["currency_variant"] = ccy_variant
    log.add("ccy", "Standarisasi kode mata uang", "Text.Trim, Text.Upper, Replacer 'RP' -> 'IDR'",
            "strip/upper/replace", n0, n0, ccy_variant.sum(),
            f"{int(ccy_variant.sum())} kode bervariasi (idr, 'IDR ', Rp) -> IDR.",
            df.loc[ccy_variant, ["doc_number", "currency_raw", "currency"]].head(8))

    # ---- master validation ---------------------------------------------------
    cc_status = cc_master.set_index("cost_center_id")["status"]
    df["cc_status"] = np.select(
        [df["cost_center"] == "", df["cost_center"].map(cc_status) == "Blocked", df["cost_center"].isin(cc_status.index)],
        ["Missing", "Blocked", "Valid"], default="Invalid")
    gl_valid = set(gl_master.loc[gl_master["status"] == "Active", "gl_account"])
    df["gl_status"] = np.where(df["gl_account"].isin(gl_valid), "Mapped", "Unmapped")
    cc_bad = df["cc_status"] != "Valid"
    gl_bad = df["gl_status"] != "Mapped"
    log.add("master", "Validasi terhadap master data",
            "Table.NestedJoin (Left Outer) ke master_cost_center & master_gl_account",
            "merge + isin(master)", n0, n0, (cc_bad | gl_bad).sum(),
            f"{int(cc_bad.sum())} baris dengan cost center bermasalah (missing/invalid/blocked), "
            f"{int(gl_bad.sum())} baris dengan GL tidak ter-map.",
            df.loc[cc_bad | gl_bad, ["doc_number", "cost_center", "cc_status", "gl_account", "gl_status"]].head(8))

    # ---- FX conversion -------------------------------------------------------
    fx_lookup = fx.rename(columns={"avg_rate_idr": "fx_rate"})
    df = df.merge(fx_lookup, on=["fiscal_period", "currency"], how="left")
    df["fx_unsupported"] = df["fx_rate"].isna()
    df["amount_idr"] = df["amount_local"] * df["fx_rate"]
    df["amount_idr_mn"] = df["amount_idr"] / 1e6
    foreign = (df["currency"] != "IDR") & ~df["fx_unsupported"]
    log.add("fx", "Konversi mata uang ke IDR", "Table.NestedJoin ke fx_rates (periode x currency) -> Table.AddColumn",
            "merge(fx) -> amount_local * avg_rate_idr", n0, n0, foreign.sum(),
            f"{int(foreign.sum())} baris valas dikonversi dengan kurs rata-rata periode; "
            f"{int(df['fx_unsupported'].sum())} baris (DKK) tidak punya kurs -> ditahan, tidak ditebak.",
            df.loc[foreign, ["doc_number", "currency", "amount_local", "fx_rate", "amount_idr"]].head(8))

    # ---- duplicates ----------------------------------------------------------
    df = df.sort_values("row_id").reset_index(drop=True)
    df["is_duplicate"] = df.duplicated(subset="doc_number", keep="first")
    n_dup = int(df["is_duplicate"].sum())
    dup_ids = df.loc[df["is_duplicate"], "doc_number"]
    log.add("dedup", "Hapus duplikat", "Table.Distinct (key: doc_number)",
            "duplicated(doc_number, keep='first')", n0, n0 - n_dup, n_dup,
            f"{n_dup} baris adalah salinan identik dari doc_number yang sama; kemunculan kedua dikecualikan "
            f"({n0:,} -> {n0 - n_dup:,} baris).",
            df[df["doc_number"].isin(dup_ids)].sort_values(["doc_number", "row_id"])
              [["doc_number", "row_id", "cost_center", "amount_idr", "is_duplicate"]].head(8))

    # ---- enrich --------------------------------------------------------------
    df = df.merge(cc_master[["cost_center_id", "cost_center_name", "function", "department", "owner_role"]]
                  .rename(columns={"cost_center_id": "cost_center"}), on="cost_center", how="left")
    df = df.merge(gl_master[["gl_account", "account_name", "account_group"]], on="gl_account", how="left")
    df = df.sort_values("row_id").reset_index(drop=True)
    log.add("enrich", "Enrich dengan atribut master", "Table.ExpandTableColumn (nama CC, fungsi, akun, grup akun)",
            "merge(master)", n0, n0, df["cost_center_name"].notna().sum(),
            "Atribut fungsi/departemen/owner dan nama akun ditambahkan untuk pelaporan.")

    return df, log
