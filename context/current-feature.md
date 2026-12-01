# Current Feature: weather-tool

## Status
In Progress

## Goals
Task 3.3 (`context/specs/weather-tool.md`), branch `feature/weather-tool`, ~2.0h. Depends on 3.1 (done), 1.2 (done, `Settings.tool_timeout_s`, default 10.0), D-2 (Open-Meteo, proposed) and D-5 (`httpx`, pinned `0.29.0` in `requirements.txt`).

A `get_weather` tool the model calls with a city name. It returns one readable line of current weather from Open-Meteo (no API key). Tests never touch the network.

### Deliverables
1. `src/assistant/tools/weather.py`
2. `tests/test_weather.py`

### Key Signatures
```python
SCHEMA = ToolSchema(                      # assistant.models.ToolSchema(name, description, parameters)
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

def make_get_weather(client: httpx.Client, *, timeout_s: float) -> ToolFunction: ...
# returned function: get_weather(city: str, units: str = "celsius") -> str
# ToolFunction = Callable[..., str]  (assistant.tools.registry)
```
Register in tests with `registry.register(SCHEMA, make_get_weather(client, timeout_s=10.0))` where `client = httpx.Client(transport=httpx.MockTransport(handler))`.

### Errors (from `assistant.errors`, `ToolError(message, *, tool_name=None)`)
| Situation | Raised | Message gist |
|---|---|---|
| Empty/over-long `city`, bad `units` | `InvalidArgumentsError` (registry schema check) | schema message |
| Geocoding returns no match | `ToolExecutionError` | `No location found for 'xyz'.` |
| HTTP 4xx/5xx | `ToolExecutionError` | `Weather service returned HTTP 503.` |
| `httpx.TimeoutException` | `ToolExecutionError` | `Weather service timed out after 10 s.` |
| other `httpx.HTTPError` | `ToolExecutionError` | `Could not reach the weather service.` |
| Invalid JSON / missing fields / wrong types | `ToolExecutionError` | `Weather service returned an unexpected response.` |

Surfaced to the model: the registry passes `ToolError` through (adds `tool_name`) and the agent loop (4.3) returns its text as the tool result.

### Test Scenarios (Definition of Done)
Use `httpx.MockTransport` handlers; the handler is the only transport.
1. Celsius success: request params correct (city name, units); output has city, country, temperature, humidity, wind, conditions.
2. `units="fahrenheit"` sends the fahrenheit parameter; output shows `°F`.
3. Unknown city (empty geocoding results) raises `ToolExecutionError` naming the city.
4. HTTP 500 on geocoding, and HTTP 500 on forecast, each raise `ToolExecutionError`.
5. Handler raising `httpx.ReadTimeout` raises `ToolExecutionError` mentioning the timeout.
6. Malformed JSON, and a response missing the temperature field, raise `ToolExecutionError`.
7. Unknown weather code renders as `weather code N`.
8. Through the registry: `city=""` and `units="kelvin"` rejected before any HTTP call (handler never called).
9. `"São Paulo"` and `"New York"` are URL-encoded by passing them as `params`, not formatted into the URL.

## Notes
- **Before coding**: confirm Open-Meteo endpoints, parameter names and response fields in the current docs (use `/research`). The field names in the spec are the intended shape, not verified.
- **Flow**: (1) geocoding search for the city, take the first result; (2) forecast endpoint for its latitude/longitude with current variables (temperature, relative humidity, wind speed, weather code) and the requested temperature unit.
- **Output**: one line, e.g. `Weather in Kochi, India: 29.4 °C, humidity 78%, wind 12.3 km/h, partly cloudy.`
- **Weather codes**: small WMO-code table (clear, mainly clear, partly cloudy, overcast, fog, drizzle, rain, snow, showers, thunderstorm). Unknown code becomes `weather code N`.
- **Timeouts**: every request uses `timeout=timeout_s` (from `Settings.tool_timeout_s`). Base URLs are module constants so tests can assert them.
- **Untrusted responses**: never trust the response shape. Missing keys or wrong types raise `ToolExecutionError`.
- **Logging**: `logger = logging.getLogger(__name__)`. Log tool name and latency, never full response bodies. No API key, so nothing to leak.
- **Client lifecycle**: the caller (CLI wiring, 5.2) creates one `httpx.Client` and closes it at exit. The tool does not create or close it.
- **Boundaries**: imports `assistant.errors`, `assistant.models`, `assistant.tools.registry` (for `ToolFunction` only) and `httpx`. Never `agent` or `llm`.
- **Standards**: type hints on all signatures, one-line docstrings, ruff line length 100, `mypy --strict` clean. No `print`. `httpx` is already pinned, so no dependency change.
- **Out of scope**: forecasts beyond current, caching, location disambiguation, live-network tests.
- **Deviations**: record any in the spec's Deviations table after implementation.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **project-scaffold** (task 0.1, 2026-11-30): `.venv`, pinned `requirements*.txt`, `pyproject.toml` (ruff, mypy strict, pytest), `.gitignore`, `.env.example`, empty `src/assistant` package and a smoke test. All four gates green (1 test passed). Deviations: ruff `extend-exclude` for hook scripts and spec docs (D-01); module docstring in `__init__.py` (D-02). Landed as `f27b37a` on `main`.
- **errors-hierarchy** (task 1.1, 2026-11-30): `src/assistant/errors.py` with `AssistantError` and `ToolError` (+ `UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError`), `LLMError` (+ `APIError`, `LLMTimeoutError`, `retryable`), `MaxIterationsError`, `ConfigError`; 24 tests in `tests/test_errors.py`. All four gates green (25 tests passed). No deviations. Open follow-ups: optional drift test listing every subclass (F-1); in task 6.3 read `e.retryable` from the instance, and handle a future `APIError` subclass that sets a class-level `retryable` (W-1). Merged as `673ba70`.
- **config-loading** (task 1.2, 2026-11-30): `src/assistant/config.py` with frozen `Settings` (`api_key` hidden from `repr`), `load_settings(env=..., require_api_key=...)` using `dotenv.load_dotenv(override=False)` when `env is None`, and `ConfigError` validation for missing/empty strings and non-integer/non-finite/out-of-range numbers; 16 tests in `tests/test_config.py`. All four gates green (41 tests passed). Deviations: whitespace-only `MODEL_NAME`/`LLM_API_KEY` treated as empty (D-01), non-finite timeouts rejected (D-02). Merged as `4400817`.
- **llm-interface-and-fake** (task 2.1, 2026-11-30): `src/assistant/models.py` (frozen `ToolSchema`, `ToolRequest`, `ToolResult`, `Message`, `LLMResponse`), `src/assistant/llm.py` (`LLMClient` protocol), `tests/fakes.py` (`FakeLLM`, `FakeCall`, builders), `tests/conftest.py`, and tests in `tests/test_models.py` and `tests/test_fake_llm.py`. Merged as `ac5b8af`.
- **tool-registry** (task 3.1, 2026-12-01): `src/assistant/tools/__init__.py` and `src/assistant/tools/registry.py` (`ToolRegistry` with `Draft202012Validator` schema validation, `ToolError` wrapping, and latency logging), plus `tests/test_registry.py` (30 tests). Merged as `4e76cf3`.
- **calculator-tool** (task 3.2, 2026-12-01): `src/assistant/tools/calculator.py` (AST-based arithmetic evaluator with `MAX_EXPRESSION_LENGTH=200`, `MAX_EXPONENT=100`, `SCHEMA`, `evaluate`, `calculate`) and `tests/test_calculator.py`. Merged as `b8b245d`.
