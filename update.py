#!/opt/homebrew/bin/python3 -I
"""Middle Tennessee cattle auction prices from USDA AMS Market News.

  update.py backfill   # pull archived reports from USDA ESMIS (2018 - Sep 2025)
  update.py latest     # pull each barn's newest report from ams.usda.gov
  update.py build      # rebuild site/data.json from lots.csv

PDFs are parsed in a temp dir and thrown away; only lots.csv is kept.
"""
import csv, json, re, subprocess, sys, tempfile, time, urllib.request
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOTS = HERE / "lots.csv"
SALES = HERE / "sales.csv"
SITE = HERE / "site"
MARKETS = {
    "2062": dict(name="Smith County Commission Co.", town="Carthage", county="Smith", day="Sat", miles=0, home=True),
    "2071": dict(name="Browning Livestock Market", town="Lafayette", county="Macon", day="Wed", miles=19),
    "3675": dict(name="Warren Co. Livestock", town="McMinnville", county="Warren", day="Mon", miles=41),
    "2061": dict(name="Crossville Stockyard", town="Crossville", county="Cumberland", day="Sat", miles=56),
}
LOT_FIELDS = ["market", "date", "kind", "cls", "grade", "head", "wt", "price", "unit", "note"]
SALE_FIELDS = ["market", "date", "receipts", "feeder", "slaughter", "replacement", "summary"]
UA = {"User-Agent": "Mozilla/5.0 (cattle-price-tracker)"}


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))


def num(s):
    return float(s.replace(",", ""))


def parse_pdf(data, market):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "r.pdf"
        p.write_bytes(data)
        text = subprocess.run(["pdftotext", "-layout", str(p), "-"], capture_output=True, text=True).stdout
    m = re.search(r"Report for (\d+)/(\d+)/(\d{4})", text)
    if not m:
        return None, None, []
    date = f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"

    def rec(label):
        m = re.search(label + r":\s+([\d,]+)", text)
        return int(m.group(1).replace(",", "")) if m else ""

    s = re.search(r"\n\s*(Compared to.*?)(?:Feeder cattle supply over|\n\n\n)", text, re.S)
    summary = " ".join(s.group(1).split()) if s else ""
    sale = dict(market=market, date=date, receipts=rec("Total Receipts"), feeder=rec("Feeder Cattle"),
                slaughter=rec("Slaughter Cattle"), replacement=rec("Replacement Cattle"), summary=summary[:600])

    lots, sec = [], None
    for line in text.splitlines():
        s = line.strip()
        h = re.match(r"^([A-Z][A-Z \-]+?) - (.+?) \((Per [^)/]*)", s)
        if h:
            sec = (h.group(1).strip(), h.group(2).strip(), h.group(3).strip())
            continue
        if not sec:
            continue
        cls, grade, unit = sec
        if unit == "Per Cwt":
            r = re.match(r"^(\d+)\s+[\d\-]+\s+(\d+)\s+[\d\.\-]+\s+([\d\.,]+)\s*(.*)$", s)
            if r:
                kind = "slaughter" if cls in ("COWS", "BULLS") and ("%" in grade or re.match(r"^\d", grade)) else "feeder"
                if cls not in ("STEERS", "HEIFERS", "BULLS", "COWS"):
                    kind = "other"
                lots.append(dict(market=market, date=date, kind=kind, cls=cls, grade=grade, head=int(r.group(1)),
                                 wt=int(r.group(2)), price=num(r.group(3)), unit="cwt", note=r.group(4).strip()))
        else:  # replacement: Age Stage Head WtRange AvgWt PriceRange AvgPrice
            r = re.match(r"^(\S+)\s+(\S+)\s+(\d+)\s+[\d\-]+\s+(\d+)\s+[\d\.,\-]+\s+([\d\.,]+)\s*(.*)$", s)
            if r:
                lots.append(dict(market=market, date=date, kind="replacement", cls=cls, grade=grade,
                                 head=int(r.group(3)), wt=int(r.group(4)), price=num(r.group(5)), unit="head",
                                 note=f"age {r.group(1)} stage {r.group(2)} {r.group(6)}".strip()))
    return date, sale, lots


def load(path, fields):
    if not path.exists():
        return []
    with open(path) as f:
        return list(csv.DictReader(f))


def save(path, rows, fields):
    rows.sort(key=lambda r: (r["date"], r["market"]))
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def ingest(items):
    """items: iterable of (market, pdf_bytes). Replaces any existing rows for that market+date."""
    lots, sales = load(LOTS, LOT_FIELDS), load(SALES, SALE_FIELDS)
    added = []
    for market, data in items:
        date, sale, new = parse_pdf(data, market)
        if not date or not new:
            continue
        lots = [l for l in lots if not (l["market"] == market and l["date"] == date)] + new
        sales = [s for s in sales if not (s["market"] == market and s["date"] == date)] + [sale]
        added.append((market, date, len(new)))
    save(LOTS, lots, LOT_FIELDS)
    save(SALES, sales, SALE_FIELDS)
    return added


def backfill():
    have = {(s["market"], s["date"]) for s in load(SALES, SALE_FIELDS)}
    for market in MARKETS:
        urls, page = {}, 0
        while True:
            j = json.loads(get(f"https://esmis.nal.usda.gov/api/v1/release/findByIdentifier/AMS_{market}?page={page}"))
            for r in j["results"]:
                d = r["release_datetime"][:10]
                pdf = [f for f in r["files"] if f.lower().endswith(".pdf")]
                if pdf:
                    urls.setdefault(d, pdf[0])
            page += 1
            if page >= j["pager"]["total_pages"]:
                break
        todo = sorted(urls)
        print(f"{market}: {len(todo)} archived releases", flush=True)

        def gen():
            for d in todo:
                if (market, d) in have:  # release date usually == sale date
                    continue
                try:
                    yield market, get(urls[d])
                except Exception as e:
                    print("  skip", d, e)
        n = ingest(gen())
        print(f"  ingested {len(n)} sales", flush=True)


def latest():
    """Prints one line per sale not seen before; prints nothing if nothing is new."""
    have = {(s["market"], s["date"]) for s in load(SALES, SALE_FIELDS)}

    def gen():
        for market in MARKETS:
            yield market, get(f"https://www.ams.usda.gov/mnreports/ams_{market}.pdf")
            time.sleep(1)
    new = [(m, d, n) for m, d, n in ingest(gen()) if (m, d) not in have]
    for m, d, n in new:
        print(f"{MARKETS[m]['town']}: new sale {d} ({n} lots)")
    return new


BANDS = [(300, 400, "300-399"), (400, 500, "400-499"), (500, 600, "500-599"), (600, 700, "600-699"),
         (700, 800, "700-799"), (800, 900, "800-899")]


def tier(grade):
    g = grade.replace("Medium and Large", "").strip()
    if "Small" in grade or "Large 3" in grade:
        return None
    if g in ("1-2", "1"):
        return "1"
    if g in ("2-3", "2"):
        return "2"
    return None


def build():
    lots, sales = load(LOTS, LOT_FIELDS), load(SALES, SALE_FIELDS)
    agg = defaultdict(lambda: [0, 0.0])  # (series, market, date) -> head, head*price
    for l in lots:
        hd, pr, wt = int(l["head"]), float(l["price"]), int(l["wt"])
        if l["note"].startswith("Fleshy") or "Thin" in l["note"]:
            continue
        key = None
        if l["kind"] == "feeder" and l["cls"] in ("STEERS", "HEIFERS", "BULLS"):
            t = tier(l["grade"])
            band = next((b for a, z, b in BANDS if a <= wt < z), None)
            if t and band:
                key = f"{l['cls'].lower()}|{t}|{band}"
        elif l["kind"] == "slaughter" and l["cls"] == "COWS":
            g = l["grade"].split()[0].lower()  # breaker / boner / lean
            if g in ("breaker", "boner", "lean") and "Average" in l["note"]:
                key = f"cows|{g}|all"
        elif l["kind"] == "slaughter" and l["cls"] == "BULLS" and "Average" in l["note"]:
            key = "slbulls|1|all"
        elif l["kind"] == "replacement" and l["cls"] in ("BRED COWS", "BRED HEIFERS", "COW-CALF PAIRS"):
            if re.search(r"Large 1\b|Large 1-2", l["grade"]):
                key = f"{l['cls'].lower().replace(' ', '')}|1|all"
        if key:
            a = agg[(key, l["market"], l["date"])]
            a[0] += hd
            a[1] += hd * pr
    series = defaultdict(lambda: defaultdict(list))
    for (key, m, d), (hd, tot) in sorted(agg.items(), key=lambda x: x[0][2]):
        series[key][m].append([d, round(tot / hd, 2), hd])
    latest = {}
    for m in MARKETS:
        ds = sorted({s["date"] for s in sales if s["market"] == m})
        if ds:
            s = next(s for s in sales if s["market"] == m and s["date"] == ds[-1])
            latest[m] = dict(date=ds[-1], receipts=s["receipts"], summary=s["summary"], first=ds[0], count=len(ds))
    out = dict(updated=time.strftime("%Y-%m-%d"), markets=MARKETS, latest=latest, series=series,
               sales=[dict(market=s["market"], date=s["date"], receipts=s["receipts"]) for s in sales])
    SITE.mkdir(exist_ok=True)
    (SITE / "data.json").write_text(json.dumps(out, separators=(",", ":")))
    print("data.json:", len(series), "series,", len(sales), "sales,", (SITE / "data.json").stat().st_size // 1024, "KB")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "latest"
    if cmd == "latest":
        if latest():
            build()
            sys.exit(10)  # tells cron.sh to deploy
    else:
        {"backfill": backfill, "build": build}[cmd]()
        if cmd != "build":
            build()
