import pytest
from unittest.mock import patch, MagicMock
from google.genai.errors import APIError
import os
import sys

from acsrf.llm.backend import GeminiBackend, get_llm_backend, is_gemini_backend, _instances

@pytest.fixture(autouse=True)
def clear_backend_instances():
    # Clear the singleton instances before each test
    _instances.clear()
    yield
    _instances.clear()

@patch.dict(os.environ, {"GEMINI_API_KEY": "test_key", "GEMINI_MODEL": "test-model"})
@patch("acsrf.llm.backend.genai.Client")
def test_gemini_backend_init(mock_client):
    backend = GeminiBackend()
    mock_client.assert_called_once_with(api_key="test_key")
    assert backend._model_name == "test-model"

@patch.dict(os.environ, {"VERTEX_PROJECT_ID": "test-proj", "GOOGLE_GENAI_USE_VERTEXAI": "true"})
@patch("acsrf.llm.backend.genai.Client")
def test_gemini_backend_vertex_init(mock_client):
    backend = GeminiBackend()
    mock_client.assert_called_once_with(vertexai=True, project="test-proj", location="us-central1")

@patch.dict(os.environ, {"GEMINI_API_KEY": "test_key", "GEMINI_MODEL": "test-model"})
@patch("acsrf.llm.backend.genai.Client")
def test_gemini_backend_generate(mock_client):
    mock_response = MagicMock()
    mock_response.text = "Hello, world!"
    mock_client_instance = mock_client.return_value
    mock_client_instance.models.generate_content.return_value = mock_response

    backend = GeminiBackend()
    response = backend.generate("Hello", system="You are helpful", temperature=0.5)

    assert response == "Hello, world!"
    mock_client_instance.models.generate_content.assert_called_once()
    
    call_kwargs = mock_client_instance.models.generate_content.call_args.kwargs
    assert call_kwargs["contents"] == "Hello"
    assert call_kwargs["model"] == "test-model"
    
    config = call_kwargs["config"]
    assert config.temperature == 0.5
    assert config.system_instruction == "You are helpful"

@patch.dict(os.environ, {"GEMINI_API_KEY": "test_key", "GEMINI_MODEL": "test-model"})
@patch("acsrf.llm.backend.genai.Client")
def test_gemini_backend_cache_context(mock_client):
    mock_cache = MagicMock()
    mock_cache.name = "cache_123"
    mock_client_instance = mock_client.return_value
    mock_client_instance.caches.create.return_value = mock_cache
    
    backend = GeminiBackend()
    success = backend.cache_context("System Instruction")
    
    assert success is True
    assert backend._cached_content_name == "cache_123"
    assert backend._cached_system_hash == hash("System Instruction")
    assert backend.cache_active is True

    # Generation with cache
    mock_response = MagicMock()
    mock_response.text = "Cached response"
    mock_client_instance.models.generate_content.return_value = mock_response

    res = backend.generate("Hi", system="System Instruction")
    assert res == "Cached response"
    
    call_kwargs = mock_client_instance.models.generate_content.call_args.kwargs
    config = call_kwargs["config"]
    assert config.cached_content == "cache_123"

@patch.dict(os.environ, {"GEMINI_API_KEY": "test_key", "GEMINI_MODEL": "test-model"})
@patch("acsrf.llm.backend.genai.Client")
def test_gemini_backend_generate_rate_limit(mock_client):
    mock_client_instance = mock_client.return_value
    
    # 1st call fails with 429, 2nd call succeeds on failover model
    mock_api_error = APIError(code=429, response_json={"error": {"message": "Rate limited"}})
    mock_response = MagicMock()
    mock_response.text = "Recovered response"
    
    mock_client_instance.models.generate_content.side_effect = [mock_api_error, mock_response]

    backend = GeminiBackend()
    res = backend.generate("Test prompt")
    
    assert res == "Recovered response"
    assert mock_client_instance.models.generate_content.call_count == 2
    
    # 1st call model
    first_call = mock_client_instance.models.generate_content.call_args_list[0]
    assert first_call.kwargs["model"] == "test-model"
    
    # 2nd call model (failover to gemini-2.5-flash)
    second_call = mock_client_instance.models.generate_content.call_args_list[1]
    assert second_call.kwargs["model"] == "gemini-2.5-flash"

@patch.dict(os.environ, {"GEMINI_API_KEY": "test_key"})
@patch("acsrf.llm.backend.genai.Client")
def test_get_llm_backend_caching(mock_client):
    backend1 = get_llm_backend("gemini")
    backend2 = get_llm_backend("gemini")
    assert backend1 is backend2
    
    # Test intent
    backend3 = get_llm_backend("gemini", intent="planner")
    assert backend1 is not backend3

@patch.dict(os.environ, {"LLM_BACKEND": "gemini"})
def test_is_gemini_backend():
    assert is_gemini_backend() is True

@patch.dict(os.environ, {"LLM_BACKEND": "ollama"})
def test_is_gemini_backend_false():
    assert is_gemini_backend() is False
