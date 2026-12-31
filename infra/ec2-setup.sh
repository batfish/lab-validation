#!/usr/bin/env bash
#
# Bootstrap script for EC2 instances. Runs as user-data during instance launch.
# Installs Docker, containerlab, KVM/QEMU tools, Python dependencies,
# and loads network OS images.
#
# Image loading strategy (idempotent):
#   1. If pre-built Docker tarballs exist in s3://bucket/docker-images/, load them.
#   2. Otherwise, if raw qcow2 images exist in s3://bucket/images/, build
#      vrnetlab containers from them and upload the results to docker-images/.
#   3. If neither exists, skip (user will need to upload images later).
#
# The placeholder %%BUCKET_NAME%% is replaced by ec2-launch.sh before use.
#
# This script runs as root. Output goes to /var/log/cloud-init-output.log.
# Completion is signaled by writing to /var/log/ec2-setup-complete.

set -euo pipefail

BUCKET_NAME="%%BUCKET_NAME%%"
IMAGE_FILTER="%%IMAGE_FILTER%%"
TIMEOUT_MINUTES="%%TIMEOUT_MINUTES%%"
NAT_GATEWAY_ID="%%NAT_GATEWAY_ID%%"
REGION="%%REGION%%"

LOG_FILE="/var/log/ec2-setup.log"
exec > >(tee -a "${LOG_FILE}") 2>&1

echo "=== ec2-setup.sh starting at $(date -u) ==="
echo "Image bucket: ${BUCKET_NAME}"
echo "Image filter: ${IMAGE_FILTER}"

# Schedule auto-shutdown. The instance is configured with
# InstanceInitiatedShutdownBehavior=terminate, so this terminates it.
echo "Scheduling shutdown in ${TIMEOUT_MINUTES} minutes"
shutdown -h +${TIMEOUT_MINUTES}
# Delete the NAT gateway (billed hourly) a minute before shutdown.
# ec2-teardown.sh or the next launch releases its Elastic IP. awscli is
# installed below, well before this fires.
systemd-run --on-active="$((TIMEOUT_MINUTES - 1))m" --unit=lab-delete-nat \
    /bin/sh -c "aws ec2 delete-nat-gateway --region ${REGION} --nat-gateway-id ${NAT_GATEWAY_ID}"

# Check if an image tag matches the filter.
# Usage: image_wanted <tag>  (e.g., image_wanted "vjunos-router")
# Returns 0 (true) if the filter is "all" or contains the tag.
image_wanted() {
    local tag="$1"
    [[ "${IMAGE_FILTER}" == "all" ]] && return 0
    echo ",${IMAGE_FILTER}," | grep -q ",${tag},"
}

export DEBIAN_FRONTEND=noninteractive

# System updates. A mirror can be unreachable for the first minute or so
# after boot, so retry until every index downloads.
echo "--- Updating system packages ---"
for attempt in 1 2 3 4 5 6; do
    if apt-get update -y -o APT::Update::Error-Mode=any; then
        break
    fi
    if [[ "${attempt}" == 6 ]]; then
        echo "apt-get update failed ${attempt} times" >&2
        exit 1
    fi
    sleep 20
done
apt-get upgrade -y

# KVM/QEMU tools
echo "--- Installing KVM/QEMU tools ---"
apt-get install -y qemu-kvm qemu-utils libvirt-daemon-system virtinst cpu-checker

# Verify KVM
if [[ -e /dev/kvm ]]; then
    echo "KVM available: $(ls -la /dev/kvm)"
    chmod 666 /dev/kvm
else
    echo "WARNING: /dev/kvm not found. VM-based containerlab nodes will not work."
fi

# Docker (official repo)
echo "--- Installing Docker ---"
apt-get install -y ca-certificates curl gnupg
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
chmod a+r /etc/apt/keyrings/docker.gpg

echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "${VERSION_CODENAME}") stable" \
    > /etc/apt/sources.list.d/docker.list

apt-get update -y
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin

usermod -aG docker ubuntu
usermod -aG kvm ubuntu

# Lab nodes get no internet access. containerlab puts each node's
# management interface on a user-defined Docker bridge (br-*), and Docker
# NATs bridge traffic out the uplink. Emulated devices phone home on their
# own (license, update, and cloud services), and nothing in a lab needs the
# internet: lab_builder reaches nodes from the host, and the host pulls
# images. Drop traffic forwarded from those bridges out the uplink. The rule
# is in the mangle table because containerlab inserts ACCEPT rules for its
# bridge at the top of the filter table's DOCKER-USER chain, and the
# mangle table's FORWARD chain runs first. Image builds run on docker0 and
# keep their access.
UPLINK=$(ip -o route show default | awk '{print $5; exit}')
iptables -t mangle -I FORWARD -i br-+ -o "${UPLINK}" -j DROP
ip6tables -t mangle -I FORWARD -i br-+ -o "${UPLINK}" -j DROP
echo "Blocked lab node egress via ${UPLINK}"

# Containerlab
echo "--- Installing containerlab ---"
echo "deb [trusted=yes] https://netdevops.fury.site/apt/ /" \
    > /etc/apt/sources.list.d/netdevops.list
apt-get update -y
apt-get install -y containerlab

# Python tools
echo "--- Installing Python tools ---"
apt-get install -y python3-pip python3-venv
# paramiko 5 drops diffie-hellman-group1-sha1, the only key exchange
# IOS XR 6.0.1 offers.
pip3 install --break-system-packages --ignore-installed netmiko "paramiko<5" PyYAML
pip3 install --break-system-packages awscli

# Debugging tools
echo "--- Installing debugging tools ---"
apt-get install -y sshpass jq

# --- Load network OS images ---
echo "--- Loading network OS images ---"

# Map a docker-tarball or qcow2 filename to (image_tag, image_grep, vrnetlab_dest).
# Sets globals: image_tag, image_grep, dest. Returns 0 on match, 1 on unknown.
classify_image() {
    local name="$1"
    case "${name}" in
        vJunos-router-*|vjunos-router-*|vjunos-router_*)
            image_tag="vjunos-router"
            image_grep="junos"
            dest="/home/ubuntu/vrnetlab/juniper/vjunosrouter" ;;
        vJunosEvolved-*|vjunosevolved-*|vjunosevolved_*)
            image_tag="vjunos-evolved"
            image_grep="junos"
            dest="/home/ubuntu/vrnetlab/juniper/vjunosevolved" ;;
        vJunos-switch-*|vjunos-switch-*|vjunosswitch-*|vjunos-switch_*)
            image_tag="vjunos-switch"
            image_grep="junos"
            dest="/home/ubuntu/vrnetlab/juniper/vjunosswitch" ;;
        junos-vsrx3-*|vsrx_*)
            # vSRX 3.0. Tag: vrnetlab/juniper_vsrx:<version>.
            image_tag="vsrx"
            image_grep="juniper_vsrx"
            dest="/home/ubuntu/vrnetlab/juniper/vsrx" ;;
        csr1000v*)
            # vrnetlab boots the VM once at build time (--install), so the
            # build needs KVM. Tag: vrnetlab/cisco_csr1000v:<version>.
            image_tag="csr1000v"
            image_grep="csr1000v"
            dest="/home/ubuntu/vrnetlab/cisco/csr1000v" ;;
        asav*)
            # Tag: vrnetlab/cisco_asav:<version>, e.g. 952-204.
            image_tag="asav"
            image_grep="cisco_asav"
            dest="/home/ubuntu/vrnetlab/cisco/asav" ;;
        xrv9k*)
            # Tag: vrnetlab/cisco_xrv9k:<version>.
            image_tag="xrv9k"
            image_grep="cisco_xrv9k"
            dest="/home/ubuntu/vrnetlab/cisco/xrv9k" ;;
        iosxrv*|xrv_*)
            # IOS XRv (classic). vrnetlab's cisco/xrv builds from a vmdk;
            # the qcow2 is converted below. Tag: vrnetlab/cisco_xrv:<version>.
            image_tag="xrv"
            image_grep="cisco_xrv:"
            dest="/home/ubuntu/vrnetlab/cisco/xrv" ;;
        fortios-v*|vr-fortios_*)
            # vrnetlab's fortinet/fortigate expects fortios-v<version>.qcow2.
            # Tag: vrnetlab/vr-fortios:<version>.
            image_tag="fortios"
            image_grep="vr-fortios"
            dest="/home/ubuntu/vrnetlab/fortinet/fortigate" ;;
        nexus9300v*|nexus9500v*|nxosv*|n9kv*|*nxos*)
            image_tag="nxos"
            image_grep="n9kv|nxos"
            dest="/home/ubuntu/vrnetlab/cisco/n9kv" ;;
        *veos*|*arista*)
            image_tag="veos"
            image_grep="veos"
            dest="" ;;
        aoscx-*|aruba_arubaos-cx-*|vr-aoscx-*)
            image_tag="aoscx"
            image_grep="aoscx|aruba_arubaos-cx"
            dest="" ;;
        sonic-*)
            # Built by build-sonic-image.sh, which patches the vrnetlab
            # wrapper; there is no raw-qcow2 build path.
            image_tag="sonic"
            image_grep="sonic"
            dest="" ;;
        *)
            return 1 ;;
    esac
    return 0
}

# Patch vrnetlab's launch.py for images older than vrnetlab supports.
# Usage: patch_vrnetlab_legacy <asav|xrv|xrv9k> <path-to-launch.py>
patch_vrnetlab_legacy() {
    python3 -I - "$1" "$2" <<'EOF'
import sys

kind, path = sys.argv[1], sys.argv[2]
src = open(path).read()


def sub(old: str, new: str) -> None:
    global src
    if src.count(old) != 1:
        sys.exit(f"{path}: expected one match for {old!r}; review the patch")
    src = src.replace(old, new)


if kind == "asav":
    # ASA 9.5 has a blank enable password and does not prompt to set one.
    sub(
        """                ("enable", r"Password:", False),
                (self.password, r"Password:", True),
                # Send an empty character to force the prompt along
                (self.password, r"", False),
                ("", r"ciscoasa#", False),""",
        """                ("enable", r"Password:", False),
                ("", r"ciscoasa#", False),""",
    )
    # ASA 9.5 has no ECDSA host keys and no dh-group14-sha256.
    sub(
        "crypto key generate ecdsa elliptic-curve 256",
        "crypto key generate rsa modulus 2048 noconfirm",
    )
    sub(
        "ssh key-exchange group dh-group14-sha256",
        "ssh key-exchange group dh-group14-sha1",
    )
elif kind == "xrv":
    # XRv 6.0.1 boots with an admin/admin root-system user instead of
    # prompting for one, so log in with it and create the configured user.
    sub("        self.credentials = []", '        self.credentials = [["admin", "admin"]]')
    sub(
        '''        xrv_config = f"""hostname {self.hostname}
''',
        '''        xrv_config = f"""hostname {self.hostname}
username {self.username}
group root-system
group cisco-support
secret {self.password}
!
''',
    )
    # XRv 6.0.1 offers a different default modulus.
    sub('"How many bits in the modulus [2048]"', '"How many bits in the modulus"')
elif kind == "xrv9k":
    # XRv9k 6.0.1 can put MgmtEth on a virtio dummy NIC instead of the
    # e1000 management NIC. Use e1000 for every NIC, as GNS3 does for 6.0.1.
    sub('"virtio-net-pci,netdev=ctrl-dummy,', '"e1000,netdev=ctrl-dummy,')
    sub('"virtio-net-pci,netdev=dev-dummy,', '"e1000,netdev=dev-dummy,')
else:
    sys.exit(f"unknown kind: {kind}")

open(path, "w").write(src)
print(f"patched {path} for {kind}")
EOF
}

# True if a pre-built tarball of the same family and version was loaded.
# Tarball names are <name>_<version>.tar.gz, and the qcow2 name contains
# the version. Usage: already_loaded <family> <qcow2>
already_loaded() {
    local entry version
    for entry in ${LOADED_VERSIONS}; do
        [[ "${entry%%:*}" == "$1" ]] || continue
        version="${entry#*:}"
        [[ "$2" =~ (^|[^0-9])"${version}"($|[^0-9]) ]] && return 0
    done
    return 1
}

# Print a warning for each image named in IMAGE_FILTER that is not among
# LOADED_TAGS. It does not fail: a launch may name more than the bucket has.
warn_missing_images() {
    [[ "${IMAGE_FILTER}" == "all" || "${IMAGE_FILTER}" == "none" ]] && return 0
    local tag docker_files raw_files
    docker_files=$(echo ${DOCKER_TARBALLS})
    raw_files=$(echo ${RAW_IMAGES} ${CONTAINER_TARBALLS})
    for tag in ${IMAGE_FILTER//,/ }; do
        [[ " ${LOADED_TAGS} " == *" ${tag} "* ]] && continue
        echo "WARNING: no ${tag} image was loaded (docker-images/: ${docker_files:-none}; images/: ${raw_files:-none})"
    done
}

# Strategy 1: load any pre-built Docker tarballs that match the filter.
DOCKER_TARBALLS=$(aws s3 ls "s3://${BUCKET_NAME}/docker-images/" 2>/dev/null \
    | awk '{print $4}' | grep '\.tar\.gz$' || true)

LOADED_VERSIONS=""
# The image tags that were loaded or built, for warn_missing_images.
LOADED_TAGS=""
for tarball in ${DOCKER_TARBALLS}; do
    if ! classify_image "${tarball}"; then
        echo "Skipping unknown docker-images/ tarball: ${tarball}"
        continue
    fi
    if ! image_wanted "${image_tag}"; then
        echo "Skipping ${tarball} (not in filter: ${IMAGE_FILTER})"
        continue
    fi
    echo "Loading Docker image: ${tarball}"
    aws s3 cp "s3://${BUCKET_NAME}/docker-images/${tarball}" - | gunzip | docker load
    version="${tarball%.tar.gz}"
    LOADED_VERSIONS="${LOADED_VERSIONS} ${image_tag}:${version#*_}"
    LOADED_TAGS="${LOADED_TAGS} ${image_tag}"
done

# Strategy 2: for any wanted image lacking a pre-built tarball, build from qcow2.
RAW_IMAGES=$(aws s3 ls "s3://${BUCKET_NAME}/images/" 2>/dev/null \
    | awk '{print $4}' | grep '\.qcow2$' || true)

VRNETLAB_CLONED=false
for qcow2 in ${RAW_IMAGES}; do
    if ! classify_image "${qcow2}"; then
        echo "Skipping unknown images/ qcow2: ${qcow2}"
        continue
    fi
    if ! image_wanted "${image_tag}"; then
        continue
    fi
    if already_loaded "${image_tag}" "${qcow2}"; then
        echo "Skipping qcow2 build for ${qcow2}: already loaded from docker-images/"
        continue
    fi

    echo "Processing qcow2: ${qcow2}"
    if [[ "${VRNETLAB_CLONED}" == false ]]; then
        echo "Cloning vrnetlab..."
        sudo -u ubuntu git clone https://github.com/hellt/vrnetlab.git /home/ubuntu/vrnetlab
        VRNETLAB_CLONED=true
    fi

    mkdir -p "${dest}"

    # vrnetlab's Cisco n9kv Makefile expects qcow2 named n9kv-<version>.qcow2
    # so the resulting docker tag is vrnetlab/cisco_n9kv:<version>.
    # Rename Cisco's nexus9300v64.<version>.qcow2 accordingly.
    staged_name="${qcow2}"
    if [[ "${image_tag}" == "nxos" ]]; then
        staged_name=$(echo "${qcow2}" \
            | sed -E 's/^nexus9[35]00v(64)?(-lite)?\.(.+)\.qcow2$/n9kv-\3.qcow2/')
    fi

    # Undo any legacy patch applied to launch.py for another version.
    sudo -u ubuntu git -C /home/ubuntu/vrnetlab checkout -q -- "${dest}"

    echo "  Downloading from S3 as ${staged_name}..."
    aws s3 cp "s3://${BUCKET_NAME}/images/${qcow2}" "${dest}/${staged_name}"

    if [[ "${image_tag}" == "xrv" ]]; then
        echo "  Converting ${staged_name} to vmdk..."
        (cd "${dest}" && make convert-image)
        patch_vrnetlab_legacy xrv "${dest}/docker/launch.py"
    fi
    if [[ "${qcow2}" == xrv9k-fullk9-x-6.* ]]; then
        patch_vrnetlab_legacy xrv9k "${dest}/docker/launch.py"
    fi
    if [[ "${qcow2}" == asav95* ]]; then
        patch_vrnetlab_legacy asav "${dest}/docker/launch.py"
    fi

    echo "  Building vrnetlab container..."
    images_before=$(docker images --format '{{.Repository}}:{{.Tag}}')
    if (cd "${dest}" && make); then
        IMAGE_NAME=$(docker images --format '{{.Repository}}:{{.Tag}}' \
            | { grep -vxF "${images_before}" || true; } \
            | { grep -iE "${image_grep}" || true; } | head -1)
        if [[ -n "${IMAGE_NAME}" ]]; then
            LOADED_TAGS="${LOADED_TAGS} ${image_tag}"
            TARBALL_NAME=$(echo "${IMAGE_NAME}" \
                | sed 's|.*/||; s|:|_|; s|juniper_||; s|cisco_||')
            echo "  Saving and uploading ${IMAGE_NAME} to s3://${BUCKET_NAME}/docker-images/${TARBALL_NAME}.tar.gz..."
            if docker save "${IMAGE_NAME}" | gzip \
                    | aws s3 cp - "s3://${BUCKET_NAME}/docker-images/${TARBALL_NAME}.tar.gz"; then
                echo "  Uploaded: docker-images/${TARBALL_NAME}.tar.gz"
            else
                echo "  WARNING: failed to upload ${IMAGE_NAME} to S3 (image is loaded locally; future launches will rebuild from qcow2)"
            fi
        else
            echo "  WARNING: build succeeded but no docker image matched '${image_grep}'"
        fi
    else
        echo "  WARNING: vrnetlab build failed for ${qcow2}"
    fi
    # make builds every image in dest, so leave none for the next version.
    rm -f "${dest}"/*.qcow2 "${dest}"/*.vmdk
done

if [[ -z "${DOCKER_TARBALLS}" && -z "${RAW_IMAGES}" ]]; then
    echo "No images found in S3. Upload images with upload-image.sh."
fi

# --- Load pre-built container images (e.g., Arista cEOS) ---
echo "--- Loading container images from S3 ---"

CONTAINER_TARBALLS=$(aws s3 ls "s3://${BUCKET_NAME}/images/" 2>/dev/null \
    | awk '{print $4}' | grep '\.tar\.xz$' || true)

if [[ -n "${CONTAINER_TARBALLS}" ]]; then
    for tarball in ${CONTAINER_TARBALLS}; do
        echo "Processing container image: ${tarball}"
        # Extract image name, tag, and load method from filename.
        #   cEOS64-lab-4.36.0.1F.tar.xz -> ceos:4.36.0.1F   (filesystem import)
        #   srsim*.tar.xz               -> Nokia SR-SIM      (docker load)
        # cEOS ships as a root filesystem (docker import); SR-SIM ships as a
        # tagged OCI image (docker load restores localhost/nokia/srsim:<ver>).
        base="${tarball%.tar.xz}"
        method="import"
        filter_tag=""
        case "${base}" in
            cEOS64-lab-*|cEOS-lab-*)
                version="${base#*-lab-}"
                tag="ceos:${version}"
                filter_tag="ceos"
                method="import"
                ;;
            srsim*|*srsim*)
                # docker load restores the tag embedded in the image
                # (localhost/nokia/srsim:<version>); no tag to compute here.
                tag=""
                filter_tag="srsim"
                method="load"
                ;;
            *)
                echo "  Unknown container image: ${tarball}, skipping"
                continue
                ;;
        esac
        if ! image_wanted "${filter_tag}"; then
            echo "  Skipping ${tarball} (not in filter: ${IMAGE_FILTER})"
            continue
        fi

        if [[ "${method}" == "load" ]]; then
            echo "  Loading Docker image from ${tarball}..."
            aws s3 cp "s3://${BUCKET_NAME}/images/${tarball}" "/tmp/${tarball}"
            # xz-compressed; docker load handles the decompression.
            docker load -i "/tmp/${tarball}"
            rm -f "/tmp/${tarball}"
            LOADED_TAGS="${LOADED_TAGS} ${filter_tag}"
        elif docker image inspect "${tag}" &>/dev/null; then
            echo "  Already loaded: ${tag}"
            LOADED_TAGS="${LOADED_TAGS} ${filter_tag}"
        else
            echo "  Importing as ${tag}..."
            aws s3 cp "s3://${BUCKET_NAME}/images/${tarball}" "/tmp/${tarball}"
            docker import "/tmp/${tarball}" "${tag}"
            rm -f "/tmp/${tarball}"
            echo "  Loaded: ${tag}"
            LOADED_TAGS="${LOADED_TAGS} ${filter_tag}"
        fi
    done
else
    echo "No .tar.xz container images found in S3."
fi

warn_missing_images

echo "--- Docker images ---"
docker images --format '  {{.Repository}}:{{.Tag}}  {{.Size}}' | grep -v '<none>' || echo "  (none)"

# SSH key for key-only nodes (FRR's root). containerlab authorizes the
# public keys it finds in ~/.ssh; it runs under sudo, so root gets a copy.
if [ ! -f /home/ubuntu/.ssh/id_ed25519 ]; then
    sudo -u ubuntu mkdir -p -m 700 /home/ubuntu/.ssh
    sudo -u ubuntu ssh-keygen -q -t ed25519 -N '' -f /home/ubuntu/.ssh/id_ed25519
fi
install -d -m 700 /root/.ssh
install -m 644 /home/ubuntu/.ssh/id_ed25519.pub /root/.ssh/lab-builder.pub

# Create working directory
sudo -u ubuntu mkdir -p /home/ubuntu/lab

# Summary
echo ""
echo "=== Setup complete at $(date -u) ==="
echo ""
echo "Installed versions:"
echo "  Docker: $(docker --version)"
echo "  Containerlab: $(containerlab version 2>/dev/null | head -1 || echo 'installed')"
echo "  Python: $(python3 --version)"
echo "  KVM: $(kvm-ok 2>/dev/null || echo '/dev/kvm present: '$(test -e /dev/kvm && echo yes || echo no))"

# Signal completion
date -u > /var/log/ec2-setup-complete
