"""Device TACACS+ servers, as the device itself reports them.

Arista EOS reports them in `show tacacs | json`, Cisco ASA in `show aaa-server`.
"""

import json
import re
from pathlib import Path

SHOW_TACACS_FILENAME = "show_tacacs_|_json.txt"
SHOW_AAA_SERVER_FILENAME = "show_aaa-server.txt"


def parse_eos_tacacs_servers(text: str) -> set[str]:
    """The hostnames of the TACACS+ servers in EOS's `show tacacs | json`.

    These are the servers defined by `tacacs-server host`, in any VRF. Members
    of `aaa group server tacacs+` groups are listed separately under "groups"
    and are not included: a member with no `tacacs-server host` line is not a
    server EOS contacts.
    """
    data = json.loads(text[text.index("{") :])
    return {s["serverInfo"]["hostname"] for s in data["tacacsServers"]}


def parse_asa_tacacs_servers(text: str) -> set[str]:
    """The addresses of the TACACS+ servers in Cisco ASA's `show aaa-server`.

    The ASA prints one block per server, each opened by `Server Group:` and
    naming the group's `Server Protocol:` and the server's `Server Address:`.
    Servers of groups with another protocol (radius, the LOCAL database) are
    not included.
    """
    servers: set[str] = set()
    protocol = None
    for line in text.splitlines():
        m = re.match(r"\s*Server (Group|Protocol|Address):\s*(.*?)\s*$", line)
        if not m:
            continue
        field, value = m.groups()
        if field == "Group":
            protocol = None
        elif field == "Protocol":
            protocol = value.lower()
        elif protocol == "tacacs+":
            servers.add(value)
    return servers


def device_tacacs_servers(show_dir: Path) -> set[str] | None:
    """The node's TACACS+ servers, or None if no command listing them was collected."""
    path = show_dir / SHOW_TACACS_FILENAME
    if path.exists():
        return parse_eos_tacacs_servers(path.read_text())
    path = show_dir / SHOW_AAA_SERVER_FILENAME
    if path.exists():
        return parse_asa_tacacs_servers(path.read_text())
    return None
