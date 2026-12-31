from pathlib import Path


def running_config_lines(device_path: Path) -> list[str]:
    """The lines of the node's collected running config.

    `device_path` is the lab's `show/<node>` directory.
    """
    return _config_lines(device_path, "show_running-config.txt")


def junos_config_lines(device_path: Path) -> list[str]:
    """The lines of the node's collected `show configuration | display set`.

    `device_path` is the lab's `show/<node>` directory.
    """
    # Junos can print a description that is not valid UTF-8.
    return _config_lines(
        device_path, "show_configuration_|_display_set.txt", errors="replace"
    )


def _config_lines(
    device_path: Path, filename: str, errors: str = "strict"
) -> list[str]:
    config = device_path.parent.parent / "configs" / device_path.name / filename
    if not config.is_file():
        # A lab with configs_from_startup keeps the running
        # config with the show outputs.
        config = device_path / filename
    return config.read_text(errors=errors).splitlines()
