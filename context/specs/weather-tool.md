# Spec 3.3: Weather Tool

- **Task**: 3.3 `weather-tool` · Phase 3 Tools · ~2.0h · Roadmap: [`spec-roadmap.md`](spec-roadmap.md)
- **Depends on**: 3.1, 1.2 (timeout setting), decisions D-2 (weather source), D-5 (HTTP client)
- **Branch**: `feature/weather-tool`

## Goal
A `get_weather` tool that returns the current weather for a city using a free weather API, with a timeout and clear errors. Tests never touch the network.

## Deliverables
1. `src/assistant/tools/weather.py`
2. `tests/test_weather.py`

## Key Signatures
```python
SCHEMA = ToolSchema(
    name="get_weather",
    description="Get the current weather for a city. Returns temperature, humidity, wind and conditions.",
    parameters={
        "type": "object",
        "properties": {
            "city": {"type": "string", "minLength": 1, "maxLength": 100,
                     "description": "City name, e.g. 'Kochi' or 'Paris'."},
            "units": {"type": "string", "enum": ["celsius", "fahrenheit"],
                      "description": "Temperature unit. Defaults to celsius."},
        },
        "required": ["city"],
        "additionalProperties": False,
    },
)

def make_get_weather(client: httpx.Client, *, timeout_s: float) -> ToolFunction:
    """Return the tool function bound to an HTTP client (injectable for tests)."""

# the returned function has the signature:
#   get_weather(city: str, units: str = "celsius") -> str
```

## Behavior / Design Notes
- **Decision D-2 (proposed): Open-Meteo.** No API key. Two calls: (1) geocoding search for the city name, take the first result; (2) forecast endpoint for that latitude/longitude with the *current* variables (temperature, relative humidity, wind speed, weather code) and the requested temperature unit. **Before coding, confirm endpoints, parameter names and response fields in the current Open-Meteo documentation** (use `/research`); the field names below are the intended shape, not verified.
- Output is one readable line, e.g. `Weather in Kochi, India: 29.4 °C, humidity 78%, wind 12.3 km/h, partly cloudy.`
- Map the weather code to words with a small WMO-code table (clear, mainly clear, partly cloudy, overcast, fog, drizzle, rain, snow, showers, thunderstorm). Unknown codes become `weather code N`.
- Every request uses `timeout=timeout_s` (from `Settings.tool_timeout_s`). Pass the API's base URLs as module constants so tests can assert them.
- The tool **never trusts** the response shape: missing keys or wrong types raise `ToolExecutionError`.
- No API key means nothing to leak. Do not log full response bodies.
- A real `httpx.Client` is created once by the caller (CLI wiring, 5.2) and closed at exit.

## Errors
| Situation | Raised | Message gist |
|---|---|---|
| Empty or over-long `city`, bad `units` | `InvalidArgumentsError` (by the registry's schema check) | schema message |
| Geocoding returns no match | `ToolExecutionError` | `No location found for 'xyz'.` |
| HTTP status 4xx/5xx | `ToolExecutionError` | `Weather service returned HTTP 503.` |
| `httpx.TimeoutException` | `ToolExecutionError` | `Weather service timed out after 10 s.` |
| `httpx.HTTPError` (connection etc.) | `ToolExecutionError` | `Could not reach the weather service.` |
| Invalid JSON or missing fields | `ToolExecutionError` | `Weather service returned an unexpected response.` |

## Test Scenarios (Definition of Done)
Use `httpx.MockTransport` handlers; assert no real network (the handler is the only transport).
1. Success in celsius: request parameters are correct (city name, units) and the output line contains the city, country, temperature, humidity, wind and conditions.
2. `units="fahrenheit"` sends the fahrenheit parameter and the output shows `°F`.
3. Unknown city (empty geocoding results) raises `ToolExecutionError` with the city name in the message.
4. HTTP 500 on geocoding and HTTP 500 on forecast each raise `ToolExecutionError`.
5. A handler raising `httpx.ReadTimeout` raises `ToolExecutionError` mentioning the timeout.
6. Malformed JSON and a response missing the temperature field raise `ToolExecutionError`.
7. Unknown weather code renders as `weather code N`.
8. Through the registry: `city=""` and `units="kelvin"` are rejected before any HTTP call (assert the mock handler was never called).
9. City names with special characters (`"São Paulo"`, `"New York"`) are URL-encoded by passing them as `params`, not string-formatted into the URL.

## Out of Scope
Forecasts beyond "current", caching, location disambiguation (country filters), live-network tests.

## Deviations (fill in after implementation)
| ID | Spec said | What was done | Why |
|---|---|---|---|
| D-01 | Confirm the forecast `current` field names in the docs | Used `temperature_2m`, `relative_humidity_2m`, `wind_speed_10m`, `weather_code` as the keys inside `current`. The docs page lists these variable names but shows no `current` JSON example, so the key names are **not verified against a live response**. | Docs only show an hourly example. Confirm with one manual live call before 5.3. |
| D-02 | Geocoding "no match" shape | Treats a missing `results` key and an empty list identically as "No location found". | The docs do not say which one Open-Meteo returns. |
| D-03 | Wind unit | Output always says `km/h` (the documented default) and no `wind_speed_unit` is sent. | Keeps the request minimal. |
| D-04 | `units` validated only by the registry | `get_weather` also raises `InvalidArgumentsError` when called directly with a bad `units` (any non-string or unknown value) or a blank, non-string or unencodable `city`. | Defence in depth; the function is public. |
| D-05 | "Never trusts the response shape: missing keys or wrong types" | Also rejects NaN/Infinity, ints too large for a float, and out-of-range values (lat ±90, lon ±180, humidity 0-100, wind 0-500 km/h, temperature ±200, weather code 0-999). Server-supplied name and country are stripped and clipped to 100 chars; an empty name is rejected. Deeply nested JSON (`RecursionError`) and `httpx.InvalidURL` map to `ToolExecutionError`. | Code review of 3.3 (W1, W2, S2, S3): `json` accepts NaN/Infinity and huge ints, which otherwise leak `OverflowError` or print `nan °C`. |
| D-06 | `city` passed as given | `city` is stripped before the geocoding request. | Whitespace-only or padded input should not hit the API. |
