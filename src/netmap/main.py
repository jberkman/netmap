"""The netmap command."""

import argparse
import getpass
import os
import sys
from pathlib import Path

from netmap.gateway import Gateway, Saved, fingerprint, save
from netmap.problem import Problem
from netmap.server import Server
from netmap.settings import Settings, read_key, read_settings

SETTINGS = Path("~/.config/netmap/settings.toml")


def read_arguments(arguments: list[str] | None) -> argparse.Namespace:
    """What the person asked for."""
    parser = argparse.ArgumentParser(
        prog="netmap", description="A live map of a UniFi network."
    )
    parser.add_argument(
        "--settings", type=Path, help=f"the settings file, normally {SETTINGS}"
    )
    parser.add_argument(
        "--from", dest="folder", type=Path, help="use answers saved in this folder"
    )
    commands = parser.add_subparsers(dest="command")
    saving = commands.add_parser("save", help="save the gateway's answers in a folder")
    saving.add_argument("target", type=Path)
    showing = commands.add_parser(
        "fingerprint", help="show the fingerprint of a certificate"
    )
    showing.add_argument("host")
    setting = commands.add_parser(
        "setup", help="write the settings and the key file, with questions"
    )
    setting.add_argument("host", help="the gateway's address, such as 10.0.0.1")
    return parser.parse_args(arguments)


def settings_for(options: argparse.Namespace) -> Settings:
    """The settings. Saved answers can do without a file."""
    path = (options.settings or SETTINGS).expanduser()
    if options.folder and not options.settings and not path.exists():
        return Settings()
    return read_settings(path, need_gateway=not options.folder)


def write_private(path: Path, content: str) -> None:
    """Writes a new file that only its owner can read."""
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        opened = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(opened, "w", encoding="utf-8") as file:
            file.write(content)
    except FileExistsError as error:
        raise Problem(f"{path} exists already. Move it away to set up again") from error
    except OSError as error:
        raise Problem(f"cannot write {path}: {error.strerror}") from error


def set_up(host: str, path: Path) -> None:
    """Asks for the key without showing it, tries it, and only then writes both files."""
    key_file = path.with_name("api-key")
    for file in (path, key_file):
        if file.exists():
            raise Problem(f"{file} exists already. Move it away to set up again")
    found = fingerprint(host)
    print(f"The certificate of {host} has this SHA-256 fingerprint:\n{found}")
    print(
        "Go on only if you are on your own network. Later, any change to it is refused."
    )
    try:
        key = getpass.getpass("Paste the UniFi API key (it is not shown): ").strip()
    except EOFError as error:
        raise Problem("no key was given") from error
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise Problem("that is not an API key")
    answers = Gateway(Settings(gateway=host, fingerprint=found), key).read()
    write_private(key_file, key + "\n")
    lines = [
        f'gateway = "{host}"',
        f'fingerprint = "{found}"',
        f"key_file = '{key_file}'",
    ]
    write_private(path, "\n".join(lines) + "\n")
    print(
        f"The key works: {len(answers['devices'])} devices, {len(answers['clients'])} clients."
    )
    print(f"Saved {path} and {key_file}. Start netmap to see the map.")


def run(options: argparse.Namespace) -> None:
    """Does what was asked. Raises Problem."""
    if options.command == "fingerprint":
        print(fingerprint(options.host))
        return
    if options.command == "setup":
        set_up(options.host, (options.settings or SETTINGS).expanduser().absolute())
        return
    settings = settings_for(options)
    if options.folder:
        source = Saved(options.folder)
        # A wrong folder is a mistake to report now, not on the page.
        source.read()
    else:
        source = Gateway(settings, read_key(Path(settings.key_file).expanduser()))
    if options.command == "save":
        save(source.read(), options.target)
        print(f"Saved in {options.target}")
        return
    try:
        server = Server(settings, source)
    except (OSError, UnicodeError) as error:
        raise Problem(
            f"cannot listen on {settings.listen}:{settings.port}: {error}"
        ) from error
    with server:
        print(f"netmap is at http://{settings.listen}:{settings.port}/", flush=True)
        server.serve_forever()


def main(arguments: list[str] | None = None) -> int:
    """Returns the exit code."""
    try:
        run(read_arguments(arguments))
    except Problem as problem:
        print(f"netmap: {problem}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        pass
    return 0
