"""An invented network with the shape of a real home, and random ones of any size."""

import random

NOW = 1_800_000_000
NETWORKS = [
    ("Default", None, "10.9.0.1/24"),
    ("House", 12, "10.9.12.1/24"),
    ("Servers", 24, "10.9.24.1/24"),
    ("Sensors", 36, "10.9.36.1/24"),
    ("Media", 48, "10.9.48.1/24"),
    ("Public", 60, "10.9.60.1/24"),
    ("Consoles", 72, "192.168.172.1/24"),
]


def device(
    number,
    name,
    kind,
    model,
    ip,
    parent=None,
    port=None,
    speed=1000,
    radio=False,
    state=1,
):
    entry = {
        "mac": f"00:aa:00:00:00:{number:02x}",
        "name": name,
        "type": kind,
        "model": model,
    }
    entry |= {"ip": ip, "state": state}
    if parent is not None:
        entry["uplink"] = {"uplink_mac": f"00:aa:00:00:00:{parent:02x}", "speed": speed}
        entry["uplink"] |= (
            {"type": "wireless"}
            if radio
            else {"type": "wire", "uplink_remote_port": port}
        )
    return entry


def modem(number, name, provider="Paper Kite Cable"):
    """A UniFi cable modem. UniFi gives it no uplink."""
    entry = device(number, name, "uci", "UCI", "")
    return entry | {"isp_name": provider}


def client(
    mac, name, vlan, host, parent, port=None, radio=None, ssid=None, dev_id=None
):
    where = f"00:aa:00:00:00:{parent:02x}"
    entry = {
        "mac": mac,
        "name": name,
        "network_id": f"net{vlan}",
        "is_wired": radio is None,
    }
    prefix = "192.168.172" if vlan == 72 else f"10.9.{0 if vlan == 1 else vlan}"
    if host:
        entry["ip"] = f"{prefix}.{host}"
    if radio is None:
        entry |= {"sw_mac": where, "sw_port": port, "wired_rate_mbps": 1000}
    else:
        entry |= {"ap_mac": where, "radio": radio, "essid": ssid}
    if dev_id is not None:
        entry["dev_id"] = dev_id
    return entry


def home():
    """Sixteen devices and about fifty clients."""
    devices = [
        device(1, "lobby-gateway", "udm", "UDMPROSE", "203.0.113.9"),
        device(2, "lobby-core", "usw", "USL8A", "10.9.0.2", 1, 11, 10000),
        device(3, "lobby-switch", "usw", "US68P", "10.9.0.3", 2, 1, 10000),
        device(4, "studio-switch", "usw", "US68P", "10.9.0.4", 2, 8, 10000),
        device(5, "tower-switch", "usw", "US624P", "10.9.0.5", 2, 2, 10000),
        device(6, "stage-switch", "usw", "US8", "10.9.0.6", 3, 7),
        device(7, "garden-ap", "uap", "U6ENT", "10.9.0.7", 3, 8, 2500),
        device(8, "studio-ap", "uap", "U6ENT", "10.9.0.8", 4, 8, 2500),
        device(9, "tower-mini", "usw", "US8", "10.9.0.9", 5, 7),
        device(10, "tower-ap", "uap", "U6L", "10.9.0.10", 5, 1),
        device(11, "boathouse-ap", "uap", "U7PG2", "10.9.0.11", 8, radio=True),
        device(12, "boathouse-switch", "usw", "US8P60", "10.9.0.12", 11, 1),
        device(13, "lobby-power", "uap", "UP6", "10.9.0.13", 7, radio=True),
        device(14, "lobby-battery", "uap", "UP6", "10.9.0.14", 7, radio=True),
        device(15, "tower-battery", "uap", "UP6", "10.9.0.15", 10, radio=True, state=0),
        modem(16, "lobby-modem"),
    ]
    # The gateway may name its modem, and gives the speed of the cable to it.
    devices[0]["uplink"] = {
        "uplink_mac": devices[-1]["mac"],
        "uplink_remote_port": 1,
        "speed": 2500,
        "type": "wire",
    }
    clients = [
        client("00:bb:00:00:00:01", "Gate Doorbell", 48, 61, 1, 4),
        client("00:bb:00:00:00:02", "lounge-television", 12, 62, 3, 2),
        client("00:bb:00:00:00:03", "stage-amplifier", 48, 63, 6, 2),
        client("00:bb:00:00:00:04", "drawing-desk", 12, 23, 4, 2),
        client("00:bb:00:00:00:05", "bird-feeder", 48, 64, 4, 6),
        client("00:bb:00:00:00:06", "oak-server", 1, 31, 5, 24),
        client("00:bb:00:00:00:07", "tide-gauge", 48, 65, 5, 5),
        client("00:bb:00:00:00:08", "oak-console", 72, 66, 5, 12),
        client("00:bb:00:00:00:09", "weather-tuner", 48, 67, 12, 2, dev_id=77),
        client("bc:24:11:00:00:01", "library", 24, 41, 5, 24),
        client("bc:24:11:00:00:02", "tape-archive", 24, 42, 5, 24),
        client("bc:24:11:00:00:03", "greenhouse", 24, 43, 5, 24),
        client("bc:24:11:00:00:04", "tunnel", 24, 44, 5, 24),
        client("bc:24:11:00:00:05", "village-newsletter", 60, 45, 5, 24),
        client("bc:24:11:00:00:06", "", 1, None, 5, 24),
    ]
    garden = (
        "Veranda Speaker|pond-sensor|orchard-sensor|hive-scale|hallway-vacuum|sun-dial"
    )
    garden += "|Lantern 4|Lantern 5|Porch Chime"
    studio = (
        "ada-phone|grace-phone|ada-laptop|spare-tablet|Studio Speaker|Loft Speaker|Kiln"
    )
    studio += (
        "|robot-mower|darkroom-sensor|loom-sensor|kiln-sensor|pantry-sensor|cooker-hood"
    )
    studio += "|studio-thermostat|Lantern 6"
    for access_point, names in ((7, garden), (8, studio), (10, "wind-sensor")):
        for i, name in enumerate(names.split("|")):
            vlan = (12, 36, 48)[i % 3]
            mac = f"02:cc:00:00:{access_point:02x}:{i:02x}"
            radio, ssid = ("ng", "HOME-IOT") if i % 2 else ("na", "HOME")
            clients.append(
                client(
                    mac,
                    name,
                    vlan,
                    100 + access_point * 10 + i,
                    access_point,
                    None,
                    radio,
                    ssid,
                )
            )
    known = [dict(entry, last_seen=NOW) for entry in clients]
    known.append(
        {
            "mac": "00:bb:00:00:01:01",
            "name": "old-laptop",
            "last_seen": NOW - 90000,
            "last_ip": "10.9.12.200",
            "last_connection_network_id": "net12",
        }
    )
    known.append(
        {"mac": "00:bb:00:00:01:02", "name": "long-gone", "last_seen": NOW - 700000}
    )
    known.append({"mac": "00:bb:00:00:01:03", "last_seen": NOW - 60})
    return {
        "devices": devices,
        "clients": clients,
        "known": known,
        "networks": networks(),
        "topology": {"edges": []},
        "fingerprints": {
            "dev_ids": {"77": {"name": "Box 5", "family_id": 3, "dev_type_id": 9}},
            "family_ids": {"3": "Smart Home"},
            "dev_type_ids": {"9": "TV Tuner"},
        },
    }


def networks():
    found = [{"_id": "wan", "name": "Internet 1", "purpose": "wan"}]
    for name, vlan, subnet in NETWORKS:
        entry = {
            "_id": f"net{vlan or 1}",
            "name": name,
            "purpose": "corporate",
            "ip_subnet": subnet,
        }
        found.append(
            entry | ({"vlan": vlan} if vlan else {}) | {"x_secret": "never-save-this"}
        )
    return found


def some(seed, device_count, client_count):
    """A random network."""
    chance = random.Random(seed)
    devices = [device(1, "gw", "udm", "UDM", "10.9.0.1")]
    access_points, switches = [], [1]
    for i in range(2, device_count + 1):
        if chance.random() < 0.4:
            radio = bool(access_points) and chance.random() < 0.2
            parent = chance.choice(access_points if radio else switches)
            access_points.append(i)
            devices.append(
                device(
                    i,
                    f"ap-{i}" * chance.randint(1, 4),
                    "uap",
                    "U6",
                    f"10.9.0.{i}",
                    parent,
                    i,
                    radio=radio,
                )
            )
        else:
            devices.append(
                device(
                    i,
                    f"sw-{i}",
                    "usw",
                    "US8",
                    f"10.9.0.{i}",
                    chance.choice(switches[-6:]),
                    i,
                )
            )
            switches.append(i)
    clients = []
    for i in range(client_count):
        radio = bool(access_points) and chance.random() < 0.6
        parent = chance.choice(access_points if radio else switches)
        name = "".join(
            chance.choice("abcdefgh  --MW") for _ in range(chance.randint(0, 40))
        )
        start = chance.choice(("00:bb", "bc:24", "02:cc"))
        mac = f"{start}:{'11' if start == 'bc:24' else '00'}:00:{i // 256:02x}:{i % 256:02x}"
        vlan = chance.choice((1, 12, 36, 72))
        clients.append(
            client(
                mac,
                name,
                vlan,
                2 + i % 250,
                parent,
                chance.choice((None, 3, 4, 60)),
                "ng" if radio else None,
            )
        )
    return {
        "devices": devices,
        "clients": clients,
        "known": [],
        "networks": networks(),
        "topology": {},
        "fingerprints": {},
    }
