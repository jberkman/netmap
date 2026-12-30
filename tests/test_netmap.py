"""Tests of the Python part, from the requirements. Run: python3 -m unittest discover tests"""

import http.client
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

import invented
from stand_in import KEY, PATHS, StandIn

from netmap import gateway, main, model, server
from netmap.problem import Problem
from netmap.settings import Settings, read_key, read_settings


def build(answers, icons=None):
    found = model.build(answers, icons or {}, invented.NOW)
    json.dumps(found)
    return found, {item["name"]: item for item in found["items"]}


class Model(unittest.TestCase):
    def test_home(self):
        found, items = build(invented.home())
        self.assertEqual(len(found["items"]), 16 + 40)
        self.assertEqual(len({item["id"] for item in found["items"]}), 56)
        names = {item["id"]: item["name"] for item in found["items"]}
        for name, parent, port, vlan in (
            ("lobby-core", "lobby-gateway", 11, 1),
            ("studio-ap", "studio-switch", 8, 1),
            ("boathouse-ap", "studio-ap", None, 1),
            ("weather-tuner", "boathouse-switch", 2, 48),
            ("stage-amplifier", "stage-switch", 2, 48),
            ("oak-server", "tower-switch", 24, 1),
            ("library", "oak-server", None, 24),
            ("village-newsletter", "oak-server", None, 60),
            ("oak-console", "tower-switch", 12, 72),
            ("loom-sensor", "studio-ap", None, None),
        ):
            item = items[name]
            self.assertEqual(
                (names[item["parent"]], item["port"]), (parent, port), name
            )
            if vlan:
                self.assertEqual(item["vlan"], vlan, name)
        self.assertEqual(items["lobby-gateway"]["ip"], "10.9.0.1")
        self.assertEqual(
            (items["lobby-gateway"]["kind"], items["lobby-gateway"]["parent"]),
            ("gateway", items["lobby-modem"]["id"]),
        )
        self.assertTrue(items["boathouse-ap"]["radio"])
        self.assertEqual(items["lobby-core"]["detail"], "10 GbE")
        self.assertEqual(items["garden-ap"]["detail"], "2.5 GbE")
        self.assertFalse(items["tower-battery"]["up"])
        self.assertEqual([v["id"] for v in found["vlans"]], [1, 12, 24, 36, 48, 60, 72])
        self.assertEqual(
            found["warnings"],
            [
                "bc:24:11:00:00:06: connected, but has no address",
                "tower-battery: offline",
            ],
        )
        self.assertEqual(
            [(d["name"], d["ip"], d["network"]) for d in found["down"]],
            [("old-laptop", "10.9.12.200", "House")],
        )

    def test_modem_is_between_the_internet_and_the_gateway(self):
        answers = invented.home()
        _, items = build(answers)
        gate, box = items["lobby-gateway"], items["lobby-modem"]
        self.assertEqual(
            (gate["parent"], gate["port"], gate["detail"]), (box["id"], 1, "2.5 GbE")
        )
        self.assertEqual(
            (box["kind"], box["parent"], box["type"], box["detail"]),
            ("modem", None, "UCI cable modem", "Paper Kite Cable"),
        )
        # UniFi may put the modem below the gateway, or name a switch as the gateway's uplink.
        core = items["lobby-core"]["id"]
        answers["devices"][-1]["uplink"] = {"uplink_mac": gate["id"]}
        answers["devices"][0]["uplink"]["uplink_mac"] = core
        answers["topology"] = {
            "edges": [{"uplinkMac": gate["id"], "downlinkMac": box["id"]}]
        }
        _, items = build(answers)
        gate = items["lobby-gateway"]
        self.assertEqual(
            (gate["parent"], gate["port"], gate["detail"]), (box["id"], None, "")
        )
        self.assertIsNone(items["lobby-modem"]["parent"])
        # Without a modem, the gateway is on the internet itself.
        del answers["devices"][-1]
        _, items = build(answers)
        self.assertIsNone(items["lobby-gateway"]["parent"])

    def test_icons(self):
        _, items = build(invented.home(), {"00:bb:00:00:00:03": "spk"})
        for name, icon in (
            ("lobby-gateway", "gw"),
            ("lobby-core", "sw"),
            ("garden-ap", "ap"),
            ("lobby-power", "box"),
            ("Gate Doorbell", "cam"),
            ("lounge-television", "tv"),
            ("ada-phone", "ph"),
            ("ada-laptop", "ws"),
            ("weather-tuner", "tv"),
            ("stage-amplifier", "spk"),
            ("Lantern 4", "box"),
            ("loom-sensor", "sen"),
            ("oak-server", "srv"),
        ):
            self.assertEqual(items[name]["icon"], icon, name)
        self.assertEqual(model.icon_from_words("base camp 7"), "")
        self.assertEqual(items["weather-tuner"]["type"], "Box 5")

    def test_topology_fills_gaps_only(self):
        answers = invented.home()
        answers["clients"].append(
            {"mac": "00:bb:00:00:09:01", "name": "vm", "is_wired": True}
        )
        answers["topology"] = {
            "edges": [
                {
                    "uplinkMac": "00:BB:00:00:00:04",
                    "downlinkMac": "00:bb:00:00:09:01",
                    "type": "WIRED",
                },
                {
                    "uplinkMac": "00:bb:00:00:00:04",
                    "downlinkMac": "00:bb:00:00:00:03",
                    "type": "WIRED",
                },
                {"uplinkMac": "00:bb:00:00:00:04", "downlinkMac": "00:aa:00:00:00:01"},
                None,
                {"uplinkMac": 4},
            ]
        }
        _, items = build(answers)
        self.assertEqual(items["vm"]["parent"], "00:bb:00:00:00:04")
        self.assertEqual(items["stage-amplifier"]["parent"], "00:aa:00:00:00:06")
        self.assertEqual(items["lobby-gateway"]["parent"], items["lobby-modem"]["id"])

    def test_client_on_the_port_of_a_device_is_behind_it(self):
        answers = invented.home()
        answers["clients"].append(
            invented.client("00:bb:00:00:09:02", "hidden", 12, 9, 5, 7)
        )
        _, items = build(answers)
        self.assertEqual(
            (items["hidden"]["parent"], items["hidden"]["port"]),
            ("00:aa:00:00:00:09", None),
        )

    def test_two_real_machines_on_a_port_are_not_guests(self):
        answers = invented.home()
        answers["clients"].append(
            invented.client("00:bb:00:00:09:03", "second", 12, 9, 5, 24)
        )
        _, items = build(answers)
        self.assertEqual(
            (items["library"]["parent"], items["library"]["port"]),
            ("00:aa:00:00:00:05", 24),
        )

    def test_override_and_subnet_give_the_vlan(self):
        answers = invented.home()
        base = {"is_wired": False, "ap_mac": "00:aa:00:00:00:07"}
        answers["clients"] += [
            base
            | {
                "mac": "00:bb:00:00:09:04",
                "name": "a",
                "network_id": "net12",
                "virtual_network_override_enabled": True,
                "virtual_network_override_id": "net60",
            },
            base | {"mac": "00:bb:00:00:09:05", "name": "b", "ip": "10.9.36.250"},
            base | {"mac": "00:bb:00:00:09:06", "name": "c", "vlan": "123"},
        ]
        _, items = build(answers)
        self.assertEqual([items[name]["vlan"] for name in "abc"], [60, 36, 123])

    def test_wrong_fields_lose_nothing_else(self):
        odd = [
            None,
            5,
            "x",
            [],
            {},
            True,
            1.5,
            -1,
            10**30,
            {"a": 1},
            "\x00\ud800",
            1e308,
            float("inf"),
        ]
        plain = invented.home()
        count = len(build(plain)[0]["items"])
        for source in ("devices", "clients", "known", "networks"):
            for field in sorted({name for entry in plain[source] for name in entry}):
                for value in odd:
                    answers = invented.home()
                    entry = next(
                        entry for entry in reversed(answers[source]) if field in entry
                    )
                    entry[field] = value
                    found, _ = build(answers)
                    lost = field == "mac" and source in ("devices", "clients")
                    self.assertEqual(
                        len(found["items"]), count - lost, (source, field, value)
                    )
        for value in odd:
            answers = invented.home() | {
                "topology": value,
                "fingerprints": {"dev_ids": value, "family_ids": value},
            }
            answers["devices"][3]["uplink"] = value
            answers["clients"].append(value)
            self.assertEqual(len(build(answers)[0]["items"]), count)

    def test_empty(self):
        for answers in (
            {},
            {name: [] for name in PATHS.values()},
            {"devices": invented.home()["devices"][:1]},
        ):
            build(answers)

    def test_duplicates(self):
        answers = invented.home()
        answers["clients"].append(answers["clients"][0] | {"mac": "00-BB-00-00-00-01"})
        answers["clients"].append({"mac": "00:aa:00:00:00:02", "name": "also a device"})
        self.assertEqual(len(build(answers)[0]["items"]), 56)
        answers["clients"].append(
            invented.client("00:bb:00:00:09:09", "copy", 12, 23, 4, 5)
        )
        self.assertIn(
            "10.9.12.23: used by copy and drawing-desk", build(answers)[0]["warnings"]
        )


class InFolder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def write(self, name, content, mode=0o600):
        path = self.folder / name
        path.write_text(content)
        path.chmod(mode)
        return path


class Files(InFolder):
    def test_key(self):
        self.assertEqual(read_key(self.write("key", f" {KEY}\n")), KEY)
        for content, mode in (
            (KEY, 0o640),
            (KEY, 0o604),
            ("", 0o600),
            ("a b", 0o600),
            ("a\nb", 0o600),
            ("é", 0o600),
        ):
            with self.assertRaises(Problem):
                read_key(self.write("key", content, mode))
        for path in (self.folder, self.folder / "none"):
            with self.assertRaises(Problem):
                read_key(path)

    def test_settings(self):
        good = f'gateway="10.0.0.1"\nfingerprint="{"AB:" * 31}AB"\nkey_file="k"\n'
        settings = read_settings(
            self.write("s", good + '[icons]\n"AA:bb:CC:00:11:22"="tv"'), True
        )
        self.assertEqual(
            (settings.fingerprint, settings.icons),
            ("ab" * 32, {"aa:bb:cc:00:11:22": "tv"}),
        )
        for bad in (
            "x",
            "color=1",
            "port=true",
            "port=0",
            "port=65536",
            'port="1"',
            'site="a/b"',
            'site=""',
            'listen=""',
            "names=[1]",
            '[icons]\n"zz"="tv"',
            '[icons]\n"aa:bb:cc:00:11:22"="cat"',
            '[icons]\n"aa:bb:cc:00:11:22"=[1]',
        ):
            with self.assertRaises(Problem, msg=bad):
                read_settings(self.write("s", good + bad), True)
        for missing in ("gateway", "fingerprint", "key_file"):
            lines = [line for line in good.splitlines() if not line.startswith(missing)]
            with self.assertRaises(Problem):
                read_settings(self.write("s", "\n".join(lines)), True)
        with self.assertRaises(Problem):
            read_settings(self.write("s", good.replace("10.0.0.1", "a b")), True)

    def test_mistakes_give_one_line_and_exit_code_1(self):
        environment = os.environ | {
            "PYTHONPATH": str(ROOT / "src"),
            "HOME": str(self.folder),
        }
        for arguments in (
            [],
            ["--settings", "none"],
            ["--from", "none"],
            ["fingerprint", "127.0.0.1:1"],
            ["fingerprint", ".."],
            ["fingerprint", "a:b"],
            ["fingerprint", ""],
            ["setup", "127.0.0.1:1"],
        ):
            done = subprocess.run(
                [sys.executable, "-m", "netmap", *arguments],
                env=environment,
                cwd=self.folder,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(
                (done.returncode, done.stderr.count("\n"), done.stdout),
                (1, 1, ""),
                (arguments, done.stderr),
            )


class WithGateway(InFolder):
    def setUp(self):
        super().setUp()
        self.stand_in = StandIn(invented.home(), self.folder)
        self.addCleanup(self.stand_in.close)
        self.host = f"127.0.0.1:{self.stand_in.port}"
        self.settings = Settings(
            gateway=self.host, fingerprint=gateway.fingerprint(self.host), port=0
        )

    def reader(self, key=KEY, **changes):
        settings = Settings(**(vars(self.settings) | changes))
        return server.Reader(gateway.Gateway(settings, key), settings)

    def test_only_the_six_reads(self):
        reader = self.reader()
        found = reader.map()
        self.assertEqual(len(found["map"]["items"]), 56)
        self.assertIsNone(found["problem"])
        self.assertEqual(
            sorted(self.stand_in.requests), sorted(("GET", path, KEY) for path in PATHS)
        )
        reader.map()
        self.assertEqual(len(self.stand_in.requests), 6)
        reader.tried -= 31
        reader.map()
        self.assertEqual(len(self.stand_in.requests), 11)

    def test_ten_pages_share_one_reading(self):
        self.stand_in.delay = 0.05
        reader = self.reader()
        threads = [threading.Thread(target=reader.map) for _ in range(10)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(self.stand_in.requests), 6)

    def test_changed_certificate_never_sees_the_key(self):
        found = self.reader(fingerprint="0" * 64).map()
        self.assertIn("certificate has changed", found["problem"])
        self.assertEqual(self.stand_in.requests, [])

    def test_failures_keep_the_last_map(self):
        reader = self.reader()
        first = reader.map()
        for name, answer, words in (
            ("devices", (500, b""), "500"),
            ("clients", (200, b"<html>"), "not valid JSON"),
            ("known", (200, b"[" * 100000), "not valid JSON"),
            ("networks", (200, b"3"), "usually"),
            ("devices", (302, b""), "302"),
            ("devices", (200, b'{"data": 5}'), "usually"),
        ):
            self.stand_in.broken = {name: answer}
            reader.tried -= 31
            found = reader.map()
            self.assertIn(words, found["problem"])
            self.assertEqual(
                (found["map"], found["read"]), (first["map"], first["read"])
            )
            count = len(self.stand_in.requests)
            reader.map()
            self.assertEqual(len(self.stand_in.requests), count)
        self.stand_in.broken = {}
        reader.tried -= 31
        self.assertIsNone(reader.map()["problem"])

    def test_optional_answers_may_fail(self):
        self.stand_in.broken = {"topology": (404, b""), "fingerprints": (200, b"no")}
        found = self.reader().map()
        self.assertIsNone(found["problem"])
        self.assertEqual(len(found["map"]["items"]), 56)

    def test_wrong_key_slow_and_gone(self):
        self.assertIn("refused the API key", self.reader(key="wrong").map()["problem"])
        self.stand_in.delay = 1
        with mock.patch.object(gateway, "TIMEOUT_SECONDS", 0.3):
            self.assertIn("timed out", self.reader().map()["problem"])
        self.assertIn(
            "cannot reach", self.reader(gateway="127.0.0.1:1").map()["problem"]
        )

    def test_too_large(self):
        with mock.patch.object(gateway, "LARGEST_ANSWER", 1000):
            self.assertIn("too large", self.reader().map()["problem"])

    def test_save_and_read_back(self):
        answers = gateway.Gateway(self.settings, KEY).read()
        target = self.folder / "deep" / "saved"
        gateway.save(answers, target)
        gateway.save(answers, target)
        for path in target.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn("never-save-this", path.read_text())
        self.assertEqual(build(gateway.Saved(target).read())[0], build(answers)[0])
        (target / "topology.json").unlink()
        gateway.Saved(target).read()
        (target / "devices.json").unlink()
        with self.assertRaises(Problem):
            gateway.Saved(target).read()

    def test_setup(self):
        path = self.folder / "config" / "settings.toml"
        arguments = ["--settings", str(path), "setup", self.host]
        with (
            mock.patch("getpass.getpass", return_value="wrong"),
            mock.patch("sys.stderr", io.StringIO()),
            mock.patch("sys.stdout", io.StringIO()),
        ):
            self.assertEqual(main.main(arguments), 1)
        self.assertFalse(path.exists() or path.with_name("api-key").exists())
        with (
            mock.patch("getpass.getpass", return_value=KEY + "\n"),
            mock.patch("sys.stdout", io.StringIO()) as output,
        ):
            self.assertEqual(main.main(arguments), 0)
        self.assertNotIn(KEY, output.getvalue())
        self.assertEqual(read_key(path.with_name("api-key")), KEY)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        with mock.patch("sys.stderr", io.StringIO()) as errors:
            self.assertEqual(main.main(arguments), 1)
        self.assertIn("exists already", errors.getvalue())

    def test_web_server(self):
        running = server.Server(self.settings, gateway.Gateway(self.settings, KEY))
        running.names = ["map.example"]
        threading.Thread(target=running.serve_forever, daemon=True).start()
        self.addCleanup(running.server_close)
        self.addCleanup(running.shutdown)

        def ask(path, host="127.0.0.1", method="GET"):
            connection = http.client.HTTPConnection(
                "127.0.0.1", running.server_address[1], timeout=5
            )
            connection.request(
                method, path, headers={"Host": host} if host is not None else {}
            )
            response = connection.getresponse()
            body = response.read()
            connection.close()
            return response, body

        for path in (*server.FILES, "/map.json", "/map.json?x"):
            response, body = ask(path)
            self.assertEqual(response.status, 200, path)
            self.assertNotIn(KEY.encode(), body)
            self.assertIn(
                "default-src 'self'", response.headers["Content-Security-Policy"]
            )
            if path != "/map.json" and b"\x00" not in body:
                outside = body.replace(b"http://www.w3.org/2000/svg", b"")
                self.assertNotIn(b"://", outside, path)
        for path in (
            "/none",
            "/../settings.py",
            "/page/../../settings.py",
            "/page.html",
        ):
            self.assertEqual(ask(path)[0].status, 404, path)
        for host, status in (
            ("evil.example", 403),
            ("localhost:1", 200),
            ("map.example", 200),
            ("MAP.example:80", 200),
            ("[::1]:80", 200),
            ("127.0.0.1.evil.example", 403),
            ("", 403),
            ("[", 403),
        ):
            self.assertEqual(ask("/map.json", host)[0].status, status, host)
        self.assertEqual(ask("/", method="POST")[0].status, 501)


if __name__ == "__main__":
    unittest.main()
