"""Central configuration: paths, thresholds and the DQ rule catalog."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "processed"

AUTHOR = "Muhammad Zidane Alhalita"
AUTHOR_ROLE = "Data Analyst - Finance Analytics"

# ----- thresholds -----------------------------------------------------------
# An entry is "late" when it was keyed in more than N calendar days after the
# fiscal period ended (normal AP/payroll entry lag is 0-3 days).
LATE_POSTING_DAYS = 5
# Month-end cut-off tolerance: a posting dated up to N days after period end AND keyed
# on/after the posting date is treated as normal cut-off spill (first working day of next
# month), not as a cross-period anomaly. Future-dated postings are always flagged.
CUTOFF_GRACE_DAYS = 2
# Cost-center suggestions (vendor x GL history) are shown only above this agreement share.
SUGGEST_MIN_CONFIDENCE = 0.5
# An amount is an outlier when its IDR value is >= N x the median of the same
# GL account x cost center x source system group (x100 injection is the target).
OUTLIER_RATIO = 25
OUTLIER_MIN_GROUP = 5
# Reconciliation tolerance (IDR million) below which a cell is considered tied.
RECON_TOLERANCE_MN = 0.5
# Close SLA target.
SLA_TARGET = 0.85

# ----- DQ rule catalog -------------------------------------------------------
# action: AUTO_FIX | RAISE_OWNER | REVIEW
# treatment: how the cleaned dataset treats the row
#   fixed     -> corrected in place and kept
#   excluded  -> removed from clean totals (duplicate)
#   held      -> quarantined, NOT in clean totals until data owner responds
#   included  -> kept in clean totals but flagged for review
RULES = [
    dict(rule_id="DQ01", issue_type="duplicate_row", name="Duplikat baris (doc_number ganda)",
         severity="Medium", action="AUTO_FIX", treatment="excluded",
         recommendation="Kecualikan kemunculan kedua; konfirmasi ke tim AP bila sumbernya double extract."),
    dict(rule_id="DQ02", issue_type="cc_format_variant", name="Format cost center tidak standar",
         severity="Low", action="AUTO_FIX", treatment="fixed",
         recommendation="Trim, uppercase & normalisasi ke pola CCnnnn (cc1003, 1003, CC-1003, 'CC1003 ')."),
    dict(rule_id="DQ03", issue_type="gl_format_variant", name="Format GL account tidak standar",
         severity="Low", action="AUTO_FIX", treatment="fixed",
         recommendation="Trim & cast ke integer (6150.0, ' 6150' -> 6150)."),
    dict(rule_id="DQ04", issue_type="currency_variant", name="Kode mata uang bervariasi",
         severity="Low", action="AUTO_FIX", treatment="fixed",
         recommendation="Standarisasi ke ISO (idr, 'IDR ', Rp -> IDR)."),
    dict(rule_id="DQ05", issue_type="invalid_posting_date", name="Tanggal posting tidak valid",
         severity="Medium", action="AUTO_FIX", treatment="fixed",
         recommendation="Isi dari fiscal period (tanggal entry bila di periode yang sama, selain itu hari pertama periode)."),
    dict(rule_id="DQ06", issue_type="missing_cost_center", name="Cost center kosong",
         severity="High", action="RAISE_OWNER", treatment="held",
         recommendation="Raise ke data owner (AP / cost center owner) untuk dialokasikan; hanya bila histori vendor+GL meyakinkan (>=50%) ditampilkan saran CC, selebihnya konfirmasi owner."),
    dict(rule_id="DQ07", issue_type="invalid_cost_center", name="Cost center tidak ada di master",
         severity="High", action="RAISE_OWNER", treatment="held",
         recommendation="Raise ke Master Data Owner: tambahkan ke master atau remap ke CC valid."),
    dict(rule_id="DQ08", issue_type="blocked_cost_center", name="Cost center berstatus Blocked",
         severity="High", action="RAISE_OWNER", treatment="held",
         recommendation="Raise ke Controller: CC decommissioned, lakukan reklasifikasi ke CC aktif."),
    dict(rule_id="DQ09", issue_type="unmapped_gl_account", name="GL account tidak ter-map ke master",
         severity="High", action="RAISE_OWNER", treatment="held",
         recommendation="Raise ke GL Owner: mapping akun baru atau koreksi akun sumber."),
    dict(rule_id="DQ10", issue_type="unsupported_currency", name="Mata uang tanpa kurs (mis. DKK)",
         severity="High", action="RAISE_OWNER", treatment="held",
         recommendation="Raise ke Treasury: tambahkan kurs rata-rata periode ke tabel FX."),
    dict(rule_id="DQ11", issue_type="amount_outlier_x100", name="Outlier nominal (>= 25x median grup)",
         severity="Critical", action="REVIEW", treatment="held",
         recommendation="Review manual: indikasi salah input x100 (kelebihan nol). Verifikasi ke dokumen sumber sebelum dilepas."),
    dict(rule_id="DQ12", issue_type="cross_period_posting", name="Posting lintas periode (future-dated / di luar cut-off)",
         severity="Medium", action="REVIEW", treatment="included",
         recommendation="Review cut-off: tanggal posting jatuh di luar fiscal period dan lebih baru dari tanggal entry."),
    dict(rule_id="DQ13", issue_type="late_posting", name="Late posting (entry > 5 hari setelah tutup periode)",
         severity="Medium", action="REVIEW", treatment="included",
         recommendation="Review dampak ke periode tertutup; evaluasi apakah perlu accrual/reversal."),
    dict(rule_id="DQ14", issue_type="missing_vendor", name="Vendor kosong",
         severity="Low", action="REVIEW", treatment="included",
         recommendation="Lengkapi vendor dari deskripsi dokumen; hubungi AP bila tidak teridentifikasi."),
]
RULE_OWNER = {
    "DQ01": "Accounts Payable", "DQ02": "Pipeline (otomatis)", "DQ03": "Pipeline (otomatis)",
    "DQ04": "Pipeline (otomatis)", "DQ05": "Pipeline (otomatis)", "DQ06": "Cost center owner / AP",
    "DQ07": "Master Data Owner", "DQ08": "Controller", "DQ09": "GL Owner (Akuntansi)",
    "DQ10": "Treasury", "DQ11": "AP Supervisor / Controller", "DQ12": "Akuntansi - cut-off",
    "DQ13": "Akuntansi - close lead", "DQ14": "Accounts Payable",
}
for _r in RULES:
    _r["owner"] = RULE_OWNER[_r["rule_id"]]
RULE_BY_TYPE = {r["issue_type"]: r for r in RULES}

ACTION_LABEL = {"AUTO_FIX": "Auto-fix", "RAISE_OWNER": "Raise ke data owner", "REVIEW": "Review"}
SEVERITY_ORDER = ["Critical", "High", "Medium", "Low"]
SEVERITY_WEIGHT = {"Critical": 10, "High": 5, "Medium": 2, "Low": 1}

# Expected flow for the automation chain (used for cascade analysis).
UPSTREAM_OF = {"PBI-Dataset-Refresh": "PA-GL-Extract-Daily"}
