# netmap

A live map of a UniFi network, drawn like a monochrome 1980s workstation network monitor. A small Python program reads the UniFi gateway and serves one page. It needs Python 3.11 or later and nothing else.

[![The top of a map of an invented arts centre: a gateway, a backbone, switches and an access point with its clients](docs/arts-centre.png)](docs/arts-centre.png?raw=true)

The networks in these pictures are invented.

| One VLAN | A small network | On a phone |
|---|---|---|
| [![The same map with every device outside one VLAN in grey](docs/vlan.png)](docs/vlan.png?raw=true) | [![Map of a cottage with one switch](docs/cottage.png)](docs/cottage.png?raw=true) | [![The first map on a phone, arranged in a narrow column](docs/phone.png)](docs/phone.png?raw=true) |

It only reads: six GET requests, listed in [gateway.py](src/netmap/gateway.py).

## Set up

1. Make an API key in UniFi. Open Integrations in the left sidebar: the icon of a plug and socket, between the clipboard and the lightning bolt. Other versions of UniFi may have it elsewhere.
2. Run `./netmap setup 10.0.0.1`, with your gateway's address. It asks for the key without showing it, tries it, and saves it in `~/.config/netmap/` for you only.
3. Run `./netmap` and open http://127.0.0.1:8642/.

**A UniFi key can do everything that the account that made it can do.** UniFi is not known to offer a key that only reads. Keep the file private, and delete the key in UniFi if you stop using netmap.

## Settings

In `~/.config/netmap/settings.toml`:

| Setting | Normally | |
|---|---|---|
| `gateway`, `fingerprint`, `key_file` | written by `setup` | The fingerprint is that of the gateway's certificate. If the certificate changes, the key is not sent. `./netmap fingerprint HOST` shows the current one. |
| `site` | `default` | |
| `title` | `home network` | |
| `listen`, `port` | `127.0.0.1`, `8642` | Anyone who can reach another address can see the map. There is no login. |
| `names` | `[]` | Host names the page may be opened by, besides addresses and `localhost` |
| `[icons]` | | An icon for a MAC address, such as `"aa:bb:cc:00:11:22" = "tv"`. Icons: box, sw, gw, ap, ws, tv, srv, ph, spk, sen, cam, cloud, q |

`./netmap save FOLDER` saves UniFi's answers without passwords, and `./netmap --from FOLDER` shows a map of them.

## Test

```
python3 -m unittest discover tests
node --test tests/layout.test.mjs
node --test tests/page.test.cjs
```

The last needs Playwright, and so does `node docs/pictures.cjs`, which makes the pictures above. How it works is in [design.md](design.md).

## License

[MIT](LICENSE), except the VT323 font, which is under the [SIL Open Font License](src/netmap/page/vt323-LICENSE.txt).
