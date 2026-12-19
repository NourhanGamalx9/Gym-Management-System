"""Small security helpers: secret key storage and safe redirects."""
import secrets
from pathlib import Path
from urllib.parse import urljoin, urlparse

from flask import request


def load_secret_key(key_file):
    """Return the key used to sign session cookies.

    The key is generated randomly the first time the app starts and saved in
    instance/secret.key. Nothing is hard-coded in the source, and users stay
    logged in across restarts of the server.
    """
    key_file = Path(key_file)
    if key_file.exists():
        key = key_file.read_text(encoding="utf-8").strip()
        if key:
            return key
    key = secrets.token_hex(32)
    key_file.parent.mkdir(parents=True, exist_ok=True)
    key_file.write_text(key, encoding="utf-8")
    return key


def is_safe_redirect_url(target):
    """True only for a local path such as /members (stops open-redirect attacks).

    After login we may redirect to ?next=... . If that value pointed to another
    website, an attacker could send people there via our login page.
    """
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return False
    absolute = urlparse(urljoin(request.host_url, target))
    return absolute.netloc == urlparse(request.host_url).netloc
