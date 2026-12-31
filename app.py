"""Smart Logistics AI — reworked.

Flask application factory: importing this module has no side effects (no
database creation, no model loading), debug mode comes from the environment,
and all paths are resolved relative to the project, not the cwd.
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

from flask import (Flask, abort, jsonify, render_template, request, session)

import database
import services
from ml_model import predict_ml_risk
from risk import (calculate_risk_score, road_risk, traffic_risk,
                  vehicle_risk)
from validation import (ValidationError, validate_accessibility_form,
                        validate_route_form)

BASE_DIR = Path(__file__).resolve().parent


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", secrets.token_hex(32)),
        DATABASE_PATH=str(database.DEFAULT_DB_PATH),
        MAX_CONTENT_LENGTH=64 * 1024,
    )
    if config:
        app.config.update(config)

    database.initialize_database(app.config["DATABASE_PATH"])

    # Vercel rewrites pass the original path as ?__path=/...; restore it.
    from urllib.parse import parse_qsl, urlencode
    _inner = app.wsgi_app
    def _restore_path(environ, start_response):
        qs = parse_qsl(environ.get("QUERY_STRING", ""), keep_blank_values=True)
        paths = [v for k, v in qs if k == "__path"]
        if paths:
            environ["PATH_INFO"] = paths[0] or "/"
            environ["QUERY_STRING"] = urlencode(
                [(k, v) for k, v in qs if k != "__path"])
        elif environ.get("PATH_INFO", "").endswith((".py", "/api/index")):
            environ["PATH_INFO"] = "/"
        return _inner(environ, start_response)
    app.wsgi_app = _restore_path

    @app.before_request
    def csrf_protect():
        if request.method == "POST":
            token = session.get("csrf_token")
            if not token or not secrets.compare_digest(
                    token, request.form.get("csrf_token", "")):
                abort(400, "Invalid or missing form token. Reload the page and try again.")

    @app.context_processor
    def inject_csrf():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(16)
        return {"csrf_token": session["csrf_token"]}

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    # ------------------------------------------------------------- pages
    @app.route("/")
    def home():
        return render_template("index.html")

    @app.route("/route-analysis")
    def route_analysis():
        return render_template("route_analysis.html", form={}, error=None)

    @app.route("/accessibility")
    def accessibility():
        return render_template("accessibility.html", form={}, error=None)

    @app.route("/analytics")
    def analytics():
        summary = database.analytics_summary(app.config["DATABASE_PATH"])
        return render_template("analytics.html", **summary)

    @app.route("/api/health")
    def health():
        return jsonify(status="ok")

    # ---------------------------------------------------------- analysis
    @app.route("/analyze-route", methods=["POST"])
    def analyze_route():
        try:
            data = validate_route_form(request.form)
        except ValidationError as exc:
            return render_template("route_analysis.html", form=request.form,
                                   error=str(exc)), 400
        try:
            start = services.geocode_location(data["start_location"])
            if not start:
                raise services.ServiceError(
                    f"Could not find the starting location: {data['start_location']}")
            end = services.geocode_location(data["destination"])
            if not end:
                raise services.ServiceError(
                    f"Could not find the destination: {data['destination']}")
            routes = services.get_routes(start, end)
            weather = services.get_weather(end["lat"], end["lon"],
                                           data["delivery_date"])
        except services.ServiceError as exc:
            return render_template("route_analysis.html", form=request.form,
                                   error=str(exc)), 503

        traffic = traffic_risk(data["preferred_time"], data["priority"])
        vehicle = vehicle_risk(data["vehicle_type"], data["package_weight"])

        # Risk is computed per route from that route's own distance/speed,
        # so alternatives genuinely differ.
        for route in routes:
            route_road = road_risk(route["distance"], route["duration_seconds"])
            score, level = calculate_risk_score(
                traffic, weather["risk"], route_road, vehicle, data["priority"])
            route["road_risk"] = route_road
            route["risk"] = score
            route["risk_level"] = level

        primary = routes[0]
        overall_risk, risk_level = primary["risk"], primary["risk_level"]
        ml = predict_ml_risk(primary["distance"], traffic, weather["risk"],
                             primary["road_risk"], vehicle,
                             data["package_weight"], data["priority"])

        recommended, recommendation = recommend(routes, data["route_preference"])
        result = {
            **data,
            "delivery_date": data["delivery_date"].isoformat(),
            "distance": primary["distance"],
            "travel_time": primary["time"],
            "geometry": primary["geometry"],
            "start_coordinates": [start["lat"], start["lon"]],
            "destination_coordinates": [end["lat"], end["lon"]],
            "start_display_name": start["display_name"],
            "destination_display_name": end["display_name"],
            "traffic": traffic,
            "weather": weather["label"],
            "weather_risk": weather["risk"],
            "weather_note": weather["note"],
            "precipitation_mm": weather["precipitation_mm"],
            "precipitation_probability": weather["precipitation_probability"],
            "wind_kmh": weather["wind_kmh"],
            "road_risk": primary["road_risk"],
            "vehicle_risk": vehicle,
            "overall_risk": overall_risk,
            "risk_level": risk_level,
            "ml_risk_score": ml[0] if ml else None,
            "ml_risk_level": ml[1] if ml else None,
            "route_options": routes,
            "recommended_route": recommended,
            "recommendation": recommendation,
            "traffic_note": "Traffic is a time-of-day estimate, not live traffic data.",
        }
        database.save_route_analysis(result, app.config["DATABASE_PATH"])
        return render_template("results.html", result=result)

    @app.route("/analyze-accessibility", methods=["POST"])
    def analyze_accessibility():
        try:
            data = validate_accessibility_form(request.form)
        except ValidationError as exc:
            return render_template("accessibility.html", form=request.form,
                                   error=str(exc)), 400
        try:
            place = services.geocode_location(data["location"])
            if not place:
                raise services.ServiceError(
                    f"Could not find the location: {data['location']}")
            access = services.get_accessibility(place["lat"], place["lon"],
                                                data["radius_m"])
        except services.ServiceError as exc:
            return render_template("accessibility.html", form=request.form,
                                   error=str(exc)), 503
        result = {**data, **access,
                  "display_name": place["display_name"],
                  "coordinates": [place["lat"], place["lon"]]}
        database.save_accessibility_analysis(result, app.config["DATABASE_PATH"])
        return render_template("accessibility_result.html", result=result)

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("error.html", code=404,
                               message="That page does not exist."), 404

    return app


def recommend(routes: list[dict], preference: str) -> tuple[dict, str]:
    if preference == "Shortest Distance":
        return (min(routes, key=lambda r: r["distance"]),
                "Shortest road distance, as requested.")
    if preference == "Fastest Delivery":
        return (min(routes, key=lambda r: r["duration_seconds"]),
                "Fastest travel time, as requested.")
    if preference == "Safer Route":
        return (min(routes, key=lambda r: (r["risk"], r["duration_seconds"])),
                "Lowest calculated risk score; travel time breaks ties.")

    def normalised(value, low, high):
        return 0 if high == low else (value - low) / (high - low)

    distances = [r["distance"] for r in routes]
    durations = [r["duration_seconds"] for r in routes]

    def balanced(route):
        return (
            normalised(route["distance"], min(distances), max(distances)) * 0.30
            + normalised(route["duration_seconds"], min(durations), max(durations)) * 0.30
            + (route["risk"] / 100) * 0.40
        )

    return (min(routes, key=balanced),
            "Balanced across distance (30%), travel time (30%) and risk (40%).")


if __name__ == "__main__":
    create_app().run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG", "0") == "1",
    )
