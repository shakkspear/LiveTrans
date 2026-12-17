"""The shared Claude model, macOS Keychain access, and a one-request key check."""
from __future__ import annotations

import http.client
import json
import os
import re
import subprocess

HAIKU_MODEL = "claude-haiku-5-5"
SECURITY = "/usr/bin/security"
ITEM_NOT_FOUND = 44  # errSecItemNotFound (-25300) as an 8-bit exit status


def keychain_identity(service="anthropic-api-key", account="livetrans"):
    return (os.environ.get("LIVETRANS_KEYCHAIN_SERVICE", service),
            os.environ.get("LIVETRANS_KEYCHAIN_ACCOUNT", account))


class KeychainError(Exception):
    pass


class Keychain:
    def __init__(self, service: str, account: str):
        self.selection = ["-s", service, "-a", account]

    def _find(self, *options):
        try:
            result = subprocess.run(
                [SECURITY, "find-generic-password", *self.selection, *options],
                capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired, UnicodeError):
            raise KeychainError from None
        if result.returncode == ITEM_NOT_FOUND:
            return None
        if result.returncode:
            raise KeychainError
        return result.stdout

    def read(self):
        return (self._find("-w") or "").strip() or None

    def exists(self):
        return self._find() is not None

    def verification(self):
        attrs = self._find() or ""
        if any(line.strip() == '"icmt"<blob>="livetrans:key_verified"' for line in attrs.splitlines()):
            return "key_verified"
        return "key_unverified"

    def save(self, key: str, verification: str):
        _, service, _, account = self.selection
        # security -i parses its own command language. Only interpolate safe tokens.
        if not all(re.fullmatch(r"[A-Za-z0-9._-]+", value) for value in (service, account, key, verification)):
            raise KeychainError
        command = (f'add-generic-password -U -s "{service}" -a "{account}" '
                   f'-j "livetrans:{verification}" -w "{key}"\n')
        try:
            result = subprocess.run([SECURITY, "-i"], input=command, text=True,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        except (OSError, subprocess.TimeoutExpired, UnicodeError):
            raise KeychainError from None
        if result.returncode or self.read() != key or self.verification() != verification:
            raise KeychainError

    def delete(self):
        try:
            result = subprocess.run([SECURITY, "delete-generic-password", *self.selection],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            raise KeychainError from None
        if result.returncode not in (0, ITEM_NOT_FOUND) or self.exists():
            raise KeychainError


def clean_key(raw):
    if not isinstance(raw, str):
        return None
    key = "".join(raw.split())
    quotes = {'"': '"', "'": "'", "“": "”", "‘": "’", "「": "」", "『": "』"}
    if len(key) >= 2 and quotes.get(key[0]) == key[-1]:
        key = key[1:-1]
    return key if re.fullmatch(r"sk-ant-[A-Za-z0-9_-]+", key) else None


def mask_key(key: str):
    if len(key) <= 4:
        return "…"
    prefix = "sk-ant-" if key.startswith("sk-ant-") and len(key) > 11 else ""
    return prefix + "…" + key[-4:]


def redact_key(message: str, key: str | None = None):
    if key:
        message = message.replace(key, "[REDACTED]")
    return re.sub(r"sk-[A-Za-z0-9_-]+", "[REDACTED]", message)


def verify_key(key: str):
    # A direct HTTPS connection sends the credential only to Anthropic and never follows redirects.
    connection = http.client.HTTPSConnection("api.anthropic.com", timeout=8)
    try:
        body = json.dumps({"model": HAIKU_MODEL, "max_tokens": 1, "thinking": {"type": "disabled"},
                           "output_config": {"effort": "low"}, "messages": [{"role": "user", "content": "Hi"}]})
        connection.request("POST", "/v1/messages", body, {
            "x-api-key": key, "anthropic-version": "2026-10-21", "Content-Type": "application/json",
        })
        with connection.getresponse() as response:
            if response.status == 400:
                try:
                    message = json.loads(response.read(8192))["error"]["message"]
                    if isinstance(message, str):
                        message = message.casefold()
                        if "credit" in message or "balance" in message:
                            return "key_credit"
                except (ValueError, KeyError, TypeError):
                    pass
            return {200: "key_verified", 401: "key_unauthorized", 402: "key_credit",
                    403: "key_permission", 429: "key_rate_limit"}.get(response.status, "key_verify_failed")
    except (OSError, http.client.HTTPException):
        return "key_network"
    finally:
        connection.close()
