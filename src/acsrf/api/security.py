"""Security utilities for the ACSRF API.

This module provides:
- API key validation
- User/Thread mapping to prevent BOLA attacks
- Rate limiting helpers
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from functools import wraps
from typing import Callable, Optional
from pathlib import Path
import json
import threading
from fastapi import Request, HTTPException, Depends

from dotenv import load_dotenv
import os

# Load environment variables
load_dotenv()

# ============================================================================
# API Key Configuration
# ============================================================================

API_KEY_PATH = Path("artifacts/api_keys.json")
API_KEY_ENV_VAR = os.environ.get("API_KEY_ENV_VAR", "ACSRF_API_KEY")

# ============================================================================
# Helpers
# ============================================================================


def generate_api_key(name: str = "default") -> str:
    """Generate a secure API key and save it to artifacts/api_keys.json."""
    key = f"acsrf_{secrets.token_urlsafe(32)}"
    
    # Ensure artifacts directory exists
    API_KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    
    # Load existing keys or create new dict
    keys = {}
    if API_KEY_PATH.exists():
        try:
            keys = json.loads(API_KEY_PATH.read_text())
        except (json.JSONDecodeError, IOError):
            keys = {}
    
    keys[name] = {
        "key": key,
        "created_at": datetime.utcnow().isoformat(),
        "description": f"API key for {name}",
    }
    
    API_KEY_PATH.write_text(json.dumps(keys, indent=2))
    return key


def verify_api_key(api_key: str) -> bool:
    """Verify if the provided API key is valid."""
    if not api_key:
        return False
    
    # Check against environment variable first (highest priority)
    env_key = os.environ.get(API_KEY_ENV_VAR)
    if env_key and api_key == env_key:
        return True
    
    # Check against stored keys
    if API_KEY_PATH.exists():
        try:
            keys = json.loads(API_KEY_PATH.read_text())
            for key_data in keys.values():
                if api_key == key_data.get("key"):
                    return True
        except (json.JSONDecodeError, IOError):
            pass
    
    return False


def get_current_api_key(request: Request) -> str:
    """FastAPI dependency to extract and validate API key from request."""
    api_key = request.headers.get("X-API-KEY")
    if not api_key:
        raise HTTPException(
            status_code=401,
            detail="Missing X-API-KEY header",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    if not verify_api_key(api_key):
        raise HTTPException(
            status_code=403,
            detail="Invalid API key",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    return api_key


# ============================================================================
# User / Thread Mapping (BOLA Prevention)
# ============================================================================

# In-memory store for user $\leftrightarrow$ thread mappings
_user_thread_map: dict[str, list[str]] = {}  # user_id -> [thread_ids]
_thread_user_map: dict[str, str] = {}  # thread_id -> user_id
_map_lock = threading.Lock()

def get_user_id_from_api_key(api_key: str) -> str:
    """Generate a deterministic user_id from the API key."""
    return f"user_{api_key[-16:]}"


def create_thread_for_user(user_id: str, thread_id: str) -> None:
    """Associate a thread with a user."""
    with _map_lock:
        if user_id not in _user_thread_map:
            _user_thread_map[user_id] = []
        if thread_id not in _user_thread_map[user_id]:
            _user_thread_map[user_id].append(thread_id)
        _thread_user_map[thread_id] = user_id


def user_owns_thread(user_id: str, thread_id: str) -> bool:
    """Check if a user owns a specific thread."""
    with _map_lock:
        return _thread_user_map.get(thread_id) == user_id


def get_user_threads(user_id: str) -> list[str]:
    """Get all thread_ids associated with a user."""
    with _map_lock:
        return list(_user_thread_map.get(user_id, []))


def remove_thread(thread_id: str) -> None:
    """Remove a thread from the mapping (when it's completed)."""
    with _map_lock:
        user_id = _thread_user_map.pop(thread_id, None)
        if user_id and thread_id in _user_thread_map.get(user_id, []):
            _user_thread_map[user_id].remove(thread_id)


# ============================================================================
# Rate Limiting
# ============================================================================

# Simple in-memory rate limiter
_rate_limit_store: dict[str, list[datetime]] = {}
_rate_limit_lock = threading.Lock()
_RATE_LIMIT_WINDOW_MINUTES = int(os.environ.get("RATE_LIMIT_WINDOW_MINUTES", "1"))
_RATE_LIMIT_MAX_REQUESTS = int(os.environ.get("RATE_LIMIT_MAX_REQUESTS", "100"))


def check_rate_limit(client_id: str) -> bool:
    """Check if a client has exceeded their rate limit.
    
    Returns True if request is allowed, False if rate limited.
    """
    with _rate_limit_lock:
        now = datetime.utcnow()
        window_start = now - timedelta(minutes=_RATE_LIMIT_WINDOW_MINUTES)
        
        # Clean old entries
        if client_id in _rate_limit_store:
            _rate_limit_store[client_id] = [
                t for t in _rate_limit_store[client_id] if t > window_start
            ]
        else:
            _rate_limit_store[client_id] = []
        
        if len(_rate_limit_store[client_id]) >= _RATE_LIMIT_MAX_REQUESTS:
            return False
        
        _rate_limit_store[client_id].append(now)
        return True


def get_rate_limit_remaining(client_id: str) -> int:
    """Get remaining requests in current window."""
    with _rate_limit_lock:
        now = datetime.utcnow()
        window_start = now - timedelta(minutes=_RATE_LIMIT_WINDOW_MINUTES)
        
        if client_id in _rate_limit_store:
            return max(0, _RATE_LIMIT_MAX_REQUESTS - len([
                t for t in _rate_limit_store[client_id] if t > window_start
            ]))
        return _RATE_LIMIT_MAX_REQUESTS


# ============================================================================
# Token-based Remediation Approval
# ============================================================================

# In-memory store for approval tokens
_approval_tokens: dict[str, dict] = {}  # token -> {user_id, thread_id, expires_at, ...}
_token_lock = threading.Lock()


def create_remediation_token(user_id: str, thread_id: str, duration_minutes: int = 5) -> str:
    """Create a cryptographic token for remediation approval."""
    token = secrets.token_urlsafe(32)
    now = datetime.utcnow()
    
    with _token_lock:
        _approval_tokens[token] = {
            "user_id": user_id,
            "thread_id": thread_id,
            "created_at": now,
            "expires_at": now + timedelta(minutes=duration_minutes),
            "used": False,
        }
    
    return token


def verify_remediation_token(token: str) -> Optional[dict]:
    """Verify a remediation approval token. Returns token data if valid, None if invalid."""
    with _token_lock:
        if token not in _approval_tokens:
            return None
        
        token_data = _approval_tokens[token]
        
        # Check if expired
        if datetime.utcnow() > token_data["expires_at"]:
            del _approval_tokens[token]
            return None
        
        # Check if already used
        if token_data["used"]:
            return None
        
        # Mark as used
        token_data["used"] = True
        return token_data


def remove_token(token: str) -> None:
    """Remove a token from the store."""
    with _token_lock:
        _approval_tokens.pop(token, None)