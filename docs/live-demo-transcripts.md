# End-to-End Live Demo Transcripts

Run date: 2026-12-02 · Task 5.3 · Provider: Groq (`https://api.groq.com/openai/v1/chat/completions`) · Model: `openai/gpt-oss-120b`

**Result:** roadmap decision D-1 is now confirmed by live calls. `openai/gpt-oss-120b` supports tool calling through Groq's OpenAI-compatible endpoint, including a chained weather-then-calculator turn. Questions 1 to 3 gave correct answers (judged against that run's tool output), and Question 4's error path was exercised on a second, forcing run.

How the transcripts were captured:
- Command: `.\.venv\Scripts\python.exe -m assistant -v "<question>"`.
- Two sessions. **Question 1 and Question 4 Run A** come from the first session (09:27 to 09:28), where `MODEL_NAME` was overridden in the environment because `.env` still held the wrong value (surprise 1). **Question 2, Question 3 and Question 4 Run B** are plain runs from the second session (09:34) after the `.env` fix, with no overrides.
- stdout and stderr were redirected to separate files.
- The stderr blocks are **excerpts**: only the `assistant.*` and `httpx` lines are kept. The `httpcore` DEBUG noise was dropped.
- Nothing else was edited, except that a few characters (`°`, `’`) that the redirected capture stored as cp1252 bytes were re-typed as the same characters. The API key never appears in the log lines (they carry URLs and latencies only), and the file was checked for it before committing.
- Tool arguments and results are not logged by the code today (see surprise 5), so arguments are shown only where a request URL proves them.

## Surprises & Notes (for the README)

Each item gives the cause and what happened to it.

1. **A wrong `MODEL_NAME` fails cleanly with exit 3.** The first attempt used `MODEL_NAME="Learning key"` in `.env`: that is the *name* of the key in the Groq console, typed into the wrong setting. Groq answered HTTP 404 and the CLI exited with code `3` and a one-line error, no traceback. *Fixed:* `.env` now has `MODEL_NAME=openai/gpt-oss-120b`, and the re-runs below worked with no override. The 404 run itself was not captured.
2. **Ambiguous city names resolve to the wrong place.** `"Kochi"` became Kochi, Japan (`33.55, 133.53333`), not Kochi, India. *Cause:* `tools/weather.py` calls the geocoder with `name=Kochi&count=1` (see the Q2 log) and takes the first match; the tool has no country input and the model cannot see the candidates. *Left open on purpose:* a fix changes the tool's schema (for example an optional `country` argument, or returning the top few matches), which is a new feature and not a demo fix. It is recorded as a follow-up in `spec-roadmap.md`. Asking for "Kochi, India" in the question was not tried.
3. **The model skips the calculator when it already knows the answer.** `"What is 10 divided by 0?"` was answered directly in one LLM call. Forcing the tool ("Use the calculator tool to compute 10 / 0...") exercised the error path: the calculator returned `Division by zero.`, the model explained it, exit `0`. Both runs are shown under Question 4.
4. **`-v` is noisy.** It sets the root logger to `DEBUG`, so `httpx` and `httpcore` connection lines appear next to `assistant.*`.
5. **Logging gap, to be addressed in task 6.2.** `assistant.tools.registry` logs only `tool=<name> latency_ms=...`. Tool arguments, tool results and the `is_error` flag are not logged, and the loop does not log at all. In the forced Question 4 run the error is visible only in the model's explanation, not in the `-v` log. The geocoding latency is not logged separately either.
6. **Non-ASCII output.** The model writes LaTeX (`\( \times \)`) and markdown bold, and its output also contains characters that cp1252 cannot encode. With stdout redirected, Windows Python uses cp1252, and those characters print as `?`. The captured files hold a literal `?`, so the original characters were not observed; they are probably narrow no-break spaces (they appear between a number and its unit) but this was not verified. The `errors="replace"` stream setting added in 5.2 kept this from crashing. *Open:* forcing UTF-8 output (or setting `PYTHONUTF8=1`) would keep the characters; it is not done here. In the transcripts below `?` marks such a replaced character.
7. **The model is not deterministic and the weather moves.** Question 3 gave `67.5 °F` / `22.5` in the first run and `67.6 °F` / `22.53` in the second, because the temperature changed between runs. In the second run the model also attached `°F` to the quotient. Correctness is therefore judged against each run's own tool output.
8. **The Groq key expires on 2027-01-29.** The `@pytest.mark.live` tests will start failing after that unless the key is rotated.

---

## Question 1: `What is (1234 * 5678) / 12?`

### Observations

| Field | Value |
|---|---|
| Question | `What is (1234 * 5678) / 12?` |
| Tools called | `calculator` (the expression is not logged) |
| LLM calls | 2 (`745 ms`, `506 ms`) |
| Total time | `2005 ms` (exit `0`) |
| Answer vs ground truth | `583,887.666667`, exact (`7,006,652 / 12 = 583,887.666...`) |
| Problems / surprises | None. The answer is wrapped in LaTeX (surprise 6) |

### Transcript

**stdout:**
```text
The result of \((1234 \times 5678) \div 12\) is **583,887.666667**.
```

**stderr (excerpt):**
```text
2026-12-02 09:27:58,088 INFO httpx HTTP Request: POST https://api.groq.com/openai/v1/chat/completions "HTTP/1.1 200 OK"
2026-12-02 09:27:58,090 INFO assistant.llm llm call model=openai/gpt-oss-120b status=200 latency_ms=745
2026-12-02 09:27:58,091 INFO assistant.tools.registry tool=calculator latency_ms=0.1
2026-12-02 09:27:58,597 INFO httpx HTTP Request: POST https://api.groq.com/openai/v1/chat/completions "HTTP/1.1 200 OK"
2026-12-02 09:27:58,597 INFO assistant.llm llm call model=openai/gpt-oss-120b status=200 latency_ms=506
```

---

## Question 2: `What is the weather in Kochi right now?`

Re-run with the full request lines (the first run's log omitted the geocoding request). The first run behaved the same way.

### Observations

| Field | Value |
|---|---|
| Question | `What is the weather in Kochi right now?` |
| Tools called | `get_weather` (`1651.4 ms`): `city` = `Kochi` (geocoding URL `name=Kochi`), `units` = `celsius` (forecast URL `temperature_unit=celsius`) |
| LLM calls | 2 (`620 ms`, `596 ms`) |
| Total time | `3736 ms` (exit `0`) |
| Answer vs ground truth | `19.8 °C`, `57 %`, `5.4 km/h`, `Clear sky`: consistent with the Open-Meteo request for `33.55, 133.53333` (Kochi, Japan) |
| Problems / surprises | **Wrong city:** Kochi, Japan instead of Kochi, India (surprise 2). Characters replaced with `?` (surprise 6) |

### Transcript

**stdout:**
```text
The current weather in Kochi, Japan is:

- **Temperature:** 19.8?°C  
- **Humidity:** 57?%  
- **Wind:** 5.4?km/h  
- **Conditions:** Clear sky  

Let me know if you’d like a forecast or more details!
```

**stderr (excerpt):**
```text
2026-12-02 09:34:28,643 INFO httpx HTTP Request: POST https://api.groq.com/openai/v1/chat/completions "HTTP/1.1 200 OK"
2026-12-02 09:34:28,645 INFO assistant.llm llm call model=openai/gpt-oss-120b status=200 latency_ms=620
2026-12-02 09:34:29,662 INFO httpx HTTP Request: GET https://geocoding-api.open-meteo.com/v1/search?name=Kochi&count=1&language=en&format=json "HTTP/1.1 200 OK"
2026-12-02 09:34:29,663 DEBUG assistant.tools.weather get_weather upstream=geocoding-api.open-meteo.com status=200
2026-12-02 09:34:30,295 INFO httpx HTTP Request: GET https://api.open-meteo.com/v1/forecast?latitude=33.55&longitude=133.53333&current=temperature_2m%2Crelative_humidity_2m%2Cwind_speed_10m%2Cweather_code&temperature_unit=celsius "HTTP/1.1 200 OK"
2026-12-02 09:34:30,297 DEBUG assistant.tools.weather get_weather upstream=api.open-meteo.com status=200
2026-12-02 09:34:30,297 INFO assistant.tools.registry tool=get_weather latency_ms=1651.4
2026-12-02 09:34:30,892 INFO httpx HTTP Request: POST https://api.groq.com/openai/v1/chat/completions "HTTP/1.1 200 OK"
2026-12-02 09:34:30,893 INFO assistant.llm llm call model=openai/gpt-oss-120b status=200 latency_ms=596
```

---

## Question 3: `What is the temperature in Kochi in Fahrenheit, and what is that number divided by 3?`

Re-run with the full request lines. The first run gave `67.5 °F` and `22.5` (surprise 7) and had the same call pattern (3 LLM calls, `get_weather` then `calculator`).

### Observations

| Field | Value |
|---|---|
| Question | `What is the temperature in Kochi in Fahrenheit, and what is that number divided by 3?` |
| Tools called | `get_weather` (`1707.4 ms`): `city` = `Kochi`, `units` = `fahrenheit` (forecast URL `temperature_unit=fahrenheit`); then `calculator` (`0.1 ms`, expression not logged) |
| LLM calls | 3 (`600 ms`, `440 ms`, `549 ms`) |
| Total time | `4306 ms` (exit `0`) |
| Answer vs ground truth | `67.6 °F` and `22.53`: arithmetically right (`67.6 / 3 = 22.53`) |
| Problems / surprises | **Wrong city** (Kochi, Japan; surprise 2), so the temperature is not for Kochi, India. The model labelled the quotient `°F`. Chaining itself worked as expected: weather first, then calculator, then a combined answer |

### Transcript

**stdout:**
```text
The current temperature in Kochi is **67.6?°F**.  
Dividing that by 3 gives **??22.53?°F**.
```

**stderr (excerpt):**
```text
2026-12-02 09:34:32,738 INFO httpx HTTP Request: POST https://api.groq.com/openai/v1/chat/completions "HTTP/1.1 200 OK"
2026-12-02 09:34:32,740 INFO assistant.llm llm call model=openai/gpt-oss-120b status=200 latency_ms=600
2026-12-02 09:34:33,659 INFO httpx HTTP Request: GET https://geocoding-api.open-meteo.com/v1/search?name=Kochi&count=1&language=en&format=json "HTTP/1.1 200 OK"
2026-12-02 09:34:33,660 DEBUG assistant.tools.weather get_weather upstream=geocoding-api.open-meteo.com status=200
2026-12-02 09:34:34,446 INFO httpx HTTP Request: GET https://api.open-meteo.com/v1/forecast?latitude=33.55&longitude=133.53333&current=temperature_2m%2Crelative_humidity_2m%2Cwind_speed_10m%2Cweather_code&temperature_unit=fahrenheit "HTTP/1.1 200 OK"
2026-12-02 09:34:34,448 DEBUG assistant.tools.weather get_weather upstream=api.open-meteo.com status=200
2026-12-02 09:34:34,448 INFO assistant.tools.registry tool=get_weather latency_ms=1707.4
2026-12-02 09:34:34,886 INFO httpx HTTP Request: POST https://api.groq.com/openai/v1/chat/completions "HTTP/1.1 200 OK"
2026-12-02 09:34:34,887 INFO assistant.llm llm call model=openai/gpt-oss-120b status=200 latency_ms=440
2026-12-02 09:34:34,889 INFO assistant.tools.registry tool=calculator latency_ms=0.1
2026-12-02 09:34:35,438 INFO httpx HTTP Request: POST https://api.groq.com/openai/v1/chat/completions "HTTP/1.1 200 OK"
2026-12-02 09:34:35,439 INFO assistant.llm llm call model=openai/gpt-oss-120b status=200 latency_ms=549
```

---

## Question 4: `What is 10 divided by 0?` (failure path)

Two runs. Run A is the question as written. Run B forces the tool so the error path is exercised.

### Observations

| Field | Run A: `What is 10 divided by 0?` | Run B: `Use the calculator tool to compute 10 / 0 and tell me what it returned.` |
|---|---|---|
| Tools called | None | `calculator` (expression not logged; the model's reply shows `10 / 0`) |
| LLM calls | 1 (`606 ms`) | 2 (`738 ms`, `508 ms`) |
| Total time | `1379 ms` (exit `0`) | `2224 ms` (exit `0`) |
| Tool result | n/a | An error result: `Division by zero.` (shown only in the model's reply; the `is_error` flag is not in the `-v` log, surprise 5) |
| Answer vs ground truth | Correct (undefined) | Correct: reports the error and says the result is undefined |
| Problems / surprises | The model answered without the tool, so the error path was not reached (surprise 3) | None beyond surprises 5 and 6 |

### Transcript, Run A

**stdout:**
```text
Dividing any number by 0 is undefined in ordinary arithmetic—there’s no real‑number result for \(10 \div 0\). In most mathematical contexts this operation is considered undefined (or “infinite” in a limiting sense), so it doesn’t have a finite, meaningful answer.
```

**stderr (excerpt):**
```text
2026-12-02 09:28:28,907 INFO httpx HTTP Request: POST https://api.groq.com/openai/v1/chat/completions "HTTP/1.1 200 OK"
2026-12-02 09:28:28,908 INFO assistant.llm llm call model=openai/gpt-oss-120b status=200 latency_ms=606
```

### Transcript, Run B (forced tool call)

**stdout:**
```text
I tried to evaluate?`10?/?0` with the calculator tool, but the tool returned an error:

**Error: Division by zero.**

So the calculation could not be completed because dividing by zero is undefined.
```

**stderr (excerpt):**
```text
2026-12-02 09:34:20,549 INFO httpx HTTP Request: POST https://api.groq.com/openai/v1/chat/completions "HTTP/1.1 200 OK"
2026-12-02 09:34:20,554 INFO assistant.llm llm call model=openai/gpt-oss-120b status=200 latency_ms=738
2026-12-02 09:34:20,555 INFO assistant.tools.registry tool=calculator latency_ms=0.2
2026-12-02 09:34:21,061 INFO httpx HTTP Request: POST https://api.groq.com/openai/v1/chat/completions "HTTP/1.1 200 OK"
2026-12-02 09:34:21,062 INFO assistant.llm llm call model=openai/gpt-oss-120b status=200 latency_ms=508
```
