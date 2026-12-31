# Smart Logistics AI

AI-based smart logistics and accessibility intelligence platform for India:
real road routing, live destination weather, transparent rule-based risk
scoring, an ML risk model, and accessibility scoring from real map data.

## Features

- **Route analysis** — geocoding via OpenStreetMap Nominatim and real road
  routes (distance, duration, alternatives, geometry) via OSRM, drawn on a
  Leaflet map.
- **Live weather** — Open-Meteo forecast for the destination on the delivery
  date (rain amount/probability, wind). Dates beyond the 16-day forecast
  window are labelled as such instead of guessed.
- **Risk scoring** — a transparent weighted rule-based score (traffic,
  weather, road, vehicle load, priority) computed per route, plus a Random
  Forest ML score for comparison. Traffic is a time-of-day *estimate* and is
  labelled that way in the UI.
- **Accessibility** — scored from OpenStreetMap data (Overpass API):
  wheelchair-accessible places, accessible toilets, health facilities,
  transport stops and tactile paving within a chosen radius, with the raw
  counts shown behind the score.
- **Analytics** — every analysis is stored in SQLite and summarised on a
  dashboard.
- **Interface** — dark premium UI with an emerald (`#23d65f`) accent, pill
  navigation/buttons, rounded cards and Archivo/Inter typography. The demo
  is open — there is no login or demo account. On Vercel the ML dependencies
  are omitted, so risk scoring is rule-based only (see `api/index.py`).

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python ml_model.py               # train the ML model (creates data/)
python app.py                    # http://127.0.0.1:5000
```

Configuration via environment variables: `SECRET_KEY`, `FLASK_DEBUG`
(`1` to enable), `HOST`, `PORT`. See `.env.example`.

## Tests

```bash
python -m unittest discover -s tests -v
```

Tests run fully offline; external services are mocked.

## Project structure

```
app.py            Flask app factory and routes
services.py       External data: Nominatim, OSRM, Open-Meteo, Overpass
risk.py           Pure risk-scoring logic (unit-tested)
validation.py     Server-side form validation
database.py       SQLite persistence (context-managed connections)
ml_model.py       Reproducible model training + lazy prediction
templates/        Jinja templates (base + one per page)
static/           CSS and progressive-enhancement JS
tests/            Offline unit/integration tests
data/             Generated dataset, metrics (model file is git-ignored)
instance/         SQLite database (git-ignored)
```

## About the ML model

Training data is **synthetic**: generated deterministically from the
documented rule-based risk formula plus noise (`ml_model.generate_dataset`),
saved to `data/ml_dataset.csv`, with metrics in `data/metrics.json`. This is
stated openly rather than presented as real-world data. The app loads the
model lazily and falls back to the rule-based score if the model file is
missing, so it never crashes at startup.

## Data sources & honesty notes

| Signal | Source | Real or estimate? |
|---|---|---|
| Distance, time, route geometry | OSRM / OpenStreetMap | Real |
| Weather | Open-Meteo forecast | Real forecast |
| Accessibility counts | OpenStreetMap via Overpass | Real, coverage varies |
| Traffic | Time-of-day heuristic | Estimate (labelled) |
| Road risk | Distance + average speed | Estimate (labelled) |
| ML training data | Generated from risk formula | Synthetic (documented) |

## Deploy online (Render, free)

The repo includes a `render.yaml` Blueprint, so deployment is mostly
clicking:

1. Sign in at [render.com](https://render.com) with your GitHub account.
2. Click **New → Blueprint** and select this repository.
3. Render reads `render.yaml`, builds the app (including training the ML
   model), and gives you a public `https://smart-logistics-ai.onrender.com`
   style URL. Every push to `main` redeploys automatically.

Free-tier notes: the service sleeps after 15 minutes without traffic and
takes about a minute to wake, and the SQLite database resets when the
service restarts — fine for a demo/portfolio link.
