"""Render both the loopback app and standalone reports without external resources."""

import base64
import json
import re
import secrets
from functools import lru_cache
from pathlib import Path

from . import __version__

WEB = Path(__file__).parent / "web"


@lru_cache(maxsize=1)
def _assets():
    return {
        "CSS": "\n".join(
            (WEB / name).read_text(encoding="utf-8") for name in ("icons.css", "style.css")
        ),
        "FONT": base64.b64encode((WEB / "dm-sans.woff2").read_bytes()).decode("ascii"),
        "ICONS": base64.b64encode((WEB / "icons.woff2").read_bytes()).decode("ascii"),
        "LICENSES": "\n".join(
            (WEB / name).read_text(encoding="utf-8")
            for name in ("DM-Sans-LICENSE.txt", "Tabler-LICENSE.txt")
        ),
        "JS": (WEB / "app.js").read_text(encoding="utf-8"),
        "ART": base64.b64encode((WEB / "luggage.webp").read_bytes()).decode("ascii"),
        "TEMPLATE": (WEB / "index.html").read_text(encoding="utf-8"),
    }


def render(report: dict | None = None, *, live=False) -> bytes:
    assets = _assets()
    nonce = secrets.token_urlsafe(24)
    private_data = json.dumps(report, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    content = {
        **assets,
        "NONCE": nonce,
        "CONNECT": "'self'" if live else "'none'",
        "MODE": "live" if live else "report",
        "VERSION": __version__,
        "DATA": private_data.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026"),
    }
    page = re.sub(r"@@([A-Z]+)@@", lambda token: content[token[1]], assets["TEMPLATE"])
    return page.encode("utf-8")
