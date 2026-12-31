"""Vercel serverless entry: export the Flask app.

Serverless filesystems are read-only except /tmp, so the SQLite DB lives
there (recreated on cold start). ML deps (pandas/scikit-learn) are too
large for Vercel functions, so they live in requirements-ml.txt for
Render/local; here predict_ml_risk falls back to the rule-based score.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app  # noqa: E402

app = create_app({"DATABASE_PATH": os.environ.get(
    "DATABASE_PATH", "/tmp/smart_logistics.db")})
