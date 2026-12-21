"""Zero-token live weather resolver backed by Open-Meteo (Module 18)."""

from __future__ import annotations

import re

import httpx

_WEATHER_INTENT_RE = re.compile(
    r"^\s*(?:(?:what(?:'s|\s+is)\s+(?:the\s+)?)?(?:weather|temperature|forecast)"
    r"(?:\s+(?:like\s+)?(?:outside|today|right\s+now|now))?"
    r"(?:\s+(?:in|at|for)\s+([A-Za-z][A-Za-z\s.'-]{1,40}))?"
    r"|(?:how\s+(?:hot|cold|warm|chilly|humid)\s+is\s+it(?:\s+outside)?(?:\s+in\s+([A-Za-z][A-Za-z\s.'-]{1,40}))?)"
    r"|(?:is\s+it\s+(?:raining|snowing|cold|warm|hot)\s+(?:outside|today)(?:\s+in\s+([A-Za-z][A-Za-z\s.'-]{1,40}))?))"
    r"\s*[?!.,]*\s*$",
    re.IGNORECASE,
)

_COMPLEX_WEATHER_SKIP_RE = re.compile(
    r"\b(?:wear|pack|jacket|umbrella|drive|road|commute|next\s+week|weekend|saturday|sunday|compare)\b",
    re.IGNORECASE,
)

_TRAILING_TIME_RE = re.compile(
    r"\s+\b(?:right\s+now|today|tonight|tomorrow|currently|outside|now|please)\b.*$",
    re.IGNORECASE,
)

_WMO_DESCRIPTIONS: dict[int, str] = {
    0: "clear skies",
    1: "mainly clear skies",
    2: "partly cloudy skies",
    3: "overcast skies",
    45: "fog",
    48: "icy fog",
    51: "light drizzle",
    53: "moderate drizzle",
    55: "dense drizzle",
    61: "light rain",
    63: "moderate rain",
    65: "heavy rain",
    71: "light snow",
    73: "moderate snow",
    75: "heavy snow",
    77: "snow grains",
    80: "light rain showers",
    81: "rain showers",
    82: "heavy rain showers",
    85: "light snow showers",
    86: "heavy snow showers",
    95: "thunderstorms",
}


def try_fetch_local_weather(
    user_text: str,
    *,
    default_city: str = "Waterloo, Ontario",
    default_lat: float = 43.4643,
    default_lon: float = -80.5204,
    default_country: str = "CA",
    transport: httpx.BaseTransport | None = None,
) -> str | None:
    """Resolve standard current weather queries via Open-Meteo with zero LLM tokens."""
    cleaned = re.sub(r"\s+", " ", (user_text or "").strip())
    if not cleaned or _COMPLEX_WEATHER_SKIP_RE.search(cleaned):
        return None

    match = _WEATHER_INTENT_RE.match(cleaned)
    if match is None:
        return None

    raw_city = next((g for g in match.groups() if g), "")
    city_query = _TRAILING_TIME_RE.sub("", raw_city).strip()
    prefer_fahrenheit = "fahrenheit" in cleaned.lower()

    try:
        with httpx.Client(timeout=3.5, transport=transport) as client:
            label = default_city
            lat = default_lat
            lon = default_lon
            country = default_country.upper()

            if city_query:
                geo = client.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={"name": city_query, "count": 5, "language": "en", "format": "json"},
                )
                if geo.status_code != 200:
                    return None
                results = geo.json().get("results") or []
                if not results:
                    return None

                def _rank(item: dict) -> tuple[int, int, float]:
                    c_match = 1 if str(item.get("country_code", "")).upper() == country else 0
                    exact = 1 if str(item.get("name", "")).lower() == city_query.lower() else 0
                    pop = float(item.get("population") or 0.0)
                    return (c_match, exact, pop)

                best = max(results, key=_rank)
                lat = float(best["latitude"])
                lon = float(best["longitude"])
                country = str(best.get("country_code") or country).upper()
                region = best.get("admin1") or best.get("country") or ""
                label = f"{best['name']}, {region}".strip(", ")

            use_f = prefer_fahrenheit or country == "US"
            params: dict[str, str | float | int] = {
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min",
                "timezone": "auto",
                "forecast_days": 1,
            }
            if use_f:
                params["temperature_unit"] = "fahrenheit"
                params["wind_speed_unit"] = "mph"

            wx = client.get("https://api.open-meteo.com/v1/forecast", params=params)
            if wx.status_code != 200:
                return None
            payload = wx.json()
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return None

    cur = payload.get("current") or {}
    if not isinstance(cur.get("temperature_2m"), (int, float)):
        return None

    unit_sym = "°F" if use_f else "°C"
    wind_unit = "mph" if use_f else "km/h"
    temp = round(float(cur["temperature_2m"]))
    feels = round(float(cur.get("apparent_temperature", cur["temperature_2m"])))
    cond = _WMO_DESCRIPTIONS.get(int(cur.get("weather_code") or 0), "mixed conditions")
    wind = round(float(cur.get("wind_speed_10m") or 0))

    daily = payload.get("daily") or {}
    hi_list = daily.get("temperature_2m_max") or []
    lo_list = daily.get("temperature_2m_min") or []
    range_text = ""
    if hi_list and lo_list and isinstance(hi_list[0], (int, float)) and isinstance(lo_list[0], (int, float)):
        range_text = f" (high {round(float(hi_list[0]))}{unit_sym}, low {round(float(lo_list[0]))}{unit_sym})"

    return (
        f"It's currently {temp}{unit_sym} with {cond} in {label}, "
        f"feeling like {feels}{unit_sym} with {wind} {wind_unit} wind{range_text}."
    )
