"""Prepare HTTPX certificate verification once for serial voice requests."""

import ssl
from functools import lru_cache

import httpx


@lru_cache(maxsize=2)
def voice_tls(*, trust_env: bool) -> ssl.SSLContext:
    # The isolated pilot must never inherit the app's custom CA settings.
    return httpx.create_ssl_context(verify=True, trust_env=trust_env)
