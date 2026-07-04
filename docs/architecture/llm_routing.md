# LLM Backend Routing

ACSRF supports pluggable LLM backends. The `get_llm_backend()` factory returns a singleton per `(backend, intent)` combination, enabling different specialized models for different agents.

```mermaid
flowchart TD
    ENV["🔧 .env Configuration <br> LLM_BACKEND = gemini | ollama"]
    FACTORY["get_llm_backend() <br> Factory + Singleton Cache"]
    ENV --> FACTORY

    FACTORY --> GEMINI
    FACTORY --> OLLAMA

    subgraph GEMINI["Google Gemini Backend"]
        direction TB
        G_CACHE["Context Caching <br> (schema + system prompt)"]
        G_GEN["generate()"]
        G_FAIL["Failover Chain <br> Primary → gemini-2.5-flash → gemini-2.0-flash"]
        G_CACHE --> G_GEN --> G_FAIL
    end

    subgraph OLLAMA["Ollama Backend (Local)"]
        direction TB
        O_URL["OLLAMA_BASE_URL <br> (localhost:11434)"]
        O_GEN["generate() <br> HTTP POST /api/generate"]
        O_URL --> O_GEN
    end

    subgraph INTENT["Intent-Based Model Routing"]
        direction TB
        I_DEFAULT["Default <br> OLLAMA_MODEL / GEMINI_MODEL"]
        I_PLANNER["Planner Intent <br> OLLAMA_PLANNER_MODEL"]
        I_CODER["Coder Intent <br> OLLAMA_CODER_MODEL"]
    end

    FACTORY --> INTENT
```

## Configuration Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_BACKEND` | `gemini` | Backend selection: `gemini` or `ollama` |
| `GEMINI_API_KEY` | — | API key for Google Gemini |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Default Gemini model |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server endpoint |
| `OLLAMA_MODEL` | `deepseek-r1:32b` | Default Ollama model (fallback for all agents) |
| `OLLAMA_PLANNER_MODEL` | *(falls back to OLLAMA_MODEL)* | Specialized model for strategic planning |
| `OLLAMA_CODER_MODEL` | *(falls back to OLLAMA_MODEL)* | Specialized model for code generation |

## Key Features

- **Automatic failover** (Gemini): If the primary model returns 429/404, the backend cycles through `gemini-2.5-flash` → `gemini-2.0-flash` with exponential backoff
- **Context caching** (Gemini): Repeated system instructions (e.g., the Neo4j schema for NL2Cypher) are cached server-side to reduce token costs
- **Intent-based routing**: Different agents can use different models — e.g., `deepseek-r1:32b` for reasoning, `qwen2.5-coder:32b` for code generation
- **Singleton pattern**: Each `(backend, intent)` pair creates exactly one instance, avoiding redundant connections
