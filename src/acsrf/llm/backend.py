"""Abstract LLM backend with concrete Gemini implementation.
Designed so that a local model (Ollama / vLLM) can be swapped in later.
"""
from __future__ import annotations

import os
from typing import Protocol, runtime_checkable

from google import genai
from google.genai import types


# ---------------------------------------------------------------------------
# Abstract interface
# ---------------------------------------------------------------------------
@runtime_checkable
class LLMBackend(Protocol):
    """Minimal contract every LLM backend must satisfy."""

    def generate(self, prompt: str, *, system: str = "", temperature: float | None = None, **kwargs) -> str:
        """Return the model's text response given a user prompt and optional system instruction."""
        ...

# Gemini implementation (google-genai SDK)

class GeminiBackend:

    def __init__(self, model_name: str | None = None, api_key: str | None = None):
        use_vertex = os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "false").lower() == "true"
        if use_vertex:
            project = os.environ.get("VERTEX_PROJECT_ID")
            location = os.environ.get("VERTEX_LOCATION", "us-central1")
            if not project:
                raise ValueError("VERTEX_PROJECT_ID must be set when GOOGLE_GENAI_USE_VERTEXAI is true.")
            self._client = genai.Client(vertexai=True, project=project, location=location)
        else:
            key = api_key or os.environ.get("GEMINI_API_KEY", "")
            if not key:
                raise ValueError(
                    "GEMINI_API_KEY not set. Pass it explicitly or add it to your .env file."
                )
            self._client = genai.Client(api_key=key)
        self._model_name = model_name or os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
        self._cached_content_name: str | None = None
        self._cached_system_hash: int | None = None  # Hash of the cached system instruction

    # Context caching to save tokens on repeated blocks of information
    def cache_context(
        self,
        system_instruction: str,
        context_contents: list[str] | None = None,
        display_name: str = "acsrf-schema-cache",
    ) -> bool:
        """
        Parameters
        ----------
        system_instruction : str
            The full system prompt to cache (e.g. Cypher generation prompt with schema).
        context_contents : list[str], optional
            Additional content to include in the cache (e.g. few-shot examples).
        display_name : str
            Human-readable name for the cache entry.

        Returns
        -------
        bool
            True if caching succeeded, False if it fell back to uncached mode.
        """
        try:
            cache = self._client.caches.create(
                model=self._model_name,
                config=types.CreateCachedContentConfig(
                    display_name=display_name,
                    system_instruction=system_instruction,
                    contents=context_contents or ["Awaiting user query."],
                ),
            )
            self._cached_content_name = cache.name
            self._cached_system_hash = hash(system_instruction)
            return True
        except Exception:
            # in case caching fails, fall back to regular calls
            self._cached_content_name = None
            self._cached_system_hash = None
            return False

    @property
    def cache_active(self) -> bool:
        #Check if context cache is still present
        return self._cached_content_name is not None

    # Cache Generation
    def generate(self, prompt: str, *, system: str = "", temperature: float | None = None, **kwargs) -> str:
        import time
        from google.genai.errors import APIError

        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("LLM prompt must be a non-empty string")
        if not isinstance(system, str):
            raise ValueError("LLM system instruction must be a string")
        
        use_cache = (
            self._cached_content_name
            and system
            and hash(system) == self._cached_system_hash
        )

        config_args = {**kwargs}
        if temperature is not None:
            config_args["temperature"] = temperature

        if use_cache:
            # System instruction is baked into the cache — don't pass it again
            config_args["cached_content"] = self._cached_content_name
            config = types.GenerateContentConfig(**config_args)
        else:
            if system:
                config_args["system_instruction"] = system
            config = types.GenerateContentConfig(**config_args)
            
        max_retries = 5
        base_delay = 2.0  # seconds
        
        # Define failover models if the primary is exhausted
        failover_models = [self._model_name, "gemini-2.5-flash", "gemini-2.0-flash"]
        # Remove duplicates while preserving order
        failover_models = list(dict.fromkeys(failover_models))
        current_model_idx = 0
        
        for attempt in range(max_retries):
            try:
                response = self._client.models.generate_content(
                    model=failover_models[current_model_idx],
                    contents=prompt,
                    config=config,
                )
                text = (response.text or "").strip()
                if not text:
                    raise RuntimeError("Gemini returned an empty response")
                return text
                
            except APIError as e:
                if e.code in (429, 404):
                    # Rate Limited (429) or Model Not Found (404)
                    if current_model_idx < len(failover_models) - 1:
                        # Fail over to the next model immediately
                        current_model_idx += 1
                        print(f"[!] API Error {e.code} on {failover_models[current_model_idx-1]}. Failing over to {failover_models[current_model_idx]}...")
                        # Re-cache config in case of fail-over, as previous cache is not carried over for new model
                        if "cached_content" in config_args:
                            del config_args["cached_content"]
                            if system: config_args["system_instruction"] = system
                            config = types.GenerateContentConfig(**config_args)
                        continue
                        
                    elif attempt < max_retries - 1:
                        # Exhausted failovers, apply backoff
                        sleep_time = base_delay * (2 ** attempt)
                        print(f"[!] Rate limited by ALL models. Retrying in {sleep_time}s...")
                        time.sleep(sleep_time)
                        continue
                raise  # Re-raise if not 429/404 or max retries reached
                
        # Fallback if loop finishes without returning (should not reach here)
        raise RuntimeError("LLM generation failed after maximum retries.")


# Factory (singleton per backend name)
_BACKENDS = {
    "gemini": GeminiBackend,
    "ollama": "acsrf.llm.ollama_backend.OllamaBackend",
}

_instances: dict[str, LLMBackend] = {}


def is_gemini_backend() -> bool:
    """Return True if the currently configured LLM backend is Gemini.

    Used to gate features (like Deep Analysis) that require a large
    context window only available on hosted API models.
    """
    name = os.environ.get("LLM_BACKEND", "gemini").lower()
    return name == "gemini"


def get_llm_backend(backend_name: str | None = None, intent: str | None = None, **kwargs) -> LLMBackend:
    """Instantiate the requested backend (defaults to env var ``LLM_BACKEND``).

    Parameters
    ----------
    backend_name : str, optional
        Override the default backend (gemini/ollama).
    intent : str, optional
        The specialized role for the model (e.g., 'planner', 'coder').
        Used to pick specialized models from environment variables.
    **kwargs : dict
        Passed to the backend constructor (e.g. model_name).

    Returns
    -------
    LLMBackend
        A singleton per (backend, intent) combination.
    """
    backend_type = (backend_name or os.environ.get("LLM_BACKEND", "gemini")).lower()
    
    # Resolve specialized model name based on intent
    model_name = kwargs.pop("model_name", None)
    
    if intent:
        intent = intent.lower()
        if not model_name:
            if backend_type == "ollama":
                model_name = os.environ.get(f"OLLAMA_{intent.upper()}_MODEL")
            elif backend_type == "gemini":
                model_name = os.environ.get(f"GEMINI_{intent.upper()}_MODEL")
    
    if model_name:
        kwargs["model_name"] = model_name

    # Cache key includes intent so we can have multiple specialized singletons
    cache_key = f"{backend_type}_{intent or 'default'}"

    if cache_key in _instances:
        return _instances[cache_key]

    backend_ref = _BACKENDS.get(backend_type)
    if backend_ref is None:
        raise ValueError(
            f"Unknown LLM backend '{backend_type}'. Available: {list(_BACKENDS.keys())}"
        )
        
    if isinstance(backend_ref, str):
        import importlib
        module_path, class_name = backend_ref.rsplit(".", 1)
        module = importlib.import_module(module_path)
        cls = getattr(module, class_name)
    else:
        cls = backend_ref
        
    instance = cls(**kwargs)
    _instances[cache_key] = instance
    return instance

