"""External data services: real geocoding, routing, weather and
accessibility data. Nothing here invents numbers — when a service cannot
answer, callers get an explicit error or an "unavailable" result instead of
fabricated scores."""
from __future__ import annotations

from datetime import date, timedelta

import requests

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OSRM_URL = "https://router.project-osrm.org/route/v1/driving"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.openstreetmap.ru/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.nchc.org.tw/api/interpreter",
]
HEADERS = {"User-Agent": "Smart-Logistics-AI/2.0 (educational project)"}


class ServiceError(Exception):
    """Raised when an external service cannot provide an answer."""


def geocode_location(location: str) -> dict | None:
    location = (location or "").strip()
    if not location:
        return None
    try:
        response = requests.get(
            NOMINATIM_URL,
            params={"q": location, "format": "jsonv2", "limit": 1,
                    "countrycodes": "in"},
            headers=HEADERS, timeout=15,
        )
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise ServiceError("Geocoding service unavailable. Try again shortly.") from exc
    if not data:
        return None
    return {
        "lat": float(data[0]["lat"]),
        "lon": float(data[0]["lon"]),
        "display_name": data[0].get("display_name", location),
    }


def format_duration(seconds: float) -> str:
    total_minutes = max(1, round(float(seconds) / 60))
    hours, minutes = divmod(total_minutes, 60)
    return f"{hours}h {minutes}m" if hours else f"{minutes}m"


def get_routes(start: dict, end: dict) -> list[dict]:
    url = f"{OSRM_URL}/{start['lon']},{start['lat']};{end['lon']},{end['lat']}"
    try:
        response = requests.get(
            url,
            params={"overview": "full", "geometries": "geojson",
                    "alternatives": "true", "steps": "false"},
            headers=HEADERS, timeout=30,
        )
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise ServiceError("Routing service unavailable. Check your connection and try again.") from exc
    if data.get("code") != "Ok" or not data.get("routes"):
        raise ServiceError("No drivable road route was found between those places.")
    routes = []
    for index, route in enumerate(data["routes"]):
        duration = float(route["duration"])
        routes.append({
            "id": index + 1,
            "name": "Primary Route" if index == 0 else f"Alternative Route {index}",
            "distance": round(route["distance"] / 1000, 2),
            "time": format_duration(duration),
            "duration_seconds": duration,
            "geometry": route.get("geometry"),
        })
    return routes


# WMO weather codes that matter for road transport.
_SEVERE_CODES = {65, 67, 75, 82, 86, 95, 96, 99}      # heavy rain/snow, storms
_MODERATE_CODES = {51, 53, 55, 61, 63, 71, 73, 80, 81, 85}
_CODE_LABELS = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Fog", 51: "Light drizzle", 53: "Drizzle",
    55: "Dense drizzle", 61: "Light rain", 63: "Rain", 65: "Heavy rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 80: "Rain showers",
    81: "Rain showers", 82: "Violent rain showers", 95: "Thunderstorm",
    96: "Thunderstorm with hail", 99: "Thunderstorm with hail",
}


def get_weather(lat: float, lon: float, delivery_date: date) -> dict:
    """Real forecast from Open-Meteo for the destination on the delivery
    date. Forecasts only exist ~16 days out; beyond that we say so instead
    of guessing."""
    today = date.today()
    if delivery_date > today + timedelta(days=15):
        return {
            "label": "Forecast not yet available",
            "risk": "Medium",
            "note": "Delivery date is beyond the 16-day forecast window, "
                    "so a neutral Medium weather risk was assumed.",
            "precipitation_mm": None, "precipitation_probability": None,
            "wind_kmh": None,
        }
    last_exc = None
    for _attempt in range(2):
        try:
            response = requests.get(
                OPEN_METEO_URL,
                params={
                    "latitude": lat, "longitude": lon,
                    "daily": "weather_code,precipitation_sum,"
                             "precipitation_probability_max,wind_speed_10m_max",
                    "start_date": delivery_date.isoformat(),
                    "end_date": delivery_date.isoformat(),
                    "timezone": "Asia/Kolkata",
                },
                headers=HEADERS, timeout=20,
            )
            response.raise_for_status()
            daily = response.json()["daily"]
            code = int(daily["weather_code"][0])
            precip = float(daily["precipitation_sum"][0] or 0)
            prob = daily["precipitation_probability_max"][0]
            wind = float(daily["wind_speed_10m_max"][0] or 0)
            break
        except (requests.RequestException, ValueError, KeyError,
                IndexError, TypeError) as exc:
            last_exc = exc
    else:
        # Never fail the whole route analysis because the weather API is
        # unreachable from the host; degrade honestly to a neutral risk.
        return {
            "label": "Weather unavailable",
            "risk": "Medium",
            "note": "The live weather service could not be reached, so a "
                    "neutral Medium weather risk was assumed.",
            "precipitation_mm": None, "precipitation_probability": None,
            "wind_kmh": None,
        }

    if code in _SEVERE_CODES or precip >= 20 or wind >= 60:
        risk = "High"
    elif code in _MODERATE_CODES or precip >= 2 or (prob or 0) >= 60 or wind >= 40:
        risk = "Medium"
    else:
        risk = "Low"
    return {
        "label": _CODE_LABELS.get(code, "Unknown conditions"),
        "risk": risk,
        "note": "Live forecast for the destination from Open-Meteo.",
        "precipitation_mm": precip,
        "precipitation_probability": prob,
        "wind_kmh": wind,
    }


def get_accessibility(lat: float, lon: float, radius_m: int) -> dict:
    """Score a place from real OpenStreetMap data via Overpass: wheelchair-
    accessible places, accessible toilets, health facilities, public
    transport stops and tactile paving within the radius.

    OSM coverage varies, so the breakdown (raw counts) is returned alongside
    the score and shown to the user — the score is an indicator, not a
    survey.
    """
    # Count-only queries per category: far less data to transfer than
    # downloading every matching element with its tags, and each count maps
    # directly to a score component.
    around = f"around:{radius_m},{lat},{lon}"
    query = f"""
    [out:json][timeout:20];
    nwr["wheelchair"="yes"]({around})->.wheelchair;
    nwr["amenity"="toilets"]["wheelchair"="yes"]({around})->.toilets;
    nwr["amenity"~"^(hospital|clinic|pharmacy)$"]({around})->.health;
    (node["highway"="bus_stop"]({around});
     nwr["public_transport"="station"]({around});)->.transport;
    nwr["tactile_paving"="yes"]({around})->.tactile;
    .wheelchair out count;
    .toilets out count;
    .health out count;
    .transport out count;
    .tactile out count;
    """
    elements = None
    last_error = None
    for url in OVERPASS_URLS:
        try:
            response = requests.post(url, data={"data": query},
                                     headers=HEADERS, timeout=25)
            response.raise_for_status()
            elements = response.json().get("elements", [])
            break
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
    if elements is None:
        raise ServiceError(
            "Accessibility data service unavailable. Try again shortly."
        ) from last_error

    totals = [int(el.get("tags", {}).get("total", 0))
              for el in elements if el.get("type") == "count"]
    if len(totals) != 5:
        raise ServiceError("Accessibility data service returned an "
                           "unexpected response. Try again shortly.")
    counts = dict(zip(
        ["wheelchair_places", "accessible_toilets", "health_facilities",
         "transport_stops", "tactile_paving"], totals))

    # Each component saturates, so one dense category cannot mask missing
    # basics. Weights sum to 100.
    def capped(value: int, cap: int, weight: float) -> float:
        return min(value, cap) / cap * weight

    breakdown = {
        "Wheelchair-accessible places": round(capped(counts["wheelchair_places"], 20, 35)),
        "Accessible toilets": round(capped(counts["accessible_toilets"], 5, 20)),
        "Health facilities nearby": round(capped(counts["health_facilities"], 5, 15)),
        "Public transport stops": round(capped(counts["transport_stops"], 10, 20)),
        "Tactile paving": round(capped(counts["tactile_paving"], 10, 10)),
    }
    score = int(sum(breakdown.values()))
    if score >= 70:
        level = "Highly Accessible"
    elif score >= 40:
        level = "Moderately Accessible"
    else:
        level = "Needs Improvement"
    return {"score": score, "level": level, "counts": counts,
            "breakdown": breakdown,
            "note": "Based on OpenStreetMap data within the selected radius. "
                    "Coverage varies by area, so treat this as an indicator."}
