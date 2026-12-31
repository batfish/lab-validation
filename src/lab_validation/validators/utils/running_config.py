from pathlib import Path


def running_config_lines(device_path: Path) -> list[str]:
    """The lines of the node's collected running config.

    `device_path` is the lab's `show/<node>` directory.
    """
    config = (
        device_path.parent.parent
        / "configs"
        / device_path.name
        / "show_running-config.txt"
    )
    if not config.is_file():
        # A lab with configs_from_startup keeps the running
        # config with the show outputs.
        config = device_path / "show_running-config.txt"
    return config.read_text().splitlines()
