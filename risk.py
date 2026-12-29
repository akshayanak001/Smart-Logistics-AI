"""Pure, testable risk-scoring logic.

Every categorical risk in the app uses exactly one vocabulary:
``Low`` / ``Medium`` / ``High``. (The original code returned "Moderate"
for traffic, which the scorer did not recognise, so moderate traffic was
silently scored the same as low traffic.)
"""
from __future__ import annotations

LEVEL_VALUES = {"Low": 20, "Medium": 50, "High": 80}
PRIORITY_VALUES = {"Normal": 20, "High": 50, "Urgent": 80}
VEHICLE_CAPACITY_KG = {"Bike": 20, "Car": 200, "Delivery Van": 800, "Truck": 5000}


def level_for_score(score: float) -> str:
    if score <= 35:
        return "Low"
    if score <= 65:
        return "Medium"
    return "High"


def traffic_risk(preferred_time: str | None, priority: str) -> str:
    """Heuristic estimate (not live traffic) based on time of day."""
    if preferred_time:
        try:
            hour = int(preferred_time.split(":")[0])
        except (ValueError, IndexError):
            hour = None
        if hour is not None and (7 <= hour <= 10 or 17 <= hour <= 20):
            return "High"
        if hour is not None and (11 <= hour <= 16 or 21 <= hour <= 22):
            return "Medium"
    return "Medium" if priority == "Urgent" else "Low"


def road_risk(distance_km: float, duration_seconds: float) -> str:
    """Estimate from exposure (distance) and average speed.

    A very low average speed over a long route suggests congestion or poor
    roads; a short route at a normal speed is low risk. Computed per route,
    so alternative routes can genuinely differ.
    """
    if duration_seconds <= 0:
        return "Medium"
    avg_speed = distance_km / (duration_seconds / 3600)
    score = 0
    if distance_km > 300:
        score += 2
    elif distance_km > 100:
        score += 1
    if avg_speed < 25:
        score += 2
    elif avg_speed < 40:
        score += 1
    if score >= 3:
        return "High"
    if score >= 1:
        return "Medium"
    return "Low"


def vehicle_risk(vehicle_type: str, package_weight_kg: float) -> str:
    capacity = VEHICLE_CAPACITY_KG.get(vehicle_type)
    if capacity is None:
        return "Medium"
    ratio = package_weight_kg / capacity
    if ratio > 1:
        return "High"
    if ratio > 0.75:
        return "Medium"
    return "Low"


def calculate_risk_score(traffic: str, weather: str, road: str,
                         vehicle: str, priority: str) -> tuple[int, str]:
    """Weighted score on a true 0-100 scale (weights sum to 1.0)."""
    score = (
        LEVEL_VALUES.get(traffic, 50) * 0.25
        + LEVEL_VALUES.get(weather, 50) * 0.30
        + LEVEL_VALUES.get(road, 50) * 0.20
        + LEVEL_VALUES.get(vehicle, 50) * 0.15
        + PRIORITY_VALUES.get(priority, 50) * 0.10
    )
    rounded = round(score)
    return rounded, level_for_score(rounded)
