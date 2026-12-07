# Community Plastic Waste Collection, Reduction & Impact Monitoring System

**Institution:** BMSIT&M, Dept. of CSE  
**Team:** Ayush Kushwaha, Saksham Mishra, Vibhuti Gaur, Nikhita V.  
**UN Sustainable Development Goals:** SDG 12 (*Responsible Consumption and Production*) & SDG 14 (*Life Below Water*)

A low-cost, mobile-friendly two-page Streamlit + SQLite web application where anyone on campus can scan a permanent QR code to log waste in everyday terms (plastic bottles, polythene, glass bottles, cold drink cans, general garbage, dust) with an item count and photo—without any login or personal data collected.

---

## Features & App Structure

- **Page 1 — Public Dashboard (`app.py`):** View-only public dashboard with sidebar filters (date range, locations, waste categories), KPI overview (items reported & estimated kg), daily/weekly trends, location & category charts (manual locations roll up into `"Other"` with a separate breakdown table), OpenStreetMap campus map, baseline impact comparison, recent photo previews, and PII-free CSV/PDF downloads.
- **Page 2 — Open Public Entry (`pages/1_Add_Entry.py`):** Mobile-friendly quick-entry page (no login required). Scanning a QR code opens `<BASE_URL>/Add_Entry?point=<id>` with the location pre-selected. Uses plain-English everyday waste options, asks for an approximate item count (instead of requiring a weighing scale), requires clicking or uploading a photo, supports `"Other (enter manually)"` with normalised custom locations, and shows the latest 10 anonymous campus reports.

---

## Project Layout

```text
├── app.py                     # Public view-only Dashboard
├── pages/
│   └── 1_Add_Entry.py         # Open public QR entry page (item count + photo)
├── core/
│   ├── __init__.py            # Config loader (config.toml)
│   ├── db.py                  # SQLite schema, auto-setup, parameterised queries
│   ├── auth.py                # Input validation, photo validation & location normalisation
│   ├── aggregation.py         # Pure KPI, trend, location, category & map aggregations
│   ├── baseline.py            # Pure baseline vs current reduction % logic
│   └── reports.py             # PII-free CSV and formatted fpdf2 PDF report builders
├── scripts/
│   ├── seed.py                # Loads setup CSVs + 45-day demo data; --wipe-demo flag
│   └── generate_qr.py         # Generates labelled QR PNGs and A4 PDF sheet
├── data/setup/
│   ├── areas.csv
│   ├── points.csv             # TODO: replace placeholder BMSIT&M GPS coordinates
│   ├── baselines.csv
│   └── volunteers.csv
├── tests/                     # pytest unit & AppTest suite
├── config.toml                # Reduction target (20%), BASE_URL, DB & uploads config
└── requirements.txt
```

---

## 1. Setup & Installation

Requires **Python 3.11+**.

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

---

## 2. Seeding Demo Data & Wiping Demo Data

Run the seed script to populate ~45 days of realistic demo reports:

```bash
python scripts/seed.py
```

While demo entries exist, the Dashboard displays a **DEMO MODE** banner. To wipe only demo entries and start the real campus pilot clean (keeping areas, points, waste categories, and baselines intact):

```bash
python scripts/seed.py --wipe-demo
```

To regenerate a fresh 45-day demo dataset at any time:

```bash
python scripts/seed.py --reseed
```

*(Note: On a fresh deployment such as Streamlit Community Cloud, `app.py` and `pages/1_Add_Entry.py` automatically initialise the database schema and load `data/setup/*.csv` on startup.)*

---

## 3. Replacing Placeholder GPS Coordinates

`data/setup/points.csv` currently uses placeholder coordinates near BMSIT&M, Yelahanka, Bengaluru (~`13.134, 77.568`):

> **TODO:** Replace the placeholder `latitude` and `longitude` values in `data/setup/points.csv` with measured GPS coordinates for each fixed campus collection point, then run `python scripts/seed.py --wipe-demo` (or `python scripts/seed.py`).

Leave `latitude` and `longitude` blank for `Other (enter manually)` (`is_other = 1`).

---

## 4. Generating Permanent Always-Available QR Codes

A QR code is permanent as long as the URL it encodes is hosted at a permanent public web address (instead of `localhost` or a temporary laptop IP).

### Step A — Deploy Free on Streamlit Community Cloud (Recommended for Permanent QR)
1. Push this repository to GitHub (database and local uploads are gitignored).
2. Go to [share.streamlit.io](https://share.streamlit.io/), connect your GitHub repo, and set the main file path to `app.py`.
3. Once deployed, copy your permanent public URL (for example: `https://bmsitm-waste-monitor.streamlit.app`).

### Step B — Generate Your Permanent QR Stickers
Update `BASE_URL` under `[qr]` in `config.toml` (or pass `--base-url` directly):

```bash
python scripts/generate_qr.py --base-url https://bmsitm-waste-monitor.streamlit.app
```

This generates one labelled PNG per fixed point and a printable A4 PDF sheet at `data/qr/campus_qr_sheet.pdf`. Each QR permanently opens `<BASE_URL>/Add_Entry?point=<id>` on any smartphone and skips `Other (enter manually)`.

### Local Wi-Fi Demo Option
To test QR scanning on phones on the same Wi-Fi without cloud hosting yet:
1. Find your laptop's IPv4 address (`ipconfig` on Windows -> e.g. `192.168.1.42`).
2. Run:
   ```bash
   python scripts/generate_qr.py --base-url http://192.168.1.42:8501
   streamlit run app.py --server.address 0.0.0.0 --server.port 8501
   ```

---

## 5. Running Locally & Testing

```bash
streamlit run app.py
pytest -v
```
