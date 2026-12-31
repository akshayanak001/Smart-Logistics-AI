"""SQLite persistence. Paths are resolved relative to this file (or an
explicitly configured path), never the process working directory, and every
connection is closed via a context manager."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = (Path("/tmp/smart_logistics.db") if os.environ.get("VERCEL")
                   else BASE_DIR / "instance" / "smart_logistics.db")


@contextmanager
def get_connection(db_path: Path | str = DEFAULT_DB_PATH):
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def initialize_database(db_path: Path | str = DEFAULT_DB_PATH) -> None:
    with get_connection(db_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS route_analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                start_location TEXT NOT NULL,
                destination TEXT NOT NULL,
                goods_type TEXT,
                package_weight REAL,
                vehicle_type TEXT,
                delivery_date TEXT,
                preferred_time TEXT,
                priority TEXT,
                route_preference TEXT,
                distance REAL,
                traffic TEXT,
                weather TEXT,
                weather_risk TEXT,
                road_risk TEXT,
                vehicle_risk TEXT,
                overall_risk INTEGER,
                risk_level TEXT,
                ml_risk INTEGER,
                recommended_route TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS accessibility_analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                location TEXT NOT NULL,
                user_type TEXT,
                radius_m INTEGER,
                accessibility_score INTEGER,
                accessibility_level TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )


def save_route_analysis(result: dict, db_path: Path | str = DEFAULT_DB_PATH) -> None:
    with get_connection(db_path) as connection:
        connection.execute(
            """
            INSERT INTO route_analyses (
                start_location, destination, goods_type, package_weight,
                vehicle_type, delivery_date, preferred_time, priority,
                route_preference, distance, traffic, weather, weather_risk,
                road_risk, vehicle_risk, overall_risk, risk_level, ml_risk,
                recommended_route
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result["start_location"], result["destination"],
                result.get("goods_type"), float(result["package_weight"]),
                result.get("vehicle_type"), result.get("delivery_date"),
                result.get("preferred_time"), result.get("priority"),
                result.get("route_preference"), result.get("distance"),
                result.get("traffic"), result.get("weather"),
                result.get("weather_risk"), result.get("road_risk"),
                result.get("vehicle_risk"), result.get("overall_risk"),
                result.get("risk_level"), result.get("ml_risk_score"),
                (result.get("recommended_route") or {}).get("name", ""),
            ),
        )


def save_accessibility_analysis(result: dict,
                                db_path: Path | str = DEFAULT_DB_PATH) -> None:
    with get_connection(db_path) as connection:
        connection.execute(
            """
            INSERT INTO accessibility_analyses (
                location, user_type, radius_m, accessibility_score,
                accessibility_level
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                result["location"], result.get("user_type"),
                result.get("radius_m"), result.get("score"),
                result.get("level"),
            ),
        )


def analytics_summary(db_path: Path | str = DEFAULT_DB_PATH) -> dict:
    """One aggregate query per table instead of a dozen round-trips."""
    with get_connection(db_path) as connection:
        route = connection.execute(
            """
            SELECT COUNT(*) AS total,
                   COALESCE(AVG(overall_risk), 0) AS average_risk,
                   SUM(risk_level = 'Low') AS low_risk,
                   SUM(risk_level = 'Medium') AS medium_risk,
                   SUM(risk_level = 'High') AS high_risk,
                   SUM(weather_risk = 'Low') AS low_weather,
                   SUM(weather_risk = 'Medium') AS medium_weather,
                   SUM(weather_risk = 'High') AS high_weather
            FROM route_analyses
            """
        ).fetchone()
        access = connection.execute(
            """
            SELECT COUNT(*) AS total,
                   COALESCE(AVG(accessibility_score), 0) AS average_score
            FROM accessibility_analyses
            """
        ).fetchone()
        recent = connection.execute(
            """
            SELECT start_location, destination, distance, overall_risk,
                   risk_level, created_at
            FROM route_analyses ORDER BY id DESC LIMIT 5
            """
        ).fetchall()

    def count(value) -> int:
        return int(value or 0)

    return {
        "total_routes": count(route["total"]),
        "average_risk": round(route["average_risk"]),
        "low_risk": count(route["low_risk"]),
        "medium_risk": count(route["medium_risk"]),
        "high_risk": count(route["high_risk"]),
        "low_weather": count(route["low_weather"]),
        "medium_weather": count(route["medium_weather"]),
        "high_weather": count(route["high_weather"]),
        "total_accessibility": count(access["total"]),
        "average_accessibility": round(access["average_score"]),
        "recent_routes": [dict(row) for row in recent],
    }
