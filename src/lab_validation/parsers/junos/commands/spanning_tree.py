import json
from collections.abc import Mapping

from .utils import remove_unused_lines


def parse_show_spanning_tree_interface_detail_json(text: str) -> Mapping[str, bool]:
    """Map each interface in `show spanning-tree interface detail | display json`
    to whether the device treats it as an edge port.

    The device reports edge status in `link-type`, e.g. `Pt-Pt/EDGE` or
    `Pt-Pt/NONEDGE`. This is operational: a port configured `edge` that
    receives a BPDU is reported NONEDGE.

    A device that runs no spanning-tree protocol prints a message with no
    interfaces; that, and output that is not JSON, yield an empty mapping.
    """
    try:
        json_obj = json.loads(remove_unused_lines(text))
    except ValueError:
        return {}
    edge: dict[str, bool] = {}
    for info in json_obj.get("stp-interface-information", []):
        for instance in info.get("stp-instance", []):
            for entries in instance.get("stp-interfaces", []):
                for entry in entries.get("stp-interface-entry", []):
                    name = entry["interface-name"][0]["data"]
                    link_type = entry.get("link-type", [{}])[0].get("data", "")
                    is_edge = link_type.split("/")[-1].strip().upper() == "EDGE"
                    # An interface in several instances (MSTP) is edge if any says so.
                    edge[name] = edge.get(name, False) or is_edge
    return edge
