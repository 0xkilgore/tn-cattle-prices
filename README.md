# Middle Tennessee Cattle Prices

Weekly auction prices for Carthage (Smith County Commission Co.) and nearby barns, from USDA AMS Market News.

**Live page:** https://tn-cattle-prices.vercel.app

## How it works

- `update.py latest` downloads each barn's newest USDA report PDF, parses every lot, and appends to the CSVs.
- `update.py backfill` pulls the USDA ESMIS archive (Dec 2018 – Sep 2025).
- `update.py build` rebuilds `site/data.json` (head-weighted averages by class, grade and weight band).
- `gapfill_barchart.py` filled Oct 2025 – Nov 2026 from Barchart's public mirror of the same USDA PDFs (Carthage and Crossville only).
- `cron.sh` runs twice a day (8am / 9pm Central) on Chris's Mac: if a new sale posted, it commits the data here and redeploys the site.
- `site/index.html` is the whole front end: one static page, no build step, vanilla JS + SVG charts.

## Data

- `lots.csv`: every reported lot (market, date, kind, class, grade, head, avg weight, price, unit, note).
- `sales.csv`: one row per sale (receipts, feeder/slaughter/replacement head counts, the USDA reporter's market summary).

## Barns (USDA report IDs)

| Barn | Town | Report |
|---|---|---|
| Smith County Commission Co. | Carthage | 2062 |
| Browning Livestock Market | Lafayette | 2071 |
| Warren Co. Livestock | McMinnville | 3675 |
| Crossville Stockyard | Crossville | 2061 |

To add a barn, add its USDA report ID to `MARKETS` in `update.py` and a color in `site/index.html`. Report PDFs live at `https://www.ams.usda.gov/mnreports/ams_<ID>.pdf`.

## Run locally

Needs Python 3 and `pdftotext` (poppler).

```bash
python3 update.py latest   # fetch newest reports
python3 update.py build    # rebuild site/data.json
cd site && python3 -m http.server 8000
```
