"""Requests to a service on this computer, which never go through a proxy.

Python's HTTP libraries send a request to 127.0.0.1 through the proxy the
system or a variable names, unless an exception names the address too. The
proxy would then read what Istaryo sends to its own database or to a model on
this computer, memories and keys included, and the service would look down
wherever the proxy cannot reach it.
"""
from __future__ import annotations

import ipaddress
import urllib.request
from urllib.parse import urlsplit


def on_this_computer(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def urlopen(request: str | urllib.request.Request, timeout: float):
    """``urllib.request.urlopen``, without a proxy for an address of this computer."""
    url = request if isinstance(request, str) else request.full_url
    if on_this_computer(url):
        return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout)
    return urllib.request.urlopen(request, timeout=timeout)


def openai_client(**options):
    """``openai.OpenAI``, without a proxy for an address of this computer."""
    import openai
    if on_this_computer(options.get("base_url") or ""):
        options["http_client"] = openai.DefaultHttpxClient(trust_env=False)
    return openai.OpenAI(**options)
