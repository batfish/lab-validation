from pathlib import Path

from lab_validation.validators.FrrValidator import FrrValidator


def test_host_only_interfaces_are_not_compared(tmp_path: Path) -> None:
    """The management port and pimd's register interfaces are not configured."""
    blocks = [
        f"Interface {name} is up, line protocol is up\n"
        "  index 1 metric 0 mtu 1500 speed 0 txqlen 0\n"
        for name in ("eth0", "pimreg", "pim6reg")
    ]
    (tmp_path / FrrValidator.SHOW_INTERFACES_FILENAME_TXT).write_text("".join(blocks))

    assert FrrValidator(tmp_path).validate_interface_properties([], set()) == {}
