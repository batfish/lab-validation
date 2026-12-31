"""Tests for the image loading of infra/ec2-setup.sh.

The whole script installs packages and schedules a shutdown, so these run only
the section that loads images, against stand-ins for the commands it calls.
"""

import os
import subprocess
from pathlib import Path

import pytest

SETUP = Path(__file__).resolve().parent.parent / "infra" / "ec2-setup.sh"

# Lists the files of ${BUCKET}, and reads each one as empty.
FAKE_AWS = """#!/usr/bin/env bash
if [[ "$2" == ls ]]; then
    dir="${3#s3://bucket/}"
    for file in "${BUCKET}/${dir}"*; do
        [[ ! -e "${file}" ]] || echo "2026-01-01 00:00:00 1 ${file##*/}"
    done
elif [[ "$3" == - ]]; then
    cat > /dev/null
elif [[ "$4" == - ]]; then
    gzip < /dev/null
fi
"""

# Holds the images in the file ${IMAGES}. The file starts with the images `present`.
FAKE_DOCKER = """#!/usr/bin/env bash
case "$1" in
    images) cat "${IMAGES}" ;;
    load) cat > /dev/null ;;
    image) grep -qxF "$3" "${IMAGES}" ;;
    import) echo "$3" >> "${IMAGES}" ;;
esac
"""

# Builds the image ${BUILT}, or fails if it is empty.
FAKE_MAKE = """#!/usr/bin/env bash
[[ -n "${BUILT}" ]] && echo "${BUILT}" >> "${IMAGES}"
"""


def script_part(start: str, end: str) -> str:
    """The lines of the script from the one starting with `start` up to, but not
    including, the next one starting with `end`."""
    text = SETUP.read_text()
    begin = text.index(f"\n{start}") + 1
    return text[begin : text.index(f"\n{end}", begin) + 1]


def load_images(
    tmp_path: Path,
    image_filter: str,
    bucket: list[str],
    built: str = "",
    present: str = "",
) -> str:
    """Run the image loading with the files `bucket` in S3. Returns its
    output."""
    for name in ["docker-images", "images"]:
        (tmp_path / "bucket" / name).mkdir(parents=True)
    for file in bucket:
        (tmp_path / "bucket" / file).touch()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, script in [
        ("aws", FAKE_AWS),
        ("docker", FAKE_DOCKER),
        ("make", FAKE_MAKE),
        ("sudo", "#!/usr/bin/env bash\n"),
    ]:
        (bin_dir / name).write_text(script)
        (bin_dir / name).chmod(0o755)
    images = tmp_path / "docker-images.txt"
    images.write_text(present)
    section = script_part("image_wanted()", "export ") + script_part(
        "# --- Load network OS images", 'echo "--- Docker images'
    )
    done = subprocess.run(
        ["bash", "-c", "set -euo pipefail\n" + section.replace("/home/ubuntu", "lab")],
        capture_output=True,
        text=True,
        check=True,
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "BUCKET_NAME": "bucket",
            "IMAGE_FILTER": image_filter,
            "BUCKET": str(tmp_path / "bucket"),
            "IMAGES": str(images),
            "BUILT": built,
        },
    )
    return done.stdout


def warnings(output: str) -> list[str]:
    return [line for line in output.splitlines() if line.startswith("WARNING: no ")]


@pytest.mark.parametrize(
    ("image", "tarball", "tag", "qcow2"),
    [
        (
            "vrnetlab/juniper_vjunos-router:25.4R1.12",
            "vjunos-router_25.4R1.12",
            "vjunos-router",
            "vJunos-router-25.4R1.12.qcow2",
        ),
        (
            "vrnetlab/juniper_vjunos-switch:25.4R1.12",
            "vjunos-switch_25.4R1.12",
            "vjunos-switch",
            "vJunos-switch-25.4R1.12.qcow2",
        ),
        (
            "vrnetlab/juniper_vjunosevolved:25.4R1.13-EVO",
            "vjunosevolved_25.4R1.13-EVO",
            "vjunos-evolved",
            "vJunosEvolved-25.4R1.13-EVO.qcow2",
        ),
        (
            "vrnetlab/juniper_vsrx:24.2R1.17",
            "vsrx_24.2R1.17",
            "vsrx",
            "junos-vsrx3-x86-64-24.2R1.17.qcow2",
        ),
        (
            "vrnetlab/cisco_csr1000v:16.03.01a",
            "csr1000v_16.03.01a",
            "csr1000v",
            "csr1000v-universalk9.16.03.01a.qcow2",
        ),
        ("vrnetlab/cisco_asav:952-204", "asav_952-204", "asav", "asav952-204.qcow2"),
        (
            "vrnetlab/cisco_xrv:6.0.1",
            "xrv_6.0.1",
            "xrv",
            "iosxrv-k9-demo-6.0.1.qcow2",
        ),
        (
            "vrnetlab/cisco_xrv9k:6.0.1",
            "xrv9k_6.0.1",
            "xrv9k",
            "xrv9k-fullk9-x-6.0.1.qcow2",
        ),
        (
            "vrnetlab/vr-fortios:8.0.3",
            "vr-fortios_8.0.3",
            "fortios",
            "fortios-v8.0.3.qcow2",
        ),
        (
            "vrnetlab/cisco_n9kv:10.5.2",
            "n9kv_10.5.2",
            "nxos",
            "nexus9300v64.10.5.2.qcow2",
        ),
    ],
)
def test_uploaded_tarball_is_loaded_instead_of_building(
    tmp_path: Path, image: str, tarball: str, tag: str, qcow2: str
) -> None:
    named = subprocess.run(
        [
            "bash",
            "-c",
            script_part("            TARBALL_NAME=", "            echo ")
            + 'echo "${TARBALL_NAME}"',
        ],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "IMAGE_NAME": image},
    )
    assert named.stdout.strip() == tarball

    output = load_images(
        tmp_path, tag, [f"docker-images/{tarball}.tar.gz", f"images/{qcow2}"]
    )

    assert f"Loading Docker image: {tarball}.tar.gz" in output
    assert f"Skipping qcow2 build for {qcow2}" in output
    assert warnings(output) == []


def test_warns_of_each_image_the_bucket_did_not_give(tmp_path: Path) -> None:
    output = load_images(
        tmp_path,
        "vjunos-router,vjunos-switch,ceos",
        ["docker-images/vjunos-router_25.4R1.12.tar.gz", "images/asav952-204.qcow2"],
    )

    files = "docker-images/: vjunos-router_25.4R1.12.tar.gz; images/: asav952-204.qcow2"
    assert warnings(output) == [
        f"WARNING: no vjunos-switch image was loaded ({files})",
        f"WARNING: no ceos image was loaded ({files})",
    ]


def test_hyphenated_vjunos_switch_tarball_is_loaded(tmp_path: Path) -> None:
    tarball = "vjunos-switch-25.4R1.12.tar.gz"

    output = load_images(tmp_path, "vjunos-switch", [f"docker-images/{tarball}"])

    assert f"Loading Docker image: {tarball}" in output
    assert warnings(output) == []


@pytest.mark.parametrize("image_filter", ["all", "none"])
def test_no_warning_for_all_or_none(tmp_path: Path, image_filter: str) -> None:
    assert warnings(load_images(tmp_path, image_filter, [])) == []


@pytest.mark.parametrize(
    ("built", "warned"),
    [("vrnetlab/juniper_vjunos-switch:25.4R1.12", 0), ("", 1)],
)
def test_warns_when_the_build_failed(tmp_path: Path, built: str, warned: int) -> None:
    output = load_images(
        tmp_path, "vjunos-switch", ["images/vJunos-switch-25.4R1.12.qcow2"], built
    )

    assert len(warnings(output)) == warned


@pytest.mark.parametrize(
    ("image_filter", "file"),
    [("ceos", "images/cEOS64-lab-4.36.0.1F.tar.xz"), ("srsim", "images/srsim.tar.xz")],
)
def test_container_image_is_not_warned_of(
    tmp_path: Path, image_filter: str, file: str
) -> None:
    assert warnings(load_images(tmp_path, image_filter, [file])) == []


def test_container_image_already_there_is_not_warned_of(tmp_path: Path) -> None:
    output = load_images(
        tmp_path,
        "ceos",
        ["images/cEOS64-lab-4.36.0.1F.tar.xz"],
        present="ceos:4.36.0.1F\n",
    )

    assert "Already loaded: ceos:4.36.0.1F" in output
    assert warnings(output) == []
