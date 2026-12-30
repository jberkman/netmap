"""Prints maps as JSON for the page's tests: the invented home, limits and random networks."""

import json
import sys
from itertools import pairwise
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import invented

from netmap.model import build


def edited():
    """The home with a loop, an unknown parent, hostile and long names, and guests of guests."""
    answers = invented.home()
    devices = {entry["name"]: entry for entry in answers["devices"]}
    devices["boathouse-ap"]["uplink"]["uplink_mac"] = devices["boathouse-switch"]["mac"]
    names = [
        "<img src=x onerror=alert(1)>",
        "\"'&amp;</text><script>",
        "😀" * 20,
        "x" * 64,
        "日本語の名前" * 4,
        " ",
        "a\u202eb",
    ]
    for i, name in enumerate(names):
        answers["clients"].append(
            invented.client(
                f"00:bb:00:00:0a:{i:02x}", name, 12, 60 + i, 7, None, "ng", "S"
            )
        )
        answers["clients"].append(
            invented.client(f"00:bb:00:00:0b:{i:02x}", name, 36, 60 + i, 6, i)
        )
    answers["clients"].append(
        {"mac": "00:bb:00:00:0c:01", "name": "lost", "is_wired": True}
    )
    chain = ["00:bb:00:00:00:04", *(f"00:bb:00:00:0d:{i:02x}" for i in range(4))]
    for upper, lower in pairwise(chain):
        answers["clients"].append(
            {"mac": lower, "name": f"nested {lower[-2:]}", "is_wired": True}
        )
        answers["topology"]["edges"].append({"uplinkMac": upper, "downlinkMac": lower})
    return answers


def chain():
    """Five switches in a row, with a client on the last."""
    devices = [invented.device(1, "gw", "udm", "UDM", "10.9.0.1")]
    devices += [
        invented.device(i, f"sw-{i}", "usw", "US8", f"10.9.0.{i}", i - 1, 8)
        for i in range(2, 7)
    ]
    return {
        "devices": devices,
        "clients": [invented.client("00:bb:00:00:00:01", "end", 1, 9, 6, 2)],
        "networks": invented.networks(),
    }


def cottage():
    """A small network: a gateway with its own radio, a switch and a guest."""
    devices = [
        invented.device(1, "cottage", "udm", "UDR", "10.9.0.1"),
        invented.device(2, "shed-switch", "usw", "USMINI", "10.9.0.2", 1, 3),
    ]
    radio = "mo-phone|mo-tablet|porch-sensor|parrot-camera|Radio Speaker"
    cable = "old-television|garage-server|piano-scale"
    clients = [
        invented.client(
            f"00:bb:00:00:01:{i:02x}",
            name,
            (12, 36)[i % 2],
            21 + i,
            1,
            None,
            "na",
            "COTTAGE",
        )
        for i, name in enumerate(radio.split("|"))
    ]
    clients += [
        invented.client(f"00:bb:00:00:02:{i:02x}", name, 12, 51 + i, 2, i + 1)
        for i, name in enumerate(cable.split("|"))
    ]
    clients.append(invented.client("bc:24:11:00:02:01", "recipe-box", 24, 71, 2, 2))
    return {"devices": devices, "clients": clients, "networks": invented.networks()}


def radio_gateway():
    """A gateway with its own radio, cable clients, a small box and no switch."""
    clients = [
        invented.client(
            f"00:bb:00:00:00:{i:02x}", f"c{i}", 1, i, 1, i % 4, "ng" if i % 2 else None
        )
        for i in range(20)
    ]
    return {
        "devices": [invented.device(1, "gw", "udm", "UDR", "10.9.0.1")],
        "clients": clients,
        "networks": invented.networks(),
    }


def modems(count, provider):
    """The cottage with some modems, the first of them offline."""
    answers = cottage()
    for i in range(count):
        entry = invented.modem(20 + i, f"attached-modem-with-long-name-{i}", provider)
        answers["devices"].append(entry | {"state": int(i > 0)})
    return answers


CASES = {
    "home": invented.home(),
    "edited": edited(),
    "chain": chain(),
    "cottage": cottage(),
    "one modem": modems(1, ""),
    "three modems": modems(3, "Paper Kite Cable"),
    "radio gateway": radio_gateway(),
    "modem only": {"devices": [invented.modem(1, "alone")]},
    "empty": {},
    "gateway only": {"devices": invented.home()["devices"][:1]},
    "no gateway": {
        "devices": invented.home()["devices"][1:],
        "clients": invented.home()["clients"],
    },
    "largest": invented.some(1, 40, 300),
}
for seed in range(int(sys.argv[1]) if len(sys.argv) > 1 else 0):
    CASES[f"random {seed}"] = invented.some(seed, 1 + seed % 40, seed * 37 % 301)
print(
    json.dumps(
        {name: build(answers, {}, invented.NOW) for name, answers in CASES.items()}
    )
)
