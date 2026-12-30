"""Reads UniFi's answers, from the gateway or from saved files. It never writes to UniFi."""

import hashlib
import hmac
import http.client
import json
import os
import ssl
from pathlib import Path
from typing import Any

from netmap.problem import Problem
from netmap.settings import Settings

SOURCES = {
    "devices": "api/s/{site}/stat/device",
    "clients": "api/s/{site}/stat/sta",
    "known": "api/s/{site}/rest/user",
    "networks": "api/s/{site}/rest/networkconf",
    "topology": "v2/api/site/{site}/topology",
    "fingerprints": "v2/api/fingerprint_devices/0",
}
OPTIONAL = frozenset(("topology", "fingerprints"))
TIMEOUT_SECONDS = 10
LARGEST_ANSWER = 64 * 1024 * 1024

CLIENT_FIELDS = """mac name hostname display_name ip last_ip fixed_ip use_fixedip is_wired sw_mac
sw_port ap_mac network network_id last_connection_network_id last_connection_network_name vlan
virtual_network_override_enabled virtual_network_override_id radio radio_proto channel oui dev_cat
dev_family dev_vendor dev_id dev_id_override os_name wired_rate_mbps last_seen last_uplink_mac
last_uplink_remote_port is_guest essid"""
# UniFi's answers also hold passwords and keys. Only these fields may reach a saved file.
SAVED_FIELDS = {
    "devices": """mac name model type ip state version uplink last_uplink shortname
model_in_lts adopted isp_name""",
    "clients": CLIENT_FIELDS,
    "known": CLIENT_FIELDS,
    "networks": "_id name purpose vlan vlan_enabled ip_subnet enabled",
}
SAVED_UPLINK = """uplink_mac uplink_remote_port type speed port_idx radio ap_mac
uplink_device_name"""


def connect(host: str) -> tuple[http.client.HTTPSConnection, str]:
    """An open connection, and the fingerprint of the certificate at its other end."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    # A gateway signs its own certificate. The caller compares the fingerprint instead.
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    try:
        connection = http.client.HTTPSConnection(
            host, timeout=TIMEOUT_SECONDS, context=context
        )
    except http.client.HTTPException as error:
        raise Problem(f"{host} is not a host name or an address") from error
    # A connection that reopened by itself would not have been compared.
    connection.auto_open = 0
    try:
        connection.connect()
        certificate = connection.sock.getpeercert(binary_form=True)
    except (OSError, UnicodeError) as error:
        connection.close()
        raise Problem(f"cannot reach {host}: {error}") from error
    return connection, hashlib.sha256(certificate or b"").hexdigest()


def fingerprint(host: str) -> str:
    """The SHA-256 fingerprint of the certificate that the host shows."""
    connection, found = connect(host)
    connection.close()
    return found


class Gateway:
    """A UniFi gateway, read with an API key."""

    def __init__(self, settings: Settings, key: str) -> None:
        self.settings = settings
        self.key = key
        self.fingerprints: Any = None

    def read(self) -> dict[str, Any]:
        """Every source's answer. Raises Problem if one that is needed fails."""
        answers = {}
        for name in SOURCES:
            if name == "fingerprints" and self.fingerprints is not None:
                answers[name] = self.fingerprints
                continue
            try:
                answers[name] = self.get(name)
            except Problem:
                if name not in OPTIONAL:
                    raise
                answers[name] = {}
        # The list is large and rarely changes, so one good answer lasts for the whole run.
        if answers["fingerprints"]:
            self.fingerprints = answers["fingerprints"]
        return answers

    def get(self, name: str) -> Any:
        """One source's answer."""
        connection, found = connect(self.settings.gateway)
        try:
            if not hmac.compare_digest(found, self.settings.fingerprint):
                raise Problem(
                    "the gateway's certificate has changed, so the key was not sent. "
                    f"Its fingerprint is now {found}"
                )
            path = "/proxy/network/" + SOURCES[name].format(site=self.settings.site)
            headers = {"X-API-KEY": self.key, "Accept": "application/json"}
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            if response.status in (401, 403):
                raise Problem("the gateway refused the API key")
            if response.status != 200:
                raise Problem(f"the gateway answered {response.status} for {name}")
            body = response.read(LARGEST_ANSWER + 1)
        except (OSError, http.client.HTTPException) as error:
            raise Problem(f"reading {name} from the gateway failed: {error}") from error
        finally:
            connection.close()
        if len(body) > LARGEST_ANSWER:
            raise Problem(f"the gateway's answer for {name} is too large")
        return decode(name, body)


class Saved:
    """Answers saved in a folder by `netmap save`."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def read(self) -> dict[str, Any]:
        """Every source's answer. Raises Problem if a file that is needed is missing or broken."""
        answers = {}
        for name in SOURCES:
            path = self.folder / f"{name}.json"
            if name in OPTIONAL and not path.exists():
                answers[name] = {}
                continue
            try:
                answers[name] = decode(name, path.read_bytes())
            except OSError as error:
                raise Problem(f"cannot read {path}: {error.strerror}") from error
        return answers


def decode(name: str, body: bytes) -> Any:
    """A list for the older addresses, which wrap it in an envelope. Otherwise a dictionary."""
    try:
        answer = json.loads(body)
    except (ValueError, RecursionError) as error:
        raise Problem(f"the answer for {name} is not valid JSON") from error
    if name not in OPTIONAL and isinstance(answer, dict):
        answer = answer.get("data")
    if not isinstance(answer, dict if name in OPTIONAL else list):
        raise Problem(f"the answer for {name} is not what UniFi usually sends")
    return answer


def save(answers: dict[str, Any], folder: Path) -> None:
    """Writes each answer to a file that only its owner can read."""
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        for name, answer in answers.items():
            path = folder / f"{name}.json"
            path.unlink(missing_ok=True)
            opened = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(opened, "w", encoding="utf-8") as file:
                json.dump(reduced(name, answer), file, indent=1)
    except OSError as error:
        raise Problem(f"cannot save in {folder}: {error.strerror}") from error


def reduced(name: str, answer: Any) -> Any:
    """The answer without fields that netmap does not use."""
    if name == "topology":
        edges = answer.get("edges")
        wanted = ("uplinkMac", "downlinkMac", "type", "uplinkPortNumber")
        return {
            "edges": [only(edge, wanted) for edge in edges]
            if isinstance(edges, list)
            else []
        }
    if name == "fingerprints":
        return answer
    entries = [only(entry, SAVED_FIELDS[name].split()) for entry in answer]
    for entry in entries:
        for uplink in ("uplink", "last_uplink"):
            if uplink in entry:
                entry[uplink] = only(entry[uplink], SAVED_UPLINK.split())
    return entries


def only(entry: Any, wanted: list[str] | tuple[str, ...]) -> dict[str, Any]:
    """The wanted fields of an entry."""
    if not isinstance(entry, dict):
        return {}
    return {name: entry[name] for name in wanted if name in entry}
