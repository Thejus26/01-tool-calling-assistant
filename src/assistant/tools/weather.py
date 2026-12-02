"""Current-weather tool backed by Open-Meteo (no API key): geocode a city, then fetch conditions."""

import logging
import math
from typing import Any, TypeGuard

import httpx

from assistant.errors import InvalidArgumentsError, ToolExecutionError
from assistant.models import ToolSchema
from assistant.tools._text import clean_text
from assistant.tools.registry import ToolFunction

logger = logging.getLogger(__name__)

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

MAX_LABEL_CHARS = 100
MAX_TEMPERATURE = 200  # sanity bound, in either unit
MAX_WIND_KMH = 500

_UNEXPECTED = "Weather service returned an unexpected response."
_UNIT_SYMBOLS = {"celsius": "°C", "fahrenheit": "°F"}

# WMO weather interpretation codes, as listed in the Open-Meteo forecast docs.
WEATHER_CODES: dict[int, str] = {
    0: "clear sky",
    1: "mainly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "depositing rime fog",
    51: "light drizzle",
    53: "moderate drizzle",
    55: "dense drizzle",
    56: "light freezing drizzle",
    57: "dense freezing drizzle",
    61: "slight rain",
    63: "moderate rain",
    65: "heavy rain",
    66: "light freezing rain",
    67: "heavy freezing rain",
    71: "slight snowfall",
    73: "moderate snowfall",
    75: "heavy snowfall",
    77: "snow grains",
    80: "slight rain showers",
    81: "moderate rain showers",
    82: "violent rain showers",
    85: "slight snow showers",
    86: "heavy snow showers",
    95: "thunderstorm",
    96: "thunderstorm with slight hail",
    97: "heavy thunderstorm",
    99: "thunderstorm with heavy hail",
}

SCHEMA = ToolSchema(
    name="get_weather",
    description=(
        "Get the current weather for a city. Returns temperature, humidity, wind and conditions."
    ),
    parameters={
        "type": "object",
        "properties": {
            "city": {
                "type": "string",
                "minLength": 1,
                "maxLength": 100,
                "description": "City name, e.g. 'Kochi' or 'Paris'.",
            },
            "units": {
                "type": "string",
                "enum": ["celsius", "fahrenheit"],
                "description": "Temperature unit. Defaults to celsius.",
            },
        },
        "required": ["city"],
        "additionalProperties": False,
    },
)


def _is_number(
    value: object, *, low: float = -math.inf, high: float = math.inf
) -> TypeGuard[int | float]:
    """Return True for finite real numbers within [low, high] (bool and NaN/inf excluded)."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    try:
        if not math.isfinite(value):
            return False
    except OverflowError:  # an int too large for a float
        return False
    return low <= value <= high


def _clip(text: str) -> str:
    """Clean and cap server-supplied text before it reaches the model's context.

    Control and invisible characters are removed (the same rule as `web_search`), so a place
    name cannot carry a newline, bidi controls or hidden text.
    """
    return clean_text(text, MAX_LABEL_CHARS)


def _validate_city(city: object) -> str:
    """Return the stripped city name or raise InvalidArgumentsError."""
    if not isinstance(city, str) or not city.strip():
        raise InvalidArgumentsError("city must be a non-empty string.")
    try:
        city.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise InvalidArgumentsError("city contains invalid characters.") from exc
    return city.strip()


def _fetch_json(
    client: httpx.Client, url: str, params: dict[str, str | int | float], timeout_s: float
) -> dict[str, Any]:
    """GET `url` and return the decoded JSON object, mapping every failure to ToolExecutionError."""
    try:
        # A float timeout applies to each phase (connect/read/write/pool), not as a total deadline.
        response = client.get(url, params=params, timeout=timeout_s)
    except httpx.TimeoutException as exc:
        raise ToolExecutionError(f"Weather service timed out after {timeout_s:g} s.") from exc
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise ToolExecutionError("Could not reach the weather service.") from exc

    logger.debug("get_weather upstream=%s status=%d", response.url.host, response.status_code)
    if not response.is_success:
        raise ToolExecutionError(f"Weather service returned HTTP {response.status_code}.")
    try:
        body = response.json()
    except (ValueError, RecursionError) as exc:
        raise ToolExecutionError(_UNEXPECTED) from exc
    if not isinstance(body, dict):
        raise ToolExecutionError(_UNEXPECTED)
    return body


def _geocode(client: httpx.Client, city: str, timeout_s: float) -> tuple[str, float, float]:
    """Resolve `city` to (display name, latitude, longitude) using the first match."""
    body = _fetch_json(
        client,
        GEOCODING_URL,
        {"name": city, "count": 1, "language": "en", "format": "json"},
        timeout_s,
    )
    results = body.get("results")
    if results is None or results == []:
        raise ToolExecutionError(f"No location found for '{city}'.")
    if not isinstance(results, list) or not isinstance(results[0], dict):
        raise ToolExecutionError(_UNEXPECTED)

    place = results[0]
    name, latitude, longitude = place.get("name"), place.get("latitude"), place.get("longitude")
    if not isinstance(name, str) or not name.strip():
        raise ToolExecutionError(_UNEXPECTED)
    if not _is_number(latitude, low=-90, high=90) or not _is_number(longitude, low=-180, high=180):
        raise ToolExecutionError(_UNEXPECTED)
    country = place.get("country")
    label = _clip(name)
    if not label:  # the name held only control or invisible characters
        raise ToolExecutionError(_UNEXPECTED)
    country_label = _clip(country) if isinstance(country, str) else ""
    if country_label:
        label = f"{label}, {country_label}"
    return label, float(latitude), float(longitude)


def make_get_weather(client: httpx.Client, *, timeout_s: float) -> ToolFunction:
    """Return the `get_weather` tool function bound to an injectable HTTP client."""

    def get_weather(city: str, units: str = "celsius") -> str:
        """Return one line describing the current weather in `city`."""
        if not isinstance(units, str) or units not in _UNIT_SYMBOLS:
            raise InvalidArgumentsError(f"units must be one of {sorted(_UNIT_SYMBOLS)}.")
        clean_city = _validate_city(city)

        label, latitude, longitude = _geocode(client, clean_city, timeout_s)
        body = _fetch_json(
            client,
            FORECAST_URL,
            {
                "latitude": latitude,
                "longitude": longitude,
                "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
                "temperature_unit": units,
            },
            timeout_s,
        )

        current = body.get("current")
        if not isinstance(current, dict):
            raise ToolExecutionError(_UNEXPECTED)
        temperature = current.get("temperature_2m")
        humidity = current.get("relative_humidity_2m")
        wind = current.get("wind_speed_10m")
        code = current.get("weather_code")
        if not (
            _is_number(temperature, low=-MAX_TEMPERATURE, high=MAX_TEMPERATURE)
            and _is_number(humidity, low=0, high=100)
            and _is_number(wind, low=0, high=MAX_WIND_KMH)
        ):
            raise ToolExecutionError(_UNEXPECTED)
        if not isinstance(code, int) or isinstance(code, bool) or not 0 <= code <= 999:
            raise ToolExecutionError(_UNEXPECTED)

        conditions = WEATHER_CODES.get(code, f"weather code {code}")
        return (
            f"Weather in {label}: {temperature:.1f} {_UNIT_SYMBOLS[units]}, "
            f"humidity {humidity:.0f}%, wind {wind:.1f} km/h, {conditions}."
        )

    return get_weather
