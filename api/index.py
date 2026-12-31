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

from urllib.parse import parse_qsl, urlencode  # noqa: E402

_inner = app.wsgi_app


def _restore_path(environ, start_response):
    qs = parse_qsl(environ.get("QUERY_STRING", ""), keep_blank_values=True)
    rest = [(k, v) for k, v in qs if k != "__path"]
    paths = [v for k, v in qs if k == "__path"]
    if paths:
        environ["PATH_INFO"] = paths[0] or "/"
    environ["QUERY_STRING"] = urlencode(rest)
    return _inner(environ, start_response)


app.wsgi_app = _restore_path
