#!/opt/homebrew/bin/python3 -I
"""One-off: try Barchart's public mirror of USDA PDFs for sale dates missing from the ESMIS archive."""
import datetime as dt, sys, urllib.error
sys.path.insert(0, __import__("os").path.dirname(__file__))
import update as u

DOW = {"Mon": 0, "Wed": 2, "Sat": 5}
start, end = dt.date(2025, 9, 28), dt.date.today()
have = {(s["market"], s["date"]) for s in u.load(u.SALES, u.SALE_FIELDS)}


def gen():
    for m, info in u.MARKETS.items():
        d = start
        while d <= end:
            if d.weekday() == DOW[info["day"]] and (m, d.isoformat()) not in have:
                for day in (d, d + dt.timedelta(days=1), d + dt.timedelta(days=2)):  # release can lag the sale
                    url = f"https://s3.amazonaws.com/barchart-news-store-prod/external_links/USDA/{day:%Y%m%d}-AMS_{m}.pdf"
                    try:
                        yield m, u.get(url, tries=1)
                        break
                    except urllib.error.HTTPError:
                        pass
            d += dt.timedelta(days=1)


for m, d, n in u.ingest(gen()):
    print(u.MARKETS[m]["town"], d, n)
u.build()
