"""Jalankan pipeline tanpa dashboard dan tulis CSV hasil ke data/processed/.

    python scripts/run_pipeline.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gldq.loader import export_outputs, get_data  # noqa: E402


def main():
    d = get_data()
    k = d["kpi"]
    print(f"Baris mentah      : {k['total_rows']:,}")
    print(f"Baris bersih      : {k['in_clean']:,}")
    print(f"Duplikat          : {k['duplicates']:,}")
    print(f"Ditahan (owner)   : {k['held']:,}")
    print(f"Baris bermasalah  : {k['flagged_rows']:,}")
    bt = d["backtest"]
    print(f"Backtest vs answer key: recall min {bt['recall'].min():.0%}, presisi min {bt['precision'].min():.0%}")
    for p in export_outputs():
        print("ditulis:", p.relative_to(p.parents[2]))


if __name__ == "__main__":
    main()
