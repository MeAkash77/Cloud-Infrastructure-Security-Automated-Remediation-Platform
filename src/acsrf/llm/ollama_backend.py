#Ollama LLM backend implementation.

import os
import requests

from acsrf.llm.backend import LLMBackend

class OllamaBackend:
    """Ollama backend targeting a local GPU model via REST API."""

    def __init__(self, model_name: str | None = None, base_url: str | None = None):
        self._model = model_name or os.environ.get("OLLAMA_MODEL")
        if not self._model:
            raise ValueError("Ollama model not specified. Set the model name in the .env file.")

        self._base_url = (base_url or os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")
        
        # Test connection on init
        try:
            resp = requests.get(f"{self._base_url}/api/tags", timeout=15)
            resp.raise_for_status()
            models = [m["name"] for m in resp.json().get("models", [])]
            if self._model not in models:
                print(f"[!] Warning: Model '{self._model}' not found in active Ollama instances: {models}")
        except Exception as e:
            print(f"[!] Warning: Could not connect to Ollama at {self._base_url}: {e}")

    def generate(self, prompt: str, *, system: str = "", temperature: float | None = None, **kwargs) -> str:
        """Call the Ollama /api/generate endpoint."""
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("LLM prompt must be a non-empty string")
        if not isinstance(system, str):
            raise ValueError("LLM system instruction must be a string")
        
        payload = {
            "model": self._model,
            "prompt": prompt,
            "stream": False,
            # "keep_alive": -1, # Keep model in memory indefinitely
        }
        
        if system:
            payload["system"] = system
            
        options = {}
        if temperature is not None:
            options["temperature"] = temperature
        
        # Pass through any other kwargs into the Ollama options block
        for k, v in kwargs.items():
            options[k] = v
            
        if options:
            payload["options"] = options

        endpoint = f"{self._base_url}/api/generate"
        
        try:
            # Give local massive models plenty of time to transfer to GPU VRAM and think
            resp = requests.post(endpoint, json=payload, timeout=1800) 
            resp.raise_for_status()
            
            data = resp.json()
            if "response" not in data:
                raise ValueError(f"Unexpected Ollama response format: {data}")

            text = str(data["response"]).strip()
            if not text:
                raise ValueError("Ollama returned an empty response")
            return text
            
        except requests.exceptions.RequestException as e:
            raise RuntimeError(f"Ollama API Error: {e}") from e
