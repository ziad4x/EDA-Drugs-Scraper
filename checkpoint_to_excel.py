"""
Convert eda_checkpoint.csv → eda_cosmetics.xlsx + eda_cosmetics.csv
Run: py checkpoint_to_excel.py
"""

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
import sys, os

CHECKPOINT = "eda_checkpoint.csv"
OUT_XLSX   = "eda_cosmetics.xlsx"
OUT_CSV    = "eda_cosmetics.csv"

NAVY    = "1E2D6B"
WHITE   = "FFFFFF"
ROW_ODD = "EEF1FB"
GRAY    = "555555"

COLS = [
    ("#",            6,  "center"),
    ("Trade Name",   48, "left"),
    ("Trade Details",22, "left"),
    ("Applicant",    38, "left"),
    ("Dosage Form",  18, "center"),
]

def make_border(color="DDDDDD", thick_bottom=False):
    t = Side(style="thin", color=color)
    b = Side(style="medium", color=NAVY) if thick_bottom else t
    return Border(left=t, right=t, top=t, bottom=b)


def main():
    if not os.path.exists(CHECKPOINT):
        print(f"❌ مش لاقي {CHECKPOINT} في نفس الفولدر")
        sys.exit(1)

    print(f"📂 بنقرأ {CHECKPOINT}...")
    df = pd.read_csv(CHECKPOINT, encoding="utf-8-sig")
    df = df.drop(columns=["_last_page", "_p"], errors="ignore")
    df = df.drop_duplicates().reset_index(drop=True)

    # تنظيف البيانات
    df["Trade Name"]    = df["Trade Name"].str.strip().str.title()
    df["Trade Details"] = df["Trade Details"].fillna("").str.strip()
    df["Applicant"]     = df["Applicant"].str.strip()
    df["Dosage Form"]   = df["Dosage Form"].str.strip().str.upper()

    print(f"✅ {len(df):,} records بعد التنظيف")

    # ── CSV ───────────────────────────────────────────────────────────────
    df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")
    print(f"✅ CSV: {OUT_CSV}")

    # ── Excel ─────────────────────────────────────────────────────────────
    print("جاري إنشاء Excel...")
    wb = Workbook()
    ws = wb.active
    ws.title = "EDA Cosmetics"
    ws.sheet_view.showGridLines = False

    # header
    ws.row_dimensions[1].height = 36
    for ci, (h, w, _) in enumerate(COLS, 1):
        c = ws.cell(row=1, column=ci, value=h)
        c.font      = Font(name="Calibri", bold=True, color=WHITE, size=12)
        c.fill      = PatternFill("solid", start_color=NAVY)
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border    = make_border(thick_bottom=True)
        ws.column_dimensions[get_column_letter(ci)].width = w

    ws.freeze_panes = "A2"

    fill_odd  = PatternFill("solid", start_color=ROW_ODD)
    fill_even = PatternFill("solid", start_color=WHITE)
    d_font    = Font(name="Calibri", size=10, color=GRAY)
    d_font_n  = Font(name="Calibri", size=10, color=NAVY, bold=True)
    c_align   = Alignment(horizontal="center", vertical="center")
    l_align   = Alignment(horizontal="left",   vertical="center", wrap_text=True)
    d_bdr     = make_border()

    total = len(df)
    for ri, (_, row) in enumerate(df.iterrows(), start=2):
        if ri % 5000 == 0:
            print(f"  ... {ri-1:,} / {total:,}")

        fill = fill_odd if ri % 2 == 0 else fill_even
        vals = [ri - 1,
                row["Trade Name"],
                row["Trade Details"],
                row["Applicant"],
                row["Dosage Form"]]

        for ci, (val, (_, _, align)) in enumerate(zip(vals, COLS), 1):
            c = ws.cell(row=ri, column=ci, value=val)
            c.fill      = fill
            c.border    = d_bdr
            c.font      = d_font_n if ci == 1 else d_font
            c.alignment = c_align if align == "center" else l_align

        ws.row_dimensions[ri].height = 18

    # summary
    sr = total + 3
    c  = ws.cell(row=sr, column=1, value=f"Total Records: {total:,}")
    c.font = Font(name="Calibri", bold=True, size=11, color=NAVY)
    c.fill = PatternFill("solid", start_color="D6DCF7")

    wb.save(OUT_XLSX)
    print(f"✅ Excel: {OUT_XLSX}")
    print(f"\n🎉 خلص! {total:,} records في {OUT_XLSX} و {OUT_CSV}")


if __name__ == "__main__":
    main()