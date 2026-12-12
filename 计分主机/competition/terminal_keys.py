"""Persistent terminal credentials. Each binding has its own random secret."""
import hashlib
import hmac
import secrets
from django.utils.crypto import salted_hmac


def short_digest(code):
    return salted_hmac("aerial-terminal-code", code, algorithm="sha256").hexdigest()


def code_for(seed):
    bits = hmac.digest(bytes.fromhex(seed), b"join-code", "sha256")
    return f"{int.from_bytes(bits, 'big') % 100_000_000:08d}"


def direct_token(pk, seed):
    return f"{pk}." + hmac.new(bytes.fromhex(seed), b"direct-link", hashlib.sha256).hexdigest()[:32]


def allocate(model):
    while True:
        seed = secrets.token_hex(32)
        digest = short_digest(code_for(seed))
        if not model.objects.filter(short_digest=digest).exists() and not model.objects.filter(code_digest=digest).exists():
            return seed, digest
