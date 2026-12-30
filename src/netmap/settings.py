"""Reads the settings file and the API key, and refuses anything doubtful."""

import re
import stat
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from netmap.problem import Problem

ICONS = frozenset(
    (
        "cloud",
        "box",
        "sw",
        "gw",
        "ap",
        "ws",
        "tv",
        "srv",
        "ph",
        "spk",
        "sen",
        "cam",
        "q",
    )
)
MAC = re.compile(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}")


@dataclass
class Settings:
    """What the settings file may contain, with the values used when it does not."""

    gateway: str = ""
    fingerprint: str = ""
    key_file: str = ""
    site: str = "default"
    title: str = "home network"
    listen: str = "127.0.0.1"
    port: int = 8642
    names: list[str] = field(default_factory=list)
    icons: dict[str, str] = field(default_factory=dict)


def read_settings(path: Path, need_gateway: bool) -> Settings:
    """Raises Problem for the first thing wrong with the file."""
    try:
        values = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise Problem(f"cannot read the settings {path}: {error.strerror}") from error
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise Problem(f"the settings {path} are not valid TOML: {error}") from error
    defaults = Settings()
    known = {item.name: type(getattr(defaults, item.name)) for item in fields(Settings)}
    for name, value in values.items():
        if name not in known:
            raise Problem(f'unknown setting "{name}"')
        if type(value) is not known[name]:
            raise Problem(f'the setting "{name}" has the wrong type')
    settings = Settings(**values)
    settings.fingerprint = settings.fingerprint.replace(":", "").lower()
    check(settings, need_gateway)
    settings.icons = {mac.lower(): icon for mac, icon in settings.icons.items()}
    return settings


def check(settings: Settings, need_gateway: bool) -> None:
    """Raises Problem for a value that cannot work."""
    if need_gateway:
        for name in ("gateway", "fingerprint", "key_file"):
            if not getattr(settings, name):
                raise Problem(f'the setting "{name}" is missing')
    if settings.gateway and not re.fullmatch(r"[A-Za-z0-9.-]+", settings.gateway):
        raise Problem('the setting "gateway" must be a host name or an IPv4 address')
    if settings.fingerprint and not re.fullmatch(r"[0-9a-f]{64}", settings.fingerprint):
        raise Problem('the setting "fingerprint" must have 64 hexadecimal digits')
    if not re.fullmatch(r"[A-Za-z0-9_-]+", settings.site):
        raise Problem('the setting "site" may have only letters, digits, - and _')
    if not settings.listen:
        # An empty address would mean every network this computer is on.
        raise Problem('the setting "listen" must not be empty')
    if not 1 <= settings.port <= 65535:
        raise Problem('the setting "port" must be from 1 to 65535')
    if not all(isinstance(name, str) for name in settings.names):
        raise Problem('the setting "names" must be a list of host names')
    for mac, icon in settings.icons.items():
        if not MAC.fullmatch(mac.lower()):
            raise Problem(f'"{mac}" in the icons is not a MAC address')
        if not isinstance(icon, str) or icon not in ICONS:
            raise Problem(
                f'the icon for "{mac}" must be one of {", ".join(sorted(ICONS))}'
            )


def read_key(path: Path) -> str:
    """The API key. Raises Problem if others could read the file."""
    try:
        mode = path.stat().st_mode
        if not stat.S_ISREG(mode):
            raise Problem(f"the key file {path} is not a file")
        if mode & 0o077:
            raise Problem(f"others can read the key file {path}. Run: chmod 600 {path}")
        key = path.read_bytes().strip()
    except OSError as error:
        raise Problem(f"cannot read the key file {path}: {error.strerror}") from error
    # The key goes in a header, where a space or line end would change the request.
    if not re.fullmatch(rb"[!-~]+", key):
        raise Problem(f"the key file {path} must hold one key and nothing else")
    return key.decode("ascii")
