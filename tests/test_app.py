"""Tests run fully offline: external services are mocked.
Run with:  python -m unittest discover -s tests -v
"""
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as app_module
import risk
from validation import ValidationError, validate_route_form


class RiskLogicTests(unittest.TestCase):
    def test_traffic_uses_medium_vocabulary(self):
        # Regression: "Moderate" used to fall through to the Low value.
        self.assertEqual(risk.traffic_risk("13:00", "Normal"), "Medium")
        self.assertEqual(risk.traffic_risk("08:30", "Normal"), "High")
        self.assertEqual(risk.traffic_risk("02:00", "Normal"), "Low")

    def test_score_scale(self):
        low, _ = risk.calculate_risk_score("Low", "Low", "Low", "Low", "Normal")
        high, level = risk.calculate_risk_score("High", "High", "High", "High", "Urgent")
        self.assertEqual(low, 20)
        self.assertEqual(high, 80)
        self.assertEqual(level, "High")

    def test_vehicle_overload(self):
        self.assertEqual(risk.vehicle_risk("Bike", 25), "High")
        self.assertEqual(risk.vehicle_risk("Truck", 100), "Low")

    def test_road_risk_varies_per_route(self):
        fast = risk.road_risk(50, 3600)        # 50 km in 1h
        slow = risk.road_risk(400, 16 * 3600)  # 400 km at 25 km/h
        self.assertEqual(fast, "Low")
        self.assertIn(slow, ("Medium", "High"))


class ValidationTests(unittest.TestCase):
    def base_form(self):
        return {
            "start_location": "Salem", "destination": "Chennai",
            "goods_type": "Electronics", "package_weight": "10",
            "vehicle_type": "Car",
            "delivery_date": (date.today() + timedelta(days=1)).isoformat(),
            "preferred_time": "09:00", "priority": "Normal",
            "route_preference": "Balanced Recommendation",
        }

    def test_valid_form(self):
        data = validate_route_form(self.base_form())
        self.assertEqual(data["package_weight"], 10.0)

    def test_negative_weight_rejected(self):
        form = self.base_form(); form["package_weight"] = "-5"
        with self.assertRaises(ValidationError):
            validate_route_form(form)

    def test_past_date_rejected(self):
        form = self.base_form()
        form["delivery_date"] = (date.today() - timedelta(days=1)).isoformat()
        with self.assertRaises(ValidationError):
            validate_route_form(form)

    def test_bad_vehicle_rejected(self):
        form = self.base_form(); form["vehicle_type"] = "Spaceship"
        with self.assertRaises(ValidationError):
            validate_route_form(form)


FAKE_PLACES = {
    "Salem": {"lat": 11.66, "lon": 78.15, "display_name": "Salem, Tamil Nadu"},
    "Chennai": {"lat": 13.08, "lon": 80.27, "display_name": "Chennai, Tamil Nadu"},
}
FAKE_ROUTES = [
    {"id": 1, "name": "Primary Route", "distance": 340.0, "time": "6h 30m",
     "duration_seconds": 23400, "geometry": {"type": "LineString",
     "coordinates": [[78.15, 11.66], [80.27, 13.08]]}},
    {"id": 2, "name": "Alternative Route 1", "distance": 360.0, "time": "7h 0m",
     "duration_seconds": 25200, "geometry": None},
]
FAKE_WEATHER = {"label": "Light rain", "risk": "Medium", "note": "test",
                "precipitation_mm": 3.0, "precipitation_probability": 70,
                "wind_kmh": 20.0}


class WebTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        flask_app = app_module.create_app({
            "TESTING": True,
            "DATABASE_PATH": str(Path(self.tmp.name) / "test.db"),
            "SECRET_KEY": "test",
        })
        self.client = flask_app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def csrf(self):
        with self.client.session_transaction() as sess:
            sess["csrf_token"] = "test-token"
        return "test-token"

    def test_pages_load(self):
        for path in ["/", "/route-analysis", "/accessibility", "/analytics"]:
            self.assertEqual(self.client.get(path).status_code, 200, path)
        self.assertEqual(self.client.get("/api/health").json["status"], "ok")
        self.assertEqual(self.client.get("/nope").status_code, 404)

    def test_post_without_csrf_rejected(self):
        response = self.client.post("/analyze-route", data={})
        self.assertEqual(response.status_code, 400)

    def test_route_analysis_flow(self):
        with patch.object(app_module.services, "geocode_location",
                          side_effect=lambda name: FAKE_PLACES[name]), \
             patch.object(app_module.services, "get_routes",
                          return_value=[dict(r) for r in FAKE_ROUTES]), \
             patch.object(app_module.services, "get_weather",
                          return_value=dict(FAKE_WEATHER)):
            response = self.client.post("/analyze-route", data={
                "csrf_token": self.csrf(),
                "start_location": "Salem", "destination": "Chennai",
                "goods_type": "Electronics", "package_weight": "10",
                "vehicle_type": "Car",
                "delivery_date": (date.today() + timedelta(days=1)).isoformat(),
                "preferred_time": "09:00", "priority": "Normal",
                "route_preference": "Safer Route",
            })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Recommended route", response.data)
        self.assertIn(b"Light rain", response.data)
        # Analytics now reflects the saved analysis.
        analytics = self.client.get("/analytics")
        self.assertIn(b"Salem", analytics.data)

    def test_unknown_place_is_friendly_error(self):
        with patch.object(app_module.services, "geocode_location",
                          return_value=None):
            response = self.client.post("/analyze-route", data={
                "csrf_token": self.csrf(),
                "start_location": "Nowhere", "destination": "Chennai",
                "goods_type": "Electronics", "package_weight": "10",
                "vehicle_type": "Car",
                "delivery_date": (date.today() + timedelta(days=1)).isoformat(),
            })
        self.assertEqual(response.status_code, 503)
        self.assertIn(b"Could not find", response.data)

    def test_accessibility_flow(self):
        fake = {"score": 55, "level": "Moderately Accessible",
                "counts": {"wheelchair_places": 8, "accessible_toilets": 1,
                           "health_facilities": 2, "transport_stops": 4,
                           "tactile_paving": 0},
                "breakdown": {"Wheelchair-accessible places": 14},
                "note": "test note"}
        with patch.object(app_module.services, "geocode_location",
                          return_value=FAKE_PLACES["Chennai"]), \
             patch.object(app_module.services, "get_accessibility",
                          return_value=fake):
            response = self.client.post("/analyze-accessibility", data={
                "csrf_token": self.csrf(), "location": "Chennai",
                "user_type": "Wheelchair User", "radius_m": "1000",
            })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Moderately Accessible", response.data)


if __name__ == "__main__":
    unittest.main()
