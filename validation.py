"""Server-side validation. HTML form attributes are a convenience, never
the only check."""
from __future__ import annotations

from datetime import date, datetime

VEHICLES = {"Bike", "Car", "Delivery Van", "Truck"}
PRIORITIES = {"Normal", "High", "Urgent"}
PREFERENCES = {"Balanced Recommendation", "Shortest Distance",
               "Fastest Delivery", "Safer Route"}
USER_TYPES = {"Wheelchair User", "Elderly", "Visually Impaired",
              "General Public", "Caregiver"}
RADII_M = {500, 1000, 2000, 5000}


class ValidationError(Exception):
    pass


def _required(form, field: str, label: str) -> str:
    value = (form.get(field) or "").strip()
    if not value:
        raise ValidationError(f"Please enter {label}.")
    if len(value) > 200:
        raise ValidationError(f"{label.capitalize()} is too long.")
    return value


def validate_route_form(form) -> dict:
    start = _required(form, "start_location", "the starting location")
    destination = _required(form, "destination", "the destination")
    goods = _required(form, "goods_type", "the goods type")

    raw_weight = _required(form, "package_weight", "the package weight")
    try:
        weight = float(raw_weight)
    except ValueError:
        raise ValidationError("Package weight must be a number.") from None
    if not 0 < weight <= 10000:
        raise ValidationError("Package weight must be between 0 and 10,000 kg.")

    vehicle = _required(form, "vehicle_type", "the vehicle type")
    if vehicle not in VEHICLES:
        raise ValidationError("Please choose a valid vehicle type.")

    raw_date = _required(form, "delivery_date", "the delivery date")
    try:
        delivery_date = datetime.strptime(raw_date, "%Y-%m-%d").date()
    except ValueError:
        raise ValidationError("Delivery date is not a valid date.") from None
    if delivery_date < date.today():
        raise ValidationError("Delivery date cannot be in the past.")

    preferred_time = (form.get("preferred_time") or "").strip() or None
    if preferred_time:
        try:
            datetime.strptime(preferred_time, "%H:%M")
        except ValueError:
            raise ValidationError("Preferred time is not a valid time.") from None

    priority = (form.get("priority") or "Normal").strip()
    if priority not in PRIORITIES:
        raise ValidationError("Please choose a valid priority.")
    preference = (form.get("route_preference") or "Balanced Recommendation").strip()
    if preference not in PREFERENCES:
        raise ValidationError("Please choose a valid route preference.")

    return {
        "start_location": start, "destination": destination,
        "goods_type": goods, "package_weight": weight,
        "vehicle_type": vehicle, "delivery_date": delivery_date,
        "preferred_time": preferred_time, "priority": priority,
        "route_preference": preference,
    }


def validate_accessibility_form(form) -> dict:
    location = _required(form, "location", "a location")
    user_type = (form.get("user_type") or "General Public").strip()
    if user_type not in USER_TYPES:
        raise ValidationError("Please choose a valid user type.")
    try:
        radius = int(form.get("radius_m") or 1000)
    except (TypeError, ValueError):
        raise ValidationError("Please choose a valid search radius.") from None
    if radius not in RADII_M:
        raise ValidationError("Please choose a valid search radius.")
    return {"location": location, "user_type": user_type, "radius_m": radius}
