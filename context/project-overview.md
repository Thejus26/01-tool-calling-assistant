# Project Overview: 01. Tool-calling assistant from scratch

- **Level:** Beginner
- **Status:** Complete
- **Part of:** Agentic AI Learning Projects (see `../../README.md`)

## Purpose
Understand what every agent framework does under the hood by building the core agent loop by hand, with no framework.

## Goal
Write a plain Python loop that:
1. Sends a prompt to an LLM API.
2. Lets the model request a tool (calculator, weather API, web search).
3. Executes the tool and feeds the result back to the model.
4. Repeats until the model produces a final answer.

## What you'll learn
What every agent framework is actually doing under the hood.

## Scope
**In scope**
- A single agent loop with a message history
- A small set of tools (e.g. calculator, weather, web search) with JSON-schema definitions
- Parsing tool-call requests and returning tool results to the model
- A stop condition (final answer) and a max-iteration guard

**Out of scope**
- Agent frameworks (LangGraph, CrewAI, etc.)
- Memory, planning, multi-agent coordination (covered in later projects)

## Suggested stack (to confirm when starting)
- Python
- One LLM API with native tool use (Anthropic, OpenAI, or a local model via Ollama)

## Deliverables
- Working script/module implementing the loop
- At least 2-3 working tools
- Notes in `../README.md` on what failed and what was learned

## Open questions
- **LLM provider/model**: Groq (`https://api.groq.com/openai/v1/chat/completions`) via `httpx`, default model `openai/gpt-oss-120b`.
- **Tools**: `calculator` (AST-based arithmetic), `get_weather` (Open-Meteo geocoding + forecast), and `web_search` (Tavily, registered when `SEARCH_API_KEY` is set).

## Next project
`02-react-research-agent` builds on this loop by adding reasoning traces and multi-step lookups.
