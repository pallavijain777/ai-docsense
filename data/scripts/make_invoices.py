"""Generate synthetic invoices for the Invoices demo workspace, with exact ground truth.

All companies are fictional. Three layouts, three currencies, mixed date formats, and deliberate problems
that the workspace checks should catch:
  #5  total doesn't equal subtotal + tax        #11 duplicate of #3 (re-sent)
  #14 no PO number                              #17 due date before invoice date
  #20 amount ~10x this supplier's usual         #23 VAT ID missing

Output: data/samples/invoices/*.pdf + ground_truth.json   (deterministic; safe to commit)
Run:    apps/api/.venv/Scripts/python.exe data/scripts/make_invoices.py
"""

import json
import random
from datetime import date, timedelta
from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parents[1] / "samples" / "invoices"
BUYER = ("Lumen & Leaf Retail Ltd (fictional)", "14 Orchard Row, Bristol BS1 4XX, United Kingdom")

SUPPLIERS = [
    # name, address, currency, vat rate, vat id, layout, typical subtotal range
    ("Brightwater Office Supplies Ltd", "2 Canal Street, Leeds LS1 2AB, UK", "GBP", 0.20, "GB 314 1592 65", "A", (180, 900)),
    ("Kestrel Logistics GmbH", "Hafenstraße 12, 20457 Hamburg, Germany", "EUR", 0.19, "DE 271828182", "B", (900, 3200)),
    ("Tidewell Cleaning Services", "88 Marsh Lane, Bristol BS3 1QQ, UK", "GBP", 0.20, "GB 161 8033 98", "C", (300, 700)),
    ("Quillon IT Solutions Inc.", "500 Market St, Suite 210, San Jose, CA 95113, USA", "USD", 0.00, "US 94-1414213", "B", (1500, 6000)),
    ("Meadowlark Print Co.", "7 Mill Yard, Bath BA1 1AA, UK", "GBP", 0.20, "GB 577 2156 64", "A", (120, 650)),
    ("Ashford Packaging BV", "Keizersgracht 101, 1015 CJ Amsterdam, Netherlands", "EUR", 0.21, "NL 001732050B01", "C", (400, 1800)),
]
SYMBOL = {"GBP": "£", "EUR": "€", "USD": "$"}
ITEMS = {
    "Brightwater Office Supplies Ltd": ["A4 copier paper (box of 5 reams)", "Toner cartridge, black", "Desk organisers", "Whiteboard markers (pack of 12)"],
    "Kestrel Logistics GmbH": ["Pallet freight Hamburg–Bristol", "Customs clearance", "Fuel surcharge", "Warehouse handling"],
    "Tidewell Cleaning Services": ["Office cleaning, weekly (4 visits)", "Window cleaning", "Washroom supplies"],
    "Quillon IT Solutions Inc.": ["Managed IT support (monthly)", "Laptop setup and imaging", "Cloud backup licence", "On-site engineer, hourly"],
    "Meadowlark Print Co.": ["Flyers A5, 2,000", "Shelf labels, 500", "Window posters A1"],
    "Ashford Packaging BV": ["Recycled shipping boxes (500)", "Paper void fill", "Branded tape rolls"],
}


def fmt_date(d: date, style: str) -> str:
    return {"long": d.strftime("%d %B %Y").lstrip("0"), "iso": d.isoformat(), "us": d.strftime("%m/%d/%Y"),
            "eu": d.strftime("%d.%m.%Y")}[style]


def money(sym: str, v: float) -> str:
    return f"{sym}{v:,.2f}"


def build_invoices() -> list[dict]:
    rng = random.Random(2026)
    invoices = []
    start = date(2026, 6, 2)
    for i in range(1, 25):
        sup = SUPPLIERS[(i - 1) % len(SUPPLIERS)]
        name, addr, cur, vat, vat_id, layout, (lo, hi) = sup
        issued = start + timedelta(days=7 * (i - 1) + rng.randint(0, 4))
        lines = []
        for item in rng.sample(ITEMS[name], k=min(3, len(ITEMS[name]))):
            qty = rng.randint(1, 6)
            unit = round(rng.uniform(lo / 6, hi / 4), 2)
            lines.append({"desc": item, "qty": qty, "unit": unit, "amount": round(qty * unit, 2)})
        inv = {
            "file": f"invoice-{i:02d}.pdf", "n": i, "layout": layout,
            "supplier_name": name, "supplier_address": addr, "supplier_vat_id": vat_id,
            "invoice_number": f"{name.split()[0][:3].upper()}-{2026}{i:03d}",
            "invoice_date": issued.isoformat(), "due_date": (issued + timedelta(days=30)).isoformat(),
            "currency": cur, "po_number": f"PO-{48000 + i * 7}", "lines": lines,
            "date_style": {"GBP": "long", "EUR": "eu", "USD": "us"}[cur] if i % 4 else "iso",
            "issues": [],
        }
        invoices.append(inv)

    # deliberate problems
    invoices[19]["lines"] = [dict(l, qty=l["qty"] * 10, amount=round(l["amount"] * 10, 2)) for l in invoices[19]["lines"]]
    invoices[19]["issues"].append("outlier_amount")
    dup = json.loads(json.dumps(invoices[2]))
    dup.update({"file": "invoice-11.pdf", "n": 11, "resent_note": True, "issues": ["duplicate_of_03"]})
    invoices[10] = dup
    invoices[13]["po_number"] = None
    invoices[13]["issues"].append("missing_po")
    d17 = date.fromisoformat(invoices[16]["invoice_date"])
    invoices[16]["due_date"] = (d17 - timedelta(days=5)).isoformat()
    invoices[16]["issues"].append("due_before_issue")
    invoices[22]["supplier_vat_id"] = None
    invoices[22]["issues"].append("missing_vat_id")

    for inv in invoices:
        vat = next(s[3] for s in SUPPLIERS if s[0] == inv["supplier_name"])
        inv["subtotal"] = round(sum(l["amount"] for l in inv["lines"]), 2)
        inv["tax_amount"] = round(inv["subtotal"] * vat, 2)
        inv["total_amount"] = round(inv["subtotal"] + inv["tax_amount"], 2)
        inv["printed_total"] = inv["total_amount"]
    invoices[4]["printed_total"] = round(invoices[4]["total_amount"] + 12.40, 2)  # #5: doesn't add up
    invoices[4]["issues"].append("total_mismatch")
    return invoices


CSS = """
* { font-family: sans-serif; }
body { font-size: 10px; color: #222; }
h1 { font-size: 22px; margin: 0 0 4px 0; }
.muted { color: #666; }
table { width: 100%; border-collapse: collapse; margin-top: 10px; }
th { text-align: left; border-bottom: 1px solid #999; padding: 4px; font-size: 9px; }
td { padding: 4px; border-bottom: 1px solid #ddd; }
td.r, th.r { text-align: right; }
.tot td { border: none; }
.box { border: 1px solid #bbb; padding: 6px; }
.banner { background: #1f3a5f; color: white; padding: 8px; }
"""


def html_for(inv: dict) -> str:
    sym = SYMBOL[inv["currency"]]
    d = lambda iso: fmt_date(date.fromisoformat(iso), inv["date_style"])  # noqa: E731
    rows = "".join(
        f"<tr><td>{l['desc']}</td><td class='r'>{l['qty']}</td><td class='r'>{money(sym, l['unit'])}</td>"
        f"<td class='r'>{money(sym, l['amount'])}</td></tr>" for l in inv["lines"])
    vat_line = f"VAT reg. no: {inv['supplier_vat_id']}" if inv["supplier_vat_id"] else ""
    po = f"Purchase order: {inv['po_number']}" if inv["po_number"] else ""
    tax_label = "VAT" if inv["currency"] != "USD" else "Sales tax"
    totals = (f"<table class='tot'><tr><td></td><td class='r'>Subtotal</td><td class='r'>{money(sym, inv['subtotal'])}</td></tr>"
              f"<tr><td></td><td class='r'>{tax_label}</td><td class='r'>{money(sym, inv['tax_amount'])}</td></tr>"
              f"<tr><td></td><td class='r'><b>Total due ({inv['currency']})</b></td>"
              f"<td class='r'><b>{money(sym, inv['printed_total'])}</b></td></tr></table>")
    note = "<p class='muted'><b>Re-sent copy</b> - please disregard if already paid.</p>" if inv.get("resent_note") else ""
    footer = "<p class='muted'>SYNTHETIC SAMPLE for the AI DocSense demo. All companies are fictional.</p>"
    head_table = "<table><tr><th>Description</th><th class='r'>Qty</th><th class='r'>Unit price</th><th class='r'>Amount</th></tr>"

    if inv["layout"] == "A":
        return (f"<h1>{inv['supplier_name']}</h1><p class='muted'>{inv['supplier_address']}<br>{vat_line}</p>"
                f"<h2>INVOICE</h2><p>Invoice no: <b>{inv['invoice_number']}</b><br>Invoice date: {d(inv['invoice_date'])}"
                f"<br>Payment due: {d(inv['due_date'])}<br>{po}</p>"
                f"<p><b>Bill to</b><br>{BUYER[0]}<br>{BUYER[1]}</p>{note}{head_table}{rows}</table>{totals}"
                f"<p>Payment terms: 30 days. Bank transfer to sort code 00-00-00, account 00000000.</p>{footer}")
    if inv["layout"] == "B":
        return (f"<div class='banner'><h1>TAX INVOICE</h1>{inv['supplier_name']}</div>"
                f"<table><tr><td class='box'><b>From</b><br>{inv['supplier_name']}<br>{inv['supplier_address']}<br>{vat_line}</td>"
                f"<td class='box'><b>Customer</b><br>{BUYER[0]}<br>{BUYER[1]}</td>"
                f"<td class='box'>Number: {inv['invoice_number']}<br>Date: {d(inv['invoice_date'])}"
                f"<br>Due: {d(inv['due_date'])}<br>{po}</td></tr></table>{note}{head_table}{rows}</table>{totals}{footer}")
    return (f"<p><b>{inv['supplier_name'].upper()}</b><br>{inv['supplier_address']}</p>"
            f"<p>{vat_line}</p><p>Invoice {inv['invoice_number']} - issued {d(inv['invoice_date'])} - "
            f"amount due by {d(inv['due_date'])}</p><p>{po}</p><p>Customer: {BUYER[0]}</p>{note}"
            f"{head_table}{rows}</table>{totals}{footer}")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    invoices = build_invoices()
    truth = []
    for inv in invoices:
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)  # A4
        page.insert_htmlbox(pymupdf.Rect(40, 40, 555, 802), html_for(inv), css=CSS)
        doc.save(OUT / inv["file"])
        doc.close()
        truth.append({k: inv[k] for k in ("file", "supplier_name", "supplier_vat_id", "invoice_number", "invoice_date",
                                           "due_date", "currency", "po_number", "subtotal", "tax_amount", "issues")}
                     | {"total_amount": inv["printed_total"]})
    (OUT / "ground_truth.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")
    print(f"wrote {len(invoices)} invoices to {OUT}")


if __name__ == "__main__":
    main()
