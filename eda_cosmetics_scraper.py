"""
EDA Egypt - Cosmetics Scraper (v5 - Fast)
- بيستخدم requests مباشرة بدون Playwright للتنقل
- Playwright بس للـ CAPTCHA وجيب الـ session cookies/viewstate
- سرعة أعلى بكتير لأنه مش بيستني browser rendering
"""

# pyrefly: ignore [missing-import]
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
import requests
# pyrefly: ignore [missing-import]
from bs4 import BeautifulSoup
import pandas as pd
import time
import os
import re

URL = "http://eservices.edaegypt.gov.eg/EDASearch/SearchRegDrugs.aspx"
CHECKPOINT_FILE = "eda_checkpoint.csv"


# ─────────────────────────────────────────────────────────────────────────────
# جيب الـ session state من الصفحة الحالية في Playwright
# ─────────────────────────────────────────────────────────────────────────────

def get_session_state(pw_page):
    """اجيب كل hidden fields + cookies من الصفحة الحالية."""
    html = pw_page.content()
    soup = BeautifulSoup(html, "html.parser")

    state = {}
    for field in ["__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION", "__VIEWSTATEENCRYPTED"]:
        el = soup.find("input", {"id": field})
        if el:
            state[field] = el.get("value", "")

    # جيب الـ cookies من Playwright
    cookies = pw_page.context.cookies()
    cookie_dict = {c["name"]: c["value"] for c in cookies}

    return state, cookie_dict


def extract_rows_from_html(html):
    """استخرج الـ rows من الـ HTML مباشرة."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", {"id": "ContentPlaceHolder1_ui_GVDrugsData"})
    if not table:
        return [], 0

    rows = []
    total_pages = 0

    tbody = table.find("tbody")
    if not tbody:
        return [], 0

    for tr in tbody.find_all("tr"):
        tds = tr.find_all("td")

        # pagination row
        if len(tds) == 1:
            # اجيب أكبر رقم صفحة
            for a in tr.find_all("a"):
                txt = a.get_text(strip=True)
                if txt.isdigit():
                    total_pages = max(total_pages, int(txt))
            for span in tr.find_all("span"):
                txt = span.get_text(strip=True)
                if txt.isdigit():
                    total_pages = max(total_pages, int(txt))
            continue

        if len(tds) != 6:
            continue

        trade_name    = tds[1].get_text(strip=True)
        trade_details = tds[2].get_text(strip=True).replace("\xa0", "").strip()
        applicant     = tds[3].get_text(strip=True)
        dosage_form   = tds[4].get_text(strip=True)

        if not trade_name and not applicant:
            continue

        rows.append({
            "Trade Name":    trade_name,
            "Trade Details": trade_details,
            "Applicant":     applicant,
            "Dosage Form":   dosage_form,
        })

    return rows, total_pages


# ─────────────────────────────────────────────────────────────────────────────
# HTTP POST مباشر (بدون browser) - أسرع بكتير
# ─────────────────────────────────────────────────────────────────────────────

def post_page(session, state, page_number):
    """
    ابعت POST request مباشرة للسيرفر زي ما بيعمل الـ browser.
    """
    payload = {
        "__EVENTTARGET":         "ctl00$ContentPlaceHolder1$ui_GVDrugsData",
        "__EVENTARGUMENT":       f"Page${page_number}",
        "__LASTFOCUS":           "",
        "__VIEWSTATE":           state.get("__VIEWSTATE", ""),
        "__VIEWSTATEGENERATOR":  state.get("__VIEWSTATEGENERATOR", ""),
        "__VIEWSTATEENCRYPTED":  state.get("__VIEWSTATEENCRYPTED", ""),
        "__EVENTVALIDATION":     state.get("__EVENTVALIDATION", ""),
        "ctl00$ContentPlaceHolder1$ui_rdDrugType": "5",
        "ctl00$ContentPlaceHolder1$ui_txtTradeName": "",
        "ctl00$ContentPlaceHolder1$ui_txtRegNo": "",
        "ctl00$ContentPlaceHolder1$ui_txtApplicant": "",
        "ctl00$ContentPlaceHolder1$txtimgcode": "bypass",
    }

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Content-Type": "application/x-www-form-urlencoded",
        "Referer": URL,
        "Origin": "http://eservices.edaegypt.gov.eg",
    }

    resp = session.post(URL, data=payload, headers=headers, timeout=30)
    resp.raise_for_status()
    return resp.text


def update_state_from_html(html, state):
    """حدّث الـ viewstate من الـ response الجديد."""
    soup = BeautifulSoup(html, "html.parser")
    for field in ["__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION"]:
        el = soup.find("input", {"id": field})
        if el:
            state[field] = el.get("value", "")
    return state


# ─────────────────────────────────────────────────────────────────────────────
# Checkpoint
# ─────────────────────────────────────────────────────────────────────────────

def save_checkpoint(data, last_page):
    if not data:
        return
    df = pd.DataFrame(data)
    df["_last_page"] = last_page
    df.to_csv(CHECKPOINT_FILE, index=False, encoding="utf-8-sig")


def load_checkpoint():
    if os.path.exists(CHECKPOINT_FILE):
        df = pd.read_csv(CHECKPOINT_FILE, encoding="utf-8-sig")
        last_page = int(df["_last_page"].iloc[-1])
        df = df.drop(columns=["_last_page"])
        print(f"✅ Checkpoint: {len(df)} records، آخر صفحة محفوظة: {last_page}")
        return df.to_dict("records"), last_page
    return [], 0


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

def main():
    existing, last_saved_page = [], 0

    if os.path.exists(CHECKPOINT_FILE):
        existing, last_saved_page = load_checkpoint()
        confirm = input(f"استأنف من صفحة {last_saved_page + 1}؟ (y/n): ").strip().lower()
        if confirm != "y":
            existing, last_saved_page = [], 0

    start_page = last_saved_page + 1

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=30)
        pw_page = browser.new_context().new_page()

        print("Opening site...")
        pw_page.goto(URL, wait_until="domcontentloaded", timeout=30000)
        pw_page.locator(
            "input[name='ctl00$ContentPlaceHolder1$ui_rdDrugType'][value='5']"
        ).check()
        pw_page.wait_for_timeout(1000)

        print("\n⚠  حل الـ CAPTCHA وبعدين اضغط ENTER.")
        input("   (تأكد إن النتائج ظاهرة) >>> ")
        pw_page.wait_for_timeout(1000)

        # جيب الـ session state بعد الـ CAPTCHA
        print("جاري أخذ الـ session...")
        state, cookies = get_session_state(pw_page)

        # جيب الـ HTML الحالي وخد أول صفحة منه
        current_html = pw_page.content()
        browser.close()
        print("✅ الـ browser اتقفل - بنكمل بـ HTTP requests مباشرة (أسرع بكتير)")

    # ── HTTP Session ──────────────────────────────────────────────────────
    session = requests.Session()
    for name, value in cookies.items():
        session.cookies.set(name, value)

    all_data = list(existing)

    # جيب الـ rows من الصفحة الأولى (اللي فتحناها في Playwright)
    if start_page == 1:
        rows, detected_total = extract_rows_from_html(current_html)
        all_data.extend(rows)
        print(f"صفحة    1 / ?  →  {len(rows):>3} rows  (الإجمالي: {len(all_data)})")
        state = update_state_from_html(current_html, state)
        start_page = 2
    else:
        # لو بنستأنف، جيب الـ state من الصفحة الأولى عشان نعرف الـ viewstate
        try:
            html = post_page(session, state, 1)
            state = update_state_from_html(html, state)
            _, detected_total = extract_rows_from_html(html)
        except Exception:
            detected_total = 9999

    # ── Loop الأساسي بـ HTTP requests مباشرة ─────────────────────────────
    total_pages = detected_total if detected_total > 0 else 9999
    consecutive_errors = 0

    for pnum in range(start_page, total_pages + 1):
        try:
            html = post_page(session, state, pnum)
            rows, page_total = extract_rows_from_html(html)

            # حدّث إجمالي الصفحات لو اتغير
            if page_total > total_pages:
                total_pages = page_total

            # حدّث الـ state للـ request الجاي
            state = update_state_from_html(html, state)

            if len(rows) == 0:
                # جرب مرة تانية
                time.sleep(2)
                html = post_page(session, state, pnum)
                rows, _ = extract_rows_from_html(html)
                state = update_state_from_html(html, state)

            all_data.extend(rows)
            consecutive_errors = 0

            print(
                f"صفحة {pnum:>4} / {total_pages}"
                f"  →  {len(rows):>3} rows"
                f"  (الإجمالي: {len(all_data)})"
            )

            # لو لقينا 0 rows لأول مرة وإحنا في آخر الصفحات = خلصنا
            if len(rows) == 0 and pnum > total_pages - 5:
                print("✅ وصلنا لآخر الصفحات")
                break

            # checkpoint كل 100 صفحة
            if pnum % 100 == 0:
                save_checkpoint(all_data, pnum)
                print(f"    💾 Checkpoint: {len(all_data)} records")

            time.sleep(0.15)  # أسرع من قبل - HTTP مش browser

        except Exception as e:
            consecutive_errors += 1
            print(f"  ⚠ Error صفحة {pnum}: {str(e)[:80]}")
            if consecutive_errors >= 10:
                print("🛑 10 أخطاء متتالية - بنوقف")
                break
            time.sleep(2)

    print(f"\n✅ جمعنا {len(all_data)} records من {pnum} صفحة")

    # احفظ الـ output
    save(all_data)

    if os.path.exists(CHECKPOINT_FILE):
        os.remove(CHECKPOINT_FILE)


def save(data, out_xlsx="eda_cosmetics.xlsx", out_csv="eda_cosmetics.csv"):
    df = pd.DataFrame(data)
    df = df.drop_duplicates().reset_index(drop=True)

    # ── CSV أولاً (سريع) ──────────────────────────────────────────────────
    df.to_csv(out_csv, index=False, encoding="utf-8-sig")
    print(f"✅ CSV محفوظ: {out_csv} ({len(df)} records)")

    # ── Excel ─────────────────────────────────────────────────────────────
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "EDA Cosmetics"

    header_fill  = PatternFill("solid", start_color="2F3483")
    header_font  = Font(name="Arial", bold=True, color="FFFFFF", size=11)
    center_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left_align   = Alignment(horizontal="left",   vertical="center", wrap_text=True)
    thin_border  = Border(
        left=Side(style="thin"), right=Side(style="thin"),
        top=Side(style="thin"),  bottom=Side(style="thin"),
    )

    headers    = ["#", "Trade Name", "Trade Details", "Applicant", "Dosage Form"]
    col_widths = [5, 45, 25, 35, 18]

    for col_idx, (h, w) in enumerate(zip(headers, col_widths), 1):
        cell = ws.cell(row=1, column=col_idx, value=h)
        cell.font = header_font; cell.fill = header_fill
        cell.alignment = center_align; cell.border = thin_border
        ws.column_dimensions[get_column_letter(col_idx)].width = w

    ws.row_dimensions[1].height = 30
    ws.freeze_panes = "A2"

    fill_odd  = PatternFill("solid", start_color="F0F0FA")
    fill_even = PatternFill("solid", start_color="FFFFFF")
    data_font = Font(name="Arial", size=10)

    for row_idx, record in enumerate(df.itertuples(index=False), start=2):
        row_fill = fill_odd if row_idx % 2 == 0 else fill_even
        values   = [row_idx - 1] + list(record)
        for col_idx, value in enumerate(values, 1):
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            cell.font = data_font; cell.fill = row_fill
            cell.border = thin_border
            cell.alignment = center_align if col_idx == 1 else left_align
        ws.row_dimensions[row_idx].height = 20

    ws.cell(row=len(df) + 3, column=1,
            value=f"Total Records: {len(df)}").font = Font(bold=True, size=11)
    wb.save(out_xlsx)
    print(f"✅ Excel محفوظ: {out_xlsx}")

    return df


if __name__ == "__main__":
    main()