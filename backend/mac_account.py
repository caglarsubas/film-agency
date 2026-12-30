"""Only account metadata crosses the macOS Keychain helper boundary."""
from decimal import Decimal
import os
from pathlib import Path
import subprocess
import sys

from backend import provider_http

APP = Path.home() / "FilmAgencyData" / "Pictal Access.app"
PATHS = {"brioi": "/v1/models", "loopling": "/v1/me"}


def reader(provider):
    public = provider_http.reader(provider)

    def get(path, *, authenticated):
        if authenticated is False:
            return public(path, authenticated=False)
        if authenticated is not True or provider not in PATHS or path != PATHS[provider]:
            raise ValueError("unsupported_read")
        if sys.platform != "darwin" or not APP.is_dir():
            raise ValueError("not_configured")
        exe = APP / "Contents/MacOS/Pictal Access"
        try:
            for target in (APP, exe):
                info = target.lstat()
                if target.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o022:
                    raise ValueError("unavailable")
            child = subprocess.run([exe, "--read", provider], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, timeout=25, cwd=APP, env={"PATH": "/usr/bin:/bin"})
        except (OSError, subprocess.TimeoutExpired):
            raise ValueError("unavailable") from None
        if child.returncode == 2:
            raise ValueError("not_configured")
        if child.returncode or not 0 < len(child.stdout) <= 1024:
            raise ValueError("unavailable")
        data = provider_http.parse(child.stdout)
        if data.get("error") == "unauthorized":
            raise ValueError("unauthorized")
        if "error" in data:
            raise ValueError("invalid_response")
        # Foundation can serialize a binary64 tier multiplier with 17 digits.
        # Recover its shortest round-trip decimal only on this native boundary.
        # Prices themselves are always parsed directly from the tariff with Decimal.
        tier = data.get("volume_tier")
        if provider == "loopling" and type(tier) is dict:
            ratio = tier.get("multiplier")
            if type(ratio) is Decimal and 0 < ratio <= 1 and Decimal(format(float(ratio), ".17g")) == ratio:
                tier["multiplier"] = Decimal(str(float(ratio)))
        return data
    return get
