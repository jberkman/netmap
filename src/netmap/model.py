"""Turns UniFi's answers into the items, warnings and lists that the page shows."""

import ipaddress
import re
from dataclasses import asdict, dataclass
from itertools import pairwise
from typing import Any

from netmap.settings import MAC

GATEWAY_TYPES = frozenset(("udm", "ugw", "uxg", "ucg"))
BANDS = {"ng": "2.4 GHz", "na": "5 GHz", "6e": "6 GHz"}
DOWN_SECONDS = 7 * 24 * 60 * 60
# Makers of virtual network cards: Proxmox, QEMU, VMware, VirtualBox, Hyper-V, Xen, Parallels.
VIRTUAL_MACS = (
    "bc:24:11",
    "52:54:00",
    "00:0c:29",
    "00:50:56",
    "08:00:27",
    "00:15:5d",
    "00:16:3e",
    "00:1c:42",
)
# The first icon with a word in the text is used, so narrow meanings come first.
ICON_WORDS = (
    ("cam", "camera cam doorbell"),
    ("spk", "homepod homepods sonos speaker chime echo soundbar"),
    ("tv", "tv apple-tv appletv roku chromecast television hdhomerun hdhr tuner"),
    ("ph", "iphone phone android pixel galaxy ipad tablet handset smartphone"),
    (
        "ws",
        "macbook mac imac laptop desktop pc workstation thinkpad dock computer notebook",
    ),
    ("srv", "server pve proxmox nas synology kvm vm hypervisor"),
    (
        "sen",
        "awair sensor ting thermostat ecobee roomba vacuum matic plug scale hood smart printer iot",
    ),
)


@dataclass
class Item:
    """One thing on the map."""

    id: str
    kind: str
    name: str
    icon: str
    type: str
    ip: str
    vlan: int | None
    parent: str | None
    port: int | None
    radio: bool
    detail: str
    up: bool


@dataclass
class Network:
    """One of UniFi's networks."""

    id: str
    name: str
    vlan: int
    address: str
    subnet: ipaddress.IPv4Network | ipaddress.IPv6Network | None


def text(entry: dict[str, Any], *names: str) -> str:
    """The first of the fields that is a string with something in it."""
    for name in names:
        value = entry.get(name)
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())
    return ""


def number(entry: dict[str, Any], *names: str) -> int | None:
    """The first of the fields that is a whole number, or the digits of one."""
    for name in names:
        value = entry.get(name)
        if isinstance(value, bool):
            continue
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str) and re.fullmatch(r"[0-9]{1,15}", value):
            return int(value)
        if isinstance(value, int):
            return value
    return None


def mac_of(entry: dict[str, Any], *names: str) -> str | None:
    """The first of the fields that is a MAC address, in lower case."""
    for name in names:
        value = text(entry, name).lower().replace("-", ":")
        if MAC.fullmatch(value):
            return value
    return None


def part(entry: dict[str, Any], name: str) -> dict[str, Any]:
    """A field that is itself a group of fields."""
    value = entry.get(name)
    return value if isinstance(value, dict) else {}


def entries(answer: Any) -> list[dict[str, Any]]:
    """The entries of a list that are groups of fields."""
    return (
        [entry for entry in answer if isinstance(entry, dict)]
        if isinstance(answer, list)
        else []
    )


def speed_name(megabits: int | None) -> str:
    """How a cable's speed is written on the map."""
    if not megabits or megabits < 0:
        return ""
    if megabits < 1000:
        return "FE" if megabits == 100 else f"{megabits} Mbps"
    return "GbE" if megabits == 1000 else f"{megabits / 1000:g} GbE"


def read_networks(answer: Any) -> list[Network]:
    """The networks inside the home, not those towards the internet."""
    networks = []
    for entry in entries(answer):
        if text(entry, "purpose") in ("wan", "site-vpn", "vpn-client"):
            continue
        address, subnet = "", None
        try:
            interface = ipaddress.ip_interface(text(entry, "ip_subnet"))
            address, subnet = str(interface.ip), interface.network
        except ValueError:
            pass
        vlan = number(entry, "vlan")
        # A remote access network has no VLAN and is not the default one.
        if vlan is None and text(entry, "purpose") == "remote-user-vpn":
            continue
        name = text(entry, "name") or f"VLAN {vlan or 1}"
        networks.append(Network(text(entry, "_id"), name, vlan or 1, address, subnet))
    return networks


def vlan_of_address(ip: str, networks: list[Network]) -> int | None:
    """The VLAN whose subnet holds the address."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return None
    for network in networks:
        if network.subnet is not None and address in network.subnet:
            return network.vlan
    return None


def vlan_of_client(entry: dict[str, Any], networks: list[Network]) -> int | None:
    """The network the client was put on, else its number, else the subnet of its address."""
    by_id = {network.id: network.vlan for network in networks if network.id}
    chosen = text(entry, "network_id", "last_connection_network_id")
    if entry.get("virtual_network_override_enabled") is True:
        chosen = text(entry, "virtual_network_override_id") or chosen
    if chosen in by_id:
        return by_id[chosen]
    vlan = number(entry, "vlan")
    if vlan is not None and 0 < vlan < 4095:
        return vlan
    return vlan_of_address(text(entry, "ip", "last_ip"), networks)


class Fingerprints:
    """UniFi's list of what a client's fingerprint number means."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer if isinstance(answer, dict) else {}

    def describe(self, client: dict[str, Any]) -> tuple[str, str]:
        """The product's name, and its family and type as one text."""
        chosen = number(client, "dev_id_override")
        if chosen is None:
            chosen = number(client, "dev_id")
        entry = part(part(self.answer, "dev_ids"), str(chosen))
        kinds = [
            text(part(self.answer, f"{name}_ids"), str(entry.get(f"{name}_id")))
            for name in ("family", "dev_type")
        ]
        return text(entry, "name"), " ".join(kinds)


def icon_from_words(words: str) -> str:
    """The icon that a name or description suggests, or nothing."""
    parts = re.findall(r"[a-z]+", words.lower())
    # Two neighbouring words are also tried as one, for names such as "Apple TV".
    found = set(parts) | {f"{first}-{second}" for first, second in pairwise(parts)}
    for icon, known in ICON_WORDS:
        if found & set(known.split()):
            return icon
    return ""


def device_icon(entry: dict[str, Any], kind: str) -> str:
    """The icon for a piece of UniFi equipment."""
    if kind == "gateway":
        return "gw"
    # Smart power strips and plugs call themselves access points.
    if re.match(r"UP[0-9]|USPP|USPR", text(entry, "model").upper()):
        return "box"
    return {"usw": "sw", "uap": "ap"}.get(text(entry, "type"), "box")


def is_modem(entry: dict[str, Any]) -> bool:
    """Whether it is a UniFi cable modem, which is on the internet's side of the gateway."""
    return text(entry, "type") == "uci" or text(entry, "model").upper().startswith(
        "UCI"
    )


def is_virtual(mac: str) -> bool:
    """Whether the address belongs to a virtual machine, as far as an address can tell."""
    return mac.startswith(VIRTUAL_MACS) or bool(int(mac[:2], 16) & 2)


def read_devices(answer: Any, networks: list[Network]) -> dict[str, Item]:
    """The UniFi equipment by MAC address, with exactly one gateway if there is any."""
    found = {}
    for entry in entries(answer):
        mac = mac_of(entry, "mac")
        if mac is not None:
            found.setdefault(mac, entry)
    gateways = [
        mac for mac, entry in found.items() if text(entry, "type") in GATEWAY_TYPES
    ]
    gateway = min(
        gateways, key=lambda mac: (number(found[mac], "state") != 1, mac), default=None
    )
    items = {}
    for mac, entry in found.items():
        kind = "gateway" if mac == gateway else "device"
        if kind == "device" and is_modem(entry):
            kind = "modem"
        uplink = part(entry, "uplink")
        if mac_of(uplink, "uplink_mac", "ap_mac") is None:
            uplink = part(entry, "last_uplink")
        radio = text(uplink, "type") == "wireless"
        ip = text(entry, "ip")
        if kind == "gateway":
            uplink, radio = part(entry, "uplink"), False
            own = [
                network.address
                for network in networks
                if network.vlan == 1 and network.address
            ]
            ip = own[0] if own else ip
        elif kind == "modem":
            uplink, radio = {}, False
        detail = "meshing" if radio else speed_name(number(uplink, "speed"))
        model = text(entry, "model") or "UniFi device"
        items[mac] = Item(
            id=mac,
            kind=kind,
            name=text(entry, "name") or mac,
            icon=device_icon(entry, kind),
            type=f"{model} cable modem" if kind == "modem" else model,
            ip=ip,
            vlan=vlan_of_address(ip, networks),
            parent=mac_of(uplink, "uplink_mac", "ap_mac"),
            port=None if radio else number(uplink, "uplink_remote_port"),
            radio=radio,
            detail=text(entry, "isp_name") if kind == "modem" else detail,
            up=number(entry, "state") == 1,
        )
    put_gateway_behind_modem(items)
    return items


def put_gateway_behind_modem(items: dict[str, Item]) -> None:
    """Connects the gateway to its modem. Without one, the gateway hangs on nothing."""
    modems = [item for item in items.values() if item.kind == "modem"]
    for item in items.values():
        if item.kind != "gateway":
            continue
        # UniFi may name something inside the home here, so only a modem is believed.
        if item.parent not in {modem.id for modem in modems}:
            if item.parent in items or not modems:
                item.detail = ""
            item.port = None
            modems.sort(key=lambda modem: (not modem.up, modem.id))
            item.parent = modems[0].id if modems else None


def read_client(
    mac: str, entry: dict[str, Any], networks: list[Network], fingerprints: Fingerprints
) -> Item:
    """One connected client."""
    product, kinds = fingerprints.describe(entry)
    names = " ".join(text(entry, name) for name in ("name", "hostname"))
    radio = entry.get("is_wired") is False or (
        entry.get("is_wired") is not True and mac_of(entry, "ap_mac") is not None
    )
    if radio:
        parent, port = mac_of(entry, "ap_mac"), None
        band = BANDS.get(text(entry, "radio"), "")
        detail = ", ".join(filter(None, (text(entry, "essid"), band)))
    else:
        parent, port = mac_of(entry, "sw_mac"), number(entry, "sw_port")
        detail = speed_name(number(entry, "wired_rate_mbps"))
    icon = icon_from_words(names) or icon_from_words(f"{product} {kinds}")
    return Item(
        id=mac,
        kind="client",
        name=text(entry, "name", "hostname") or mac,
        icon=icon or "box",
        type=product or kinds.strip() or text(entry, "oui") or "not known",
        ip=text(entry, "ip"),
        vlan=vlan_of_client(entry, networks),
        parent=parent,
        port=port,
        radio=radio,
        detail=detail,
        up=True,
    )


def use_topology(items: dict[str, Item], answer: Any) -> None:
    """Fills in connections that only UniFi's own map knows."""
    edges = answer.get("edges") if isinstance(answer, dict) else None
    for edge in entries(edges):
        child = items.get(mac_of(edge, "downlinkMac") or "")
        parent = mac_of(edge, "uplinkMac")
        if child is None or child.kind in ("gateway", "modem") or child.parent in items:
            continue
        if parent in items and parent != child.id:
            child.parent = parent
            child.radio = text(edge, "type").upper() == "WIRELESS"
            child.port = None if child.radio else number(edge, "uplinkPortNumber")


def put_behind_devices(items: dict[str, Item]) -> None:
    """Moves a client on another device's port to that device, which it is really behind."""
    plugged = {
        (item.parent, item.port): item.id
        for item in items.values()
        if item.kind == "device" and item.port is not None
    }
    for item in items.values():
        device = plugged.get((item.parent, item.port))
        if item.kind == "client" and device is not None:
            item.parent, item.port = device, None


def put_guests_under_hosts(items: dict[str, Item]) -> None:
    """Puts virtual machines under the only real machine on their port."""
    ports: dict[tuple[str | None, int], list[Item]] = {}
    for item in items.values():
        if item.kind == "client" and item.port is not None and item.parent in items:
            ports.setdefault((item.parent, item.port), []).append(item)
    for sharing in ports.values():
        real = [item for item in sharing if not is_virtual(item.id)]
        if len(real) == 1:
            for item in sharing:
                if item is not real[0]:
                    item.parent, item.port = real[0].id, None


def warnings_about(items: dict[str, Item], unreadable: int) -> list[str]:
    """What deserves a look."""
    warnings = []
    addresses: dict[str, list[str]] = {}
    for item in items.values():
        if item.kind != "client" and not item.up:
            warnings.append(f"{item.name}: offline")
        if item.kind == "client" and not item.ip:
            warnings.append(f"{item.name}: connected, but has no address")
        if item.up and item.ip:
            addresses.setdefault(item.ip, []).append(item.name)
    for ip, names in addresses.items():
        if len(names) > 1:
            warnings.append(f"{ip}: used by {' and '.join(sorted(names))}")
    if unreadable:
        warnings.append(f"{unreadable} left out, because UniFi gave no MAC address")
    return sorted(warnings)


def known_but_down(
    answer: Any, items: dict[str, Item], networks: list[Network], now: float
) -> list[dict[str, Any]]:
    """Known clients of the last week that are not connected, the latest first."""
    names = {network.vlan: network.name for network in networks}
    down = {}
    for entry in entries(answer):
        mac = mac_of(entry, "mac")
        seen = number(entry, "last_seen")
        fixed = entry.get("use_fixedip") is True
        name = text(entry, "name", "hostname")
        if mac is None or mac in items or seen is None or now - seen > DOWN_SECONDS:
            continue
        if name or fixed:
            vlan = vlan_of_client(entry, networks)
            ip = (text(entry, "fixed_ip") if fixed else "") or text(
                entry, "last_ip", "ip"
            )
            network = names.get(vlan, "") if vlan is not None else ""
            down[mac] = {
                "name": name or mac,
                "ip": ip,
                "network": network,
                "seen": seen,
            }
    return sorted(down.values(), key=lambda entry: (-entry["seen"], entry["name"]))


def build(answers: dict[str, Any], icons: dict[str, str], now: float) -> dict[str, Any]:
    """The whole map as plain data. One bad entry never loses the others."""
    networks = read_networks(answers.get("networks"))
    items = read_devices(answers.get("devices"), networks)
    fingerprints = Fingerprints(answers.get("fingerprints"))
    unreadable = 0
    for source in ("devices", "clients"):
        answer = answers.get(source)
        usable = [
            entry for entry in entries(answer) if mac_of(entry, "mac") is not None
        ]
        unreadable += len(answer) - len(usable) if isinstance(answer, list) else 0
        if source == "clients":
            for entry in usable:
                mac = mac_of(entry, "mac") or ""
                if mac not in items:
                    items[mac] = read_client(mac, entry, networks, fingerprints)
    use_topology(items, answers.get("topology"))
    put_behind_devices(items)
    put_guests_under_hosts(items)
    for mac, icon in icons.items():
        if mac in items:
            items[mac].icon = icon
    used = {item.vlan for item in items.values() if item.vlan is not None}
    names = {network.vlan: network.name for network in reversed(networks)}
    return {
        "items": [asdict(items[mac]) for mac in sorted(items)],
        "vlans": [{"id": vlan, "name": names.get(vlan, "")} for vlan in sorted(used)],
        "warnings": warnings_about(items, unreadable),
        "down": known_but_down(answers.get("known"), items, networks, now),
    }
