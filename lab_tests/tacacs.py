"""Device TACACS+ servers, as Arista EOS reports them in `show tacacs | json`."""

import json
from pathlib import Path

SHOW_TACACS_FILENAME = "show_tacacs_|_json.txt"


def parse_eos_tacacs_servers(text: str) -> set[str]:
    """The hostnames of the TACACS+ servers in EOS's `show tacacs | json`.

    These are the servers defined by `tacacs-server host`, in any VRF. Members
    of `aaa group server tacacs+` groups are listed separately under "groups"
    and are not included: a member with no `tacacs-server host` line is not a
    server EOS contacts.
    """
    data = json.loads(text[text.index("{") :])
    return {s["serverInfo"]["hostname"] for s in data["tacacsServers"]}


def device_tacacs_servers(show_dir: Path) -> set[str] | None:
    """The node's TACACS+ servers, or None if `show tacacs | json` was not collected."""
    path = show_dir / SHOW_TACACS_FILENAME
    if not path.exists():
        return None
    return parse_eos_tacacs_servers(path.read_text())
