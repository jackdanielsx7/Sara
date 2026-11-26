"""Shared keep-alive HTTP client for local Ollama calls.

J.A.R.V.I.S. talks to Ollama on every chat turn (and up to 4x per turn inside the
tool-calling loop) plus once per embedding. Creating a fresh ``httpx.Client`` for
each of those paid a full TCP handshake every time. This module keeps one pooled,
keep-alive client for the whole process instead.
"""

from __future__ import annotations

import atexit
import threading

import httpx

_LIMITS = httpx.Limits(
    max_connections=32,
    max_keepalive_connections=16,
    keepalive_expiry=120.0,
)

_client: httpx.Client | None = None
_lock = threading.Lock()


def get_client() -> httpx.Client:
    """Return the process-wide pooled HTTP client (thread-safe)."""
    global _client
    if _client is None:
        with _lock:
            if _client is None:
                _client = httpx.Client(
                    limits=_LIMITS,
                    timeout=httpx.Timeout(60.0, connect=5.0),
                    headers={"Connection": "keep-alive"},
                    http2=False,
                    follow_redirects=False,
                )
    return _client


def close_client() -> None:
    """Close the shared client (called on application shutdown)."""
    global _client
    with _lock:
        if _client is not None:
            _client.close()
            _client = None


atexit.register(close_client)
