# Design

Developer: Claude (model: claude-opus-5-6) | Customer: Jacob | Date: 2026-12-30
Program: netmap | Language: Python, and JavaScript for the page

**References:** requirements.md in `asp-data/projects/netmap`. Numbers in brackets are requirements.

## Operational: how it is used

| Scenario | Steps |
|---|---|
| Set up | Make an API key in UniFi, save it in a file with mode 600. `netmap fingerprint 10.0.0.1`, compare with the gateway's own certificate, put it in the settings. Start `netmap`, open the address it prints. |
| Daily use | Open the page. Choose a device, a VLAN. It reads again every minute. |
| Gateway restarts | The map stays, the console says since when it is old and why. It recovers without help. |
| Trial and tests | `netmap save FOLDER`, then `netmap --from FOLDER`. |
| Mistakes | A bad setting, an open key file, a used port: one line on standard error, exit code 1. |

## Functional: what each part promises

### settings.py

| Name | Promise |
|---|---|
| `Settings` | gateway, fingerprint, key_file, site (`default`), title (`home network`), listen (`127.0.0.1`), port (8642), names (host names the page may be opened by), icons (MAC to icon name) |
| `read_settings(path, need_gateway)` | Reads TOML. `Problem` for: unreadable, not TOML, an unknown setting, a wrong type, an unknown icon, a port outside 1 to 65535, a site with characters other than letters, digits, `-` and `_`, a fingerprint that is not 64 hex digits (colons allowed), or a missing gateway, fingerprint or key_file when needed |
| `read_key(path)` | The key, without surrounding white space. `Problem` if missing, not a regular file, open to group or others, empty, or not printable ASCII without spaces [2] |

### gateway.py

| Name | Promise |
|---|---|
| `SOURCES` | The six names and paths [1]. `topology` and `fingerprints` are optional: a failure leaves them empty. Fingerprints are read once for each run, because they are large and rarely change. |
| `fingerprint(host)` | SHA-256 of the certificate the host shows, in hex |
| `Gateway.read()` | A dictionary with an answer for each source. For each path: connect, compare the certificate, only then send the GET with the key. The connection never reopens by itself, because that would skip the comparison. Limit 10 seconds for each wait and 64 MB for each answer. `Problem` with a plain message on any failure. Redirects are failures. |
| `Saved.read()` | The same from a folder |
| `save(answers, folder)` | Writes a file for each, readable by the owner only, with only the fields netmap may use. UniFi's network settings hold passwords, which must not end up in a file. |

### model.py

| Name | Promise |
|---|---|
| `build(answers, icons, now)` | The map as plain data: `items`, `vlans`, `warnings`, `down`. Never fails because of one entry [6]: every field goes through a reader that gives a default for a wrong type. An entry without a MAC is left out and counted in a warning. The same MAC twice in the clients is shown once, and a client that is also a device is shown as the device [8]. |

An item: `id` (MAC, lower case), `kind` (gateway, modem, device, client), `name`, `icon`, `type`, `ip`, `vlan` (number or null), `parent` (MAC or null), `port` (number or null), `radio` (true or false), `speed`, `up`.

- **Name:** name, else hostname, else MAC.
- **Gateway:** the first device of type udm, ugw, uxg or ucg, by MAC order, online ones first. Its own uplink is believed only when it names a modem, because UniFi can name a switch inside the home there. Its address is its own in the network without a VLAN number, because UniFi reports its internet address.
- **Modem:** a UniFi cable modem (type `uci`). UniFi gives it no uplink, so it has no parent, and the gateway's parent is the modem. Its provider's name goes on the cloud.
- **Device's parent:** `uplink.uplink_mac`, or `last_uplink` when that is missing. Port from `uplink_remote_port`. Radio when the type is `wireless`. If there is none, the topology.
- **Client's parent:** wired: `sw_mac` and `sw_port`. Wireless: `ap_mac`, with the band. If there is none, the topology, where the parent may be another client.
- **Behind a device:** a client on a port that another UniFi device plugs into is put on that device, with no port.
- **Guests:** clients alone together on one port, of which exactly one has a real MAC and the others virtual ones (a known maker's prefix, or the locally administered bit), are put under the real one.
- **VLAN:** a client's network id, else its VLAN number, else the subnet that holds its address. A device: the subnet that holds its address.
- **Icon:** the settings, else the device type, else words in the client's names, matched whole, else words in UniFi's name, family and type for its fingerprint, else the box [15].
- **Warnings and down** as in [14].

### server.py

| Name | Promise |
|---|---|
| `Reader.map()` | The current answer: map, time read, problem. Holds a lock while reading, so pages that ask together share one reading [4]. A failed reading also counts for the 30 seconds, so a gateway that is off is not asked by every page. Keeps the last map [5]. |
| Web server | GET `/`, the page's files by an exact list, `/map.json`. Anything else is 404. A request with a Host that is not an address, `localhost` or a name in the settings is refused, because a web page elsewhere could otherwise read the map through a name that points here. Headers forbid loading anything from outside [17]. |

### layout.js

`arrange(items, width)` gives positions, lines, boxes and size, no wider than `width` where that is possible. No browser needed. The same items give the same result, in any order [16]. Every item is placed exactly once [8].

### page.js

Fetches `/map.json` every 60 seconds, draws to the width of the window, and keeps the choice, focus and scroll. It draws again when the width changes. Text goes in with `textContent` only [18]. If the map is unchanged, nothing is drawn.

## State

| Page state | What is true | Next | When |
|---|---|---|---|
| Waiting | No map yet | Shown, Waiting | An answer with a map; without one, the message shows |
| Shown | A map, no problem | Shown, Old | An answer without a problem; an answer with one, or none at all |
| Old | A map and a message | Shown, Old | As above |

## Logic: the arrangement

Coordinates are pixels. A cell is 92 wide: an icon, up to three lines of name and one of address, 12 characters each, squeezed to a fixed width for each character so that no text can be wider than its cell.

1. **Tree.** Children are grouped by parent. From the gateway, follow children. Anything not reached goes in `not placed`: unknown parents and loops both end there. The walk ends because each item has one parent and the gateway has none.
2. **A block** is a drawing with a list of rectangles it occupies, lines and port numbers included. Its origin is the top of the line that feeds it.
3. **Children of an item** form items in a row: a block for each device, a box for each port with two or more clients, a cell for a client alone on its port. Clients under a client form a box, `NAME guests`. A box holds only clients, and small UniFi equipment such as power strips, with nothing under them, and only when there are two or more: any other child gets a block, so that nothing under it is lost. Clients on radio form one box. Cable children come in port order, then name, then MAC.
4. **Packing a row.** Blocks go left to right. Each is put as far left as it can be with none of its rectangles overlapping earlier ones, and its head at least one cell right of the head before. So a wide box slides under narrow neighbours, as in the hand-drawn map. If the row becomes wider than its limit, a new row starts below everything in this one.
5. **Feeding.** The first row hangs from a line straight down from the parent. Later rows, and radio after cable, hang from a line that leaves the parent's side and goes down left of everything in between.
6. **Backbone.** If the gateway has exactly one device on cable, and that is a switch with devices of its own, that switch is the core. It hangs on the backbone in the middle of its own children, and everything else on the gateway goes to the gateway's right. Otherwise the gateway's cable children hang on the backbone, and only its radio clients go to the right.
7. **Internet.** The cloud is left of the gateway, with any modems between them. In a narrow window, and for a second modem, they go below each other.
8. Below everything: the `not placed` box, then the legend.
9. **Width.** Rows, boxes and the backbone break at a limit. The first limit is the width of the window. While the drawing is wider than the window, it is arranged again with a limit 10% smaller, down to one cell. What still does not fit scrolls sideways. Under 760 pixels the margins and the internet line are also shorter.

No overlap follows from step 4 within a row, from the vertical order of rows, and from the parent's line being one of the rectangles.
