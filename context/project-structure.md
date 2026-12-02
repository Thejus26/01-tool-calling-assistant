# Project Structure & Repository Layout: Tool-Calling Assistant

- **Document**: `context/project-structure.md`
- **Component**: Architecture, Repository Layout & Module Organization
- **Reference Documents**: [`project-overview.md`](project-overview.md), [`specs/spec-roadmap.md`](specs/spec-roadmap.md), [`coding-standards.md`](coding-standards.md), [`code-build.md`](code-build.md)
- **Target Architecture**: Small Python 3.10+ package with a hand-written agent loop (no framework)
- **Status**: Default layout. Adjust it when the code needs it, and update this file in the same change.

---

## 1. Overview & Architectural Principles

The project is a plain Python loop: send a prompt to an LLM API, let the model request a tool, run the tool, feed the result back, and repeat until the model answers. The layout keeps each of those jobs in its own small module so the loop stays easy to read and every piece can be tested alone.

Principles:
1. **One job per module**: the loop, the LLM client, the tools and the CLI do not mix.
2. **Dependencies point one way**: `cli -> agent -> llm / tools -> config / errors`. Lower layers never import higher ones.
3. **The LLM is replaceable**: the loop talks to a small `LLMClient` interface, so tests can pass in a scripted fake.
4. **Tools are plug-ins**: adding a tool means adding one module and registering its schema. The loop does not change.

```
+-----------------------------------------------------------+
|  cli.py        user input / printed output                |
+----------------------------+------------------------------+
                             |
+----------------------------v------------------------------+
|  agent.py      message history, MAX_ITERATIONS, stop      |
+--------------+-----------------------------+--------------+
               |                             |
+--------------v-----------+   +-------------v--------------+
|  llm.py                  |   |  tools/                    |
|  LLMClient (API wrapper) |   |  registry + one file/tool  |
+--------------+-----------+   +-------------+--------------+
               |                             |
+--------------v-----------------------------v--------------+
|  config.py (env, limits)      errors.py (AssistantError)  |
+-----------------------------------------------------------+
```

---

## 2. Repository Layout

```
01-tool-calling-assistant/
├── .claude/                  # Claude Code config: settings, hooks, rules, skills, agents
├── .agents/                  # Same configuration for the other agent runtime
├── context/                  # Project documentation (this folder)
│   ├── project-overview.md
│   ├── project-structure.md
│   ├── coding-standards.md
│   ├── code-build.md
│   ├── ai-interaction.md
│   ├── current-feature.md    # the feature being built (managed by /feature)
│   ├── feature-history.md    # archive of completed features
│   ├── specs/                # spec-roadmap.md (task list) + one spec per task, loaded with /feature load <name>
│   ├── research/             # research prompts for /research (created when needed)
│   └── errors/               # error reports and ledger for /error (created when needed)
├── docs/                     # research output and write-ups (created when needed)
├── src/
│   └── assistant/
│       ├── __init__.py
│       ├── __main__.py       # `python -m assistant` -> cli.main()
│       ├── cli.py            # entry point; the only module that prints
│       ├── agent.py          # the loop
│       ├── llm.py            # LLMClient interface + the real provider client
│       ├── config.py         # env loading, MAX_ITERATIONS, MODEL_NAME, timeouts
│       ├── errors.py         # AssistantError hierarchy
│       ├── models.py         # shared data types: Message, ToolRequest, ToolResult, ToolSchema, LLMResponse
│       └── tools/
│           ├── __init__.py
│           ├── registry.py   # name -> function map, JSON schemas, argument validation
│           ├── _text.py      # shared cleaning of outside text (control/invisible characters)
│           ├── calculator.py # safe ast-based arithmetic
│           ├── weather.py    # weather API lookup
│           └── web_search.py # web search lookup
├── tests/
│   ├── __init__.py
│   ├── conftest.py           # shared fixtures
│   ├── fakes.py              # FakeLLM, response builders, assert_history_valid
│   ├── test_agent_*.py       # core, dispatch, guards (one file per loop concern)
│   ├── test_llm_client.py
│   ├── test_registry.py
│   ├── test_text.py
│   └── test_calculator.py    # roughly one test module per source module
├── README.md                 # goal and "what failed / what I learned" notes
├── pyproject.toml            # ruff, mypy, pytest settings
├── requirements.txt          # pinned runtime dependencies
├── requirements-dev.txt      # pinned pytest, ruff, mypy
├── .env.example              # placeholder API key and model name (committed)
├── .env                      # real key (git-ignored)
└── .gitignore
```

Only create a file when a feature needs it. This tree is the target, not a checklist.

---

## 3. Module Responsibilities

| Module | Responsibility | May import | Must not import |
|---|---|---|---|
| `cli.py` | Read user input, call the agent, print the answer, configure logging, wire everything together, map errors to exit codes | `agent`, `llm` (`build_llm_client`), `tools` (`build_default_registry` only), `config`, `errors` | individual tool modules |
| `agent.py` | Keep the message history, call the LLM, dispatch tool requests, enforce `max_iterations`, stop on a final answer, truncate tool output | `llm` (the `LLMClient` protocol), `models`, `tools.registry`, `config`, `errors` | `cli`, individual tool modules |
| `llm.py` | The `LLMClient` protocol, the real provider client and the retry wrapper: build the request, send it, parse the reply, apply timeouts | `models`, `config`, `errors` | `agent`, `tools` |
| `models.py` | Shared data types (`Message`, `ToolRequest`, `ToolResult`, `ToolSchema`, `LLMResponse`) | stdlib | everything else in the package |
| `tools/registry.py` | Hold tool schemas and functions, look up by name, validate arguments, run the tool, convert failures to `ToolError` | `models`, `errors` | `agent`, `llm`, individual tool modules |
| `tools/__init__.py` | `build_default_registry`: create the registry and register the tools | `tools.registry`, tool modules, `config`, `models` | `agent`, `llm` |
| `tools/<name>.py` | One tool: a pure function (or a factory taking an HTTP client) plus its JSON schema | `models`, `errors`, `config`, `tools._text` | `agent`, `llm`, `registry` (the `ToolFunction` type alias is the one exception) |
| `tools/_text.py` | Clean text from outside services before it reaches the model: drop control and invisible characters, collapse whitespace, cap length | stdlib | everything else in the package |
| `config.py` | Load `.env`, expose `Settings` and constants | stdlib, `python-dotenv`, `errors` | everything else in the package |
| `errors.py` | Exception hierarchy | nothing | everything else in the package |

---

## 4. Data Flow

```mermaid
sequenceDiagram
    autonumber
    participant U as User (cli.py)
    participant A as Agent loop (agent.py)
    participant L as LLMClient (llm.py)
    participant R as Registry (tools/)
    participant T as Tool

    U->>A: run("What is 12 * (3 + 4)?")
    A->>A: append user message to history
    loop until final answer or MAX_ITERATIONS
        A->>L: send(history, tool schemas)
        L-->>A: reply (text and/or tool requests)
        alt reply has tool requests
            A->>A: append assistant turn
            A->>R: execute(name, arguments)
            R->>R: validate arguments against schema
            R->>T: call tool
            T-->>R: result or exception
            R-->>A: result text (errors become text)
            A->>A: append tool result (matching id)
        else reply is a final answer
            A-->>U: answer text
        end
    end
```

---

## 5. File Naming & Placement Rules

- Modules, packages and test files: `snake_case.py`. Classes: `PascalCase`. Functions and variables: `snake_case`. Constants: `UPPER_SNAKE_CASE`.
- Tests mirror source: `src/assistant/tools/calculator.py` is tested by `tests/test_calculator.py`.
- Each tool lives in its own file under `tools/` and exposes its JSON schema next to its function.
- Constants such as the model name, `MAX_ITERATIONS` and timeouts live in `config.py`, never inline.
- New feature specs go in `context/specs/<feature-name>.md`. Research output goes in `docs/` or `context/specs/`.
- Never commit `.env`, `.venv/`, caches, or `graphify-out/`.

---

## 6. Updating This Document

When a feature adds, moves or removes a module, update sections 2 and 3 in the same commit, and mark it in `context/current-feature.md`.
