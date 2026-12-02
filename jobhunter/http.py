"""Shared HTTP helpers with retry, mitigating SSLEOFError flakiness on older Python/LibreSSL builds."""
from __future__ import annotations

import socket
import time

import requests

NET_ERRORS = (requests.exceptions.RequestException, socket.timeout, OSError)

DEFAULT_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; personal-jobhunter/1.0)"}


def get(url, *, params=None, timeout=25, retries=3, backoff=2.0, headers=None):
    """GET with automatic retry on SSL/connection errors; re-raises the last error on final failure."""
    h = {**DEFAULT_HEADERS, **(headers or {})}
    last = None
    for attempt in range(retries):
        try:
            return requests.get(url, params=params, timeout=timeout, headers=h)
        except NET_ERRORS as e:
            last = e
            if attempt < retries - 1:
                time.sleep(backoff * (attempt + 1))
    raise last


def post(url, *, json=None, timeout=25, retries=3, backoff=2.0, headers=None):
    """POST with automatic retry on SSL/connection errors."""
    h = {**DEFAULT_HEADERS, **(headers or {})}
    last = None
    for attempt in range(retries):
        try:
            return requests.post(url, json=json, timeout=timeout, headers=h)
        except NET_ERRORS as e:
            last = e
            if attempt < retries - 1:
                time.sleep(backoff * (attempt + 1))
    raise last
