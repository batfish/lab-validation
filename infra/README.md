# Lab Creation Infrastructure

Tools for creating new lab-validation snapshots using
[containerlab](https://containerlab.dev/) on AWS EC2. Supported network OSes
include Juniper vJunos and vSRX, Arista cEOS, Cisco NX-OS (N9Kv), Cisco IOS-XE
(CSR1000v), Fortinet FortiOS (FortiGate VM), and Nokia SR OS (SR-SIM) —
see the Supported Vendor Profiles table below.

Cisco IOS-XE uses the `cisco_csr1000v` containerlab kind. Place
`csr1000v-universalk9.<version>-serial.qcow2` (e.g. 17.03.08a, as listed
in the [GNS3 registry](https://github.com/GNS3/gns3-registry/blob/master/appliances/cisco-csr1000v.gns3a))
in `infra/images/` and upload it. The first launch with `--images csr1000v`
builds `vrnetlab/cisco_csr1000v:<version>`, which boots the VM once to
install it, and caches the result in S3. Startup configs are IOS CLI;
vrnetlab prepends a bootstrap that creates the `admin` user and puts
GigabitEthernet1 in the `clab-mgmt` VRF.

Cisco IOS XR uses the `cisco_xrv` (IOS XRv) and `cisco_xrv9k` (IOS XRv 9000) kinds, and Cisco ASA the `cisco_asav` kind. Place the qcow2 in
`infra/images/` and upload it. Tested images, with md5 sums matching the
GNS3 registry ([cisco-iosxrv](https://github.com/GNS3/gns3-registry/blob/master/appliances/cisco-iosxrv.gns3a),
[cisco-iosxrv9k](https://github.com/GNS3/gns3-registry/blob/286126f/appliances/cisco-iosxrv9k.gns3a),
[cisco-asav](https://github.com/GNS3/gns3-registry/blob/ddfa4ae/appliances/cisco-asav.gns3a)):

| File                         | md5                                |
| ---------------------------- | ---------------------------------- |
| `iosxrv-k9-demo-6.0.1.qcow2` | `0831ecf43628eccb752ebb275de9a62a` |
| `xrv9k-fullk9-x-6.0.1.qcow2` | `e20d046807075046c35b6ce7d6766a7f` |
| `asav952-204.qcow2`          | `73a1126283de6b70c4cc12edfc46d547` |

ec2-setup.sh only picks up files ending in `.qcow2`, so rename the XRv9k
image from its GNS3 name, `xrv9k-fullk9-x.qcow2-6.0.1`. vrnetlab's
`cisco/xrv` builds from a vmdk; ec2-setup.sh converts the qcow2 first.
The images are tagged `vrnetlab/cisco_xrv:6.0.1`,
`vrnetlab/cisco_xrv9k:6.0.1`, and `vrnetlab/cisco_asav:952-204`.

These images are older than the versions vrnetlab is tested with, so
ec2-setup.sh patches vrnetlab's `launch.py` before building them:

- ASAv 9.5 has a blank enable password and no prompt to set one, no ECDSA
  host keys, and no `dh-group14-sha256` key exchange.
- XRv 6.0.1 boots with an `admin`/`admin` user instead of prompting for a
  root-system user. The bootstrap logs in with it and creates the
  containerlab user.
- XRv9k 6.0.1 can put MgmtEth on one of vrnetlab's virtio dummy NICs
  instead of the e1000 management NIC; the patch makes them e1000.

Make `terminal width 511` the first line of every ASA startup config.
vrnetlab types the config into the ASAv's 80-column console, and the
loader stalls on a line that, with the prompt, reaches 80 columns, such
as an ordinary `access-list` line. The rest of the config is never
applied, and the device reports no error. vrnetlab sets up SSH before it
types the startup config, so you can still log in to the partly
configured node. Seen on ASAv 9.5(2)204; see
`snapshots/asa_acl_log_level/source/README.md`.

XRv 6.0.1 kernel-crashes at boot under vrnetlab's default `-cpu host` on
m8i instances. Set `QEMU_CPU: qemu64` on each `cisco_xrv` node (see
containerlab's [vrnetlab qemu tuning](https://containerlab.dev/manual/vrnetlab/#tuning-qemu-parameters)).
IOS XR 6.0.1 offers only `diffie-hellman-group1-sha1` for SSH key
exchange, which paramiko 5 dropped, so ec2-setup.sh installs paramiko 4.
XRv also refuses an SSH session opened within about a second of the
previous one closing; lab_builder retries those and collects each node
over one session. `examples/xr-asa-ebgp/` is a working topology.

Juniper vSRX 3.0 uses the `juniper_vsrx` containerlab kind. Place
`junos-vsrx3-x86-64-<version>.qcow2` in `infra/images/` (unzipped) and
upload it. The first launch with `--images vsrx` builds
`vrnetlab/juniper_vsrx:<version>` and caches it in S3. Interfaces must be
in a security zone that allows the routing protocol under
`host-inbound-traffic`, or sessions stay down. In startup configs, set
passwords with `encrypted-password`. The older vSRX images
(`junos-media-vsrx-*`) need nested virtualization inside the VM, and
ec2-setup.sh skips them. Tested with 19.2R1.8, 20.1R1.11, and 21.3R1.9.
On the first two, `show spanning-tree interface detail` fails with `bad
daemon: l2cpd` when spanning tree is not configured, so `collect` exits
non-zero. See `examples/vsrx-ebgp/`.

Fortinet FortiOS uses the `fortinet_fortigate` containerlab kind and
vrnetlab's `fortinet/fortigate`. Unzip a FortiGate VM KVM image (the zip
holds `fortios.qcow2`), rename it `fortios-v<version>.qcow2` (e.g.
`fortios-v8.0.3.qcow2`), and upload it. The first launch with `--images
fortios` builds `vrnetlab/vr-fortios:<version>` and caches it in S3. No
license is needed: an unlicensed VM reports `License Status: Invalid` and
runs as the EVAL model (1 vCPU, 2 GB), which routes and runs BGP and OSPF.
Startup configs are FortiOS CLI. Data ports default to DHCP, so set `set
mode static` before `set ip`. See `snapshots/fortios_ebgp_ospf/source/`.

The unlicensed VM forwards no traffic between its ports, so build labs
around sessions that end on the FortiGate (see
`snapshots/fortios_proxy_arp/source/README.md`). containerlab sets
`QEMU_SMP=2` for this kind (vrnetlab's own default is 1), which is over
the EVAL limit: `get system status` prints `VM Resources: 2 CPU/1
allowed`. After `execute reboot` the VM no longer accepts admin/admin, so
lab_builder cannot log in; redeploy instead.

Aruba AOS-CX uses the `aruba_aoscx` containerlab kind and the upstream
vrnetlab wrapper. See `examples/aoscx-vrnetlab/` for the image build, S3
cache, deployment, convergence, and collection workflow.

SONiC uses the `sonic-vm` containerlab kind. `build-sonic-image.sh` builds
the vrnetlab image from the public SONiC VS build; see
`snapshots/sonic_ebgp/source/README.md`.

FRRouting uses the `frr` containerlab kind with the
`quay.io/frrouting/frr:containerlab-<version>` image (10.7.1 and later),
which runs an SSH server. lab_builder logs in as root with
`~/.ssh/id_ed25519`, which `ec2-setup.sh` creates. See
`snapshots/frr_ospf_max_metric_router_lsa/source/README.md`.

Give every data interface an `interface` stanza with at least one line in
it, such as an address. lab_builder declares to Batfish only `lo` and the
interfaces that the FRR config has stanzas for (`frr_concatenated_config`
in `src/lab_builder/snapshot.py`), so the validator reports any other
interface as missing in Batfish.

## Overview

This directory contains everything needed to:

1. Provision an AWS EC2 instance with KVM, Docker, and containerlab
2. Deploy Juniper virtual router topologies
3. Collect device operational data (show command outputs)
4. Package the data as lab-validation snapshots
5. Validate against Batfish

The workflow is designed to be driven by Claude Code or run manually.

## Prerequisites

- **AWS CLI v2.34+** with configured credentials (`aws configure` or
  `AWS_PROFILE` environment variable). The `NestedVirtualization` CPU option
  the launch script uses requires **2.34 or newer** — older CLIs fail with
  `Unknown parameter in CpuOptions`.
- **[session-manager-plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html)**
  installed locally. Instances are reached over SSM Session Manager (no inbound
  SSH), and SSH/scp tunnel through it via a `ProxyCommand`.
- **Juniper vJunos-router qcow2 image** — free download from
  [Juniper vJunos Labs](https://www.juniper.net/us/en/dm/vjunos-labs.html)
  (non-production use, no time limit)
- **Arista cEOS-64 tar.xz image** (optional) — download from
  [Arista Software Download](https://www.arista.com/en/support/software-download)
  (requires Arista account)
- **Batfish** running locally for validation (Docker image or built from
  source)

## One-Time Setup

### 1. Download Images

Download vendor images and save them to `infra/images/` (gitignored):

- **Juniper**: `vJunos-router-*.qcow2` from Juniper's website
- **Arista**: `cEOS64-lab-*.tar.xz` from Arista's software download portal

```bash
ls infra/images/
# vJunos-router-25.4R1.12.qcow2
# cEOS64-lab-4.36.0.1F.tar.xz
```

### 2. Upload to S3

```bash
cd infra
AWS_PROFILE=<profile> ./upload-image.sh
```

This creates an S3 bucket named `lab-validation-images-<account-id>` (if it
doesn't exist) and uploads all qcow2 and tar.xz files from `infra/images/`.
Idempotent — skips files already in S3.

The bucket can hold several versions of one OS. Every version that passes
`--images` is loaded, and a topology picks one with its `image:` tag, for
example `ceos:4.36.0.1F` or `ceos:4.37.1F`.

### 3. First Launch — Build the Docker Image

The first EC2 launch will find the qcow2 in S3 but no pre-built Docker image.
The setup script automatically builds the vrnetlab container and uploads the
result to S3 for future launches. This takes ~10 minutes total for the first
launch.

```bash
AWS_PROFILE=<profile> ./ec2-launch.sh
# Wait for setup to complete (~5-10 min)
ssh lab 'cat /var/log/ec2-setup-complete'   # see "Connecting" below for the `lab` alias
```

### Subsequent Launches

After the Docker image is in S3, new instances load it directly (~2-3 min):

```bash
AWS_PROFILE=<profile> ./ec2-launch.sh
```

## Creating a Lab

### Step 1: Design the Topology

Create a containerlab topology YAML file and Junos configs. Configs must be
in **curly-brace format** (not `set` format) because vrnetlab concatenates
them with its init.conf and loads them as a config disk.

For working examples, the build inputs (topology, startup configs,
checks) live alongside each snapshot at `snapshots/<lab>/source/`. A
few starting points:

- `infra/examples/two-router-ebgp/` — minimal 2-router Junos eBGP
  template (no matching snapshot; reference only)
- `infra/examples/aoscx-vrnetlab/` — minimal two-node Aruba AOS-CX lab using
  the containerlab `aruba_aoscx` kind
- `snapshots/eos_ceos_ebgp/source/` — minimal 2-router Arista cEOS eBGP lab
- `snapshots/sonic_ebgp/source/` — minimal 2-router SONiC eBGP lab
- `snapshots/iosxe_csr_ebgp/source/` — 2-router Cisco CSR1000v lab with
  OSPF, IS-IS, eBGP, and a VRF
- `snapshots/junos_evpn_type5/source/` — 4-node EVPN Type 5 fabric (Junos)

**Interface mapping**: containerlab `ethN` maps to vendor interfaces:

| containerlab | Junos (vJunos-router) | Arista (cEOS) | NX-OS (N9Kv) | IOS-XE (CSR1000v)    |
| ------------ | --------------------- | ------------- | ------------ | -------------------- |
| eth0         | management (auto)     | Management0   | mgmt0        | GigabitEthernet1     |
| eth1         | ge-0/0/0              | Ethernet1     | Ethernet1/1  | GigabitEthernet2     |
| eth2         | ge-0/0/1              | Ethernet2     | Ethernet1/2  | GigabitEthernet3     |
| eth3         | ge-0/0/2              | Ethernet3     | Ethernet1/3  | GigabitEthernet4     |
| ethN         | ge-0/0/(N-1)          | EthernetN     | Ethernet1/N  | GigabitEthernet(N+1) |

**Nokia SR OS (SR-SIM)** does not use `ethN` endpoints. Its containerlab link
endpoints encode the SR OS port directly: drop the leading `e` and replace
each `-` with `/`. For example `e1-1-c1-1` → port `1/1/c1/1` (card 1, MDA 1,
connector 1, port 1) and `e1-2-3` → `1/2/3`. The port must also be provisioned
and broken out in the startup config; see `examples/srsim-ceos-ebgp/`.

### Step 2: Launch EC2 and Upload

```bash
# Launch instance
AWS_PROFILE=<profile> ./ec2-launch.sh
```

**Connecting (SSM, no inbound SSH):** the launch script prints a ready-to-use
`~/.ssh/config` block — paste it in once per launch (the instance-id changes
each time). It sets up a `lab` host that tunnels SSH through SSM:

```
Host lab
    HostName i-0123456789abcdef0      # instance-id from launch output
    User ubuntu
    IdentityFile ~/.lab-validation/<key>.pem
    StrictHostKeyChecking no
    UserKnownHostsFile /dev/null
    ProxyCommand sh -c "aws ssm start-session --target %h --document-name AWS-StartSSHSession --parameters portNumber=%p --region <region>"
```

With that in place, `ssh lab` and `scp ... lab:` work like any host (the
SSM agent registers ~30-60s after the instance starts). Upload the builder
and inputs:

```bash
ssh lab 'mkdir -p ~/lab/mylab/configs ~/lab/src'
scp -r src/lab_builder src/lab_validation lab:~/lab/src/
scp topology.clab.yml lab:~/lab/mylab/
scp configs/*.cfg lab:~/lab/mylab/configs/
```

### Step 3: Deploy Topology

```bash
ssh lab \
    'cd ~/lab && PYTHONPATH=src python3 -m lab_builder deploy mylab/topology.clab.yml'
```

`deploy` gives each node that lacks a management address one from
containerlab's default subnets, in the order of the node names, so that
collecting a lab again does not move them between nodes. Addresses that
other containers on the host hold are passed over, and a topology with a
`mgmt:` section is deployed as it is. It deploys a copy,
`topology.clab.with-mgmt.yml`, which `lab_builder destroy` removes.

vJunos-router takes 5-10 minutes to boot. Monitor with:

```bash
ssh lab 'sudo containerlab inspect -t ~/lab/mylab/topology.clab.yml'
```

Wait until all nodes show `(healthy)`.

### Step 4: Health Check

Verify SSH access and routing protocol convergence:

```bash
ssh lab \
    'cd ~/lab && PYTHONPATH=src python3 -m lab_builder health-check mylab/topology.clab.yml'
```

This waits for each node's container to be healthy, if it has a health
check, and then for SSH on all nodes. It then polls BGP/OSPF/ISIS neighbor
status until sessions are established. A node whose container is not healthy
within its vendor profile's boot timeout fails.

**Important**: health-check only verifies routing protocol convergence. It
does not check that the lab is actually demonstrating the intended behavior
(e.g., IRBs are up, expected routes are present, VXLAN tunnels are
established). Use it for a lab without checks. A lab with checks in its
`checks.yaml` is ready when they pass: skip to the `validate` step below and
use `--timeout`.

health-check waits for every session that it sees, so a lab with a session
that is down by design does not pass it. It polls BGP, OSPF (not OSPFv3 on
Junos), and IS-IS, and fewer of them on some vendors. A node on which it finds
no session counts as healthy, and its line says what was looked for.

### Step 4.5: Validate Lab State

If the topology has a `checks.yaml` file, run validation checks to wait for
the lab to be in the expected state before collecting data:

```bash
ssh lab \
    'cd ~/lab && PYTHONPATH=src python3 -m lab_builder validate mylab/topology.clab.yml --checks mylab/checks.yaml --timeout 600'
```

This runs topology-specific checks (interface state, route existence, BGP
peer status) and exits non-zero if any check fails. See the `checks.yaml`
format in `snapshots/junos_evpn_type5/source/checks.yaml` for an example.
On EOS, the BGP peer checks and `health-check` read
`show bgp neighbors vrf all | json`, which lists the peers of every VRF
and address family, IPv6 peers among them.

With `--timeout N`, `validate` first waits for each node's container to be
healthy, as health-check does. It then runs all of the checks, round after
round, until every check passes in the same round or N seconds are up. It
prints the first round, then each check that changes between pass and fail.
A check that raises an error fails that round. Without `--timeout`, the checks
run once. If checks still fail at the end and their Junos VM does not answer
SSH, `validate` prints what its serial console says, as `health-check` does
for a node that it could not reach.

A check that something is absent (`route_absent`,
`bgp_peer_not_established`) can pass before the devices have done anything.
A lab with one also needs a check that something is there which appears only
after convergence.

To assert an EIGRP adjacency, use `eigrp_neighbor_up` (`node`,
`neighbor`, and optionally `vrf`) on `iosxe` or `nx` nodes. It passes when
the neighbor table of the VRF (`default` if not given) lists the neighbor's
IPv4 address.

To assert what should not happen, use `route_absent` (`node`, `table`,
`prefix`) and `bgp_peer_not_established` (`node`, `neighbor`). The first
fails unless the device answers that it has no such route, and the second
fails if the peer is not configured.

To assert which BGP path a device holds, use `bgp_route_attributes`
(`node`, `table`, `prefix`, and any of `as_path`, `local_preference`,
`med`, `communities`, `origin`) on `junos`, `frr`, `arista`, or `iosxe`
nodes. It compares the best BGP path for the prefix; `communities` lists
all of its standard communities.

To assert what a show command prints, use `command_output` (`node`,
`command`, `matches`, and optionally `excludes`) on any vendor. It passes
when every regular expression in `matches` is found in the output and none
in `excludes` is; `^` and `$` match at each line. `matches` is required, so
that a rejected command does not pass for lack of an excluded line. A typed
check above is for what most labs of a vendor need. On `frr` and `sonic`
the command goes to a Linux shell, so write it as `vtysh -c '...'`.

```yaml
checks:
  # FortiOS: an OSPF neighbor is Full.
  - type: command_output
    node: fgt
    command: get router info ospf neighbor
    matches:
      - '^10\.255\.0\.3 +\d+ +Full/'
  # FortiOS: an IPsec tunnel's selector is up.
  - type: command_output
    node: fgt1
    command: get vpn ipsec tunnel summary
    matches:
      - "'to_peer' .*selectors\\(total,up\\): 1/1"
  # FortiOS: a route is from OSPF, and no static route covers the prefix.
  - type: command_output
    node: fgt
    command: get router info routing-table all
    matches:
      - '^O +10\.255\.0\.3/32 .*via 10\.0\.13\.2, port3'
    excludes:
      - '^S.* 10\.255\.0\.3/32'
  # IOS: an interface is shut down.
  - type: command_output
    node: inside
    command: show interfaces GigabitEthernet0/3
    matches:
      - "^GigabitEthernet0/3 is administratively down"
```

On a FortiGate in multi-VDOM mode, `route_exists`, `route_absent`,
`bgp_peer_established`, `bgp_peer_not_established`, `policy_lookup`,
`command_output`, and `collect` entries take `vdom`, the VDOM to run in:

```yaml
checks:
  - type: bgp_peer_established
    node: fgt
    vdom: vd2
    neighbor: 10.0.13.2
```

A VDOM that the FortiGate does not have is an error, as is `vdom` on a
FortiGate without VDOMs or on another vendor's node. `interface_up` takes no
`vdom`; it runs under `config global` by itself.

If no `checks.yaml` exists, manually verify the lab state by connecting to
each node and checking:

- `show configuration` — look for `## Warning: configuration block ignored:
unsupported platform` comments, which indicate the device is silently
  dropping config (e.g., using vJunos-router for features that need
  vJunos-switch)
- `show interfaces` — look for `hardware-down` flags on key interfaces
- `show route table <vrf>.inet.0` — confirm expected routes exist
- `show ethernet-switching vxlan-tunnel-endpoint remote` — confirm VXLAN
  tunnels (if applicable)

**Do not proceed to collection if the lab is in a degraded state.** Common
pitfalls:

- **IRBs hardware-down**: VLAN autostate deactivates IRBs when no
  switchport members are active in the VLAN. Verify access ports are wired
  in the containerlab topology and are oper-up.
- **Missing containerlab wiring**: Configs referencing interfaces that have
  no link in the topology YAML will have those interfaces oper-down.
- **Dead BGP peers**: Neighbors configured for nodes not in the topology
  will sit in Idle/Active, which may be harmless or may indicate a
  topology/config mismatch.

#### What a device does with a packet

To record whether a device's filter or firewall passes a packet, take the
first of these that the device allows:

- ASA and FortiOS: a `packet_tracer` or `policy_lookup` check, with the
  verdicts in `validation/filter_matches.json`, which
  `test_filter_matches` reads.
- A device with another lookup command: the same file, with the command as
  a `command_output` check, as
  `snapshots/junos_destination_address_excluded` does with
  `show security match-policies`.
- Any other device, IOS-XE among them: send the packet from a host, and
  record the outcome in `show/connectivity.yaml`, which
  `test_connectivity_matrix` compares with Batfish's traceroute.

For a probe, put an `frr` node on each side of the device as a host. Then:

1. On one host, run `ping -c 3 -W 1 <ip>` or `nc -zv -w 3 <ip> <port>` as
   a `command_output` check. For a filter on transit traffic, `<ip>` is
   the host on the far side.
2. List the same command under `collect`.
3. Write the entry in `show/connectivity.yaml` by hand from the output.
   See [Connectivity Matrix](../README.md#connectivity-matrix) for the
   format.

In `snapshots/junos_srx_host_inbound_traffic`, the hosts probe the SRX's
own addresses. This is its TCP probe from `c1`, which the SRX drops. The
check:

```yaml
checks:
  - type: command_output
    node: c1
    command: nc -zv -w 3 10.1.1.1 22
    matches:
      - '\(10\.1\.1\.1:22\): Operation timed out'
```

The `collect` entry:

```yaml
collect:
  - node: c1
    command: nc -zv -w 3 10.1.1.1 22
```

The entry in `show/connectivity.yaml`:

```yaml
entries:
  - src_hostname: c1
    disposition: failure
    flow:
      src_ip: 10.1.1.10
      dst_ip: 10.1.1.1
      headers: { ipProtocols: [tcp], dstPorts: "22" }
```

A connect that succeeds prints `open`, and its entry has
`disposition: success`.

Cautions:

- A TCP probe needs a listener on the port. Without one, the far host
  refuses the connection, which is not the filter dropping it. On an FRR
  host, this in the node's `exec` list in the topology file listens on port
  8080: `sh -c "nc -lk -p 8080 -e /bin/true >/dev/null 2>&1 &"`.
- The FRR image's `nc -zv` prints nothing when a connection is refused.
  `nc -zvv` prints `Connection refused`.
- A probe covers the reply too, so leave its entry's `direction` at the
  default, `round_trip`. No answer does not tell which packet was dropped,
  so use `success` or `failure` as the `disposition`.
- A drop does not look the same on every device. The SRX zone is silent and
  the connect times out. In `snapshots/iosxe_connectivity_sample`, a TCP
  connect that the IOS-XE ACL denies ends in `Ncat: No route to host.`
  (those hosts run Ncat, not the FRR image's `nc`). Write `matches` from
  what the lab's own probe prints.

### Step 5: Collect Show Commands

```bash
ssh lab \
    'cd ~/lab && PYTHONPATH=src python3 -m lab_builder collect mylab/topology.clab.yml --output-dir /tmp/collected'
```

Collects each Junos node's show commands (see "Show Commands Collected" below).
Files are named to match the lab-validation parser conventions.

A command that fails, or returns empty or non-JSON output where neither is
valid, is run again over a new SSH session. `collect` and `recollect` exit
non-zero when a command still fails; its file is not kept.

A file holds the bytes the device sent. `collect` and `recollect` print a
warning for a file that is not valid UTF-8, which the validators cannot
read as text.

#### Commands a lab names

A lab that needs one more command on record lists it in its `checks.yaml`,
beside `checks`:

```yaml
collect:
  - node: r1
    command: show ip bgp neighbors 10.0.12.2
```

`collect` and `recollect` read the `checks.yaml` in the topology file's
directory. A node's commands run after its profile's, and each output goes to
a file named as for any other command. The command of each `packet_tracer`
check on an ASA node and each `policy_lookup` check on a FortiOS node is
collected without being listed. With a `vdom`, either one is saved as
`vdom_<name>_<command>.txt`.

An entry fails the command when its node is not in the topology or its
filename is already taken on the node, by a profile command or another entry.
This is reported before anything is collected, except for a name that a
dynamic command group expands to.

A command is in a vendor's profile when a validator reads it or every lab of
the vendor needs it, and otherwise the lab that wants it names it. When a
validator is written for a command, the command moves to the profile.
Examples of commands a lab names:

- Junos: `show route hidden extensive | display json`,
  `show configuration | display inheritance defaults | display set`,
  `show firewall | display json`,
  `show route protocol aggregate detail | display json`
- IOS-XE: `show ip ospf database router` (also `summary`, `external`),
  `show ip bgp neighbors <ip>`,
  `show ip bgp neighbors <ip> advertised-routes`

### Step 6: Build Snapshot

```bash
ssh lab \
    'cd ~/lab && PYTHONPATH=src python3 -m lab_builder build-snapshot mylab/topology.clab.yml --name junos_my_feature --collected-dir /tmp/collected --snapshots-dir /tmp/snapshots'
```

The layer-1 topology it writes includes the edges of a LAN that runs through a
`linux` node's bridge, set up by `ip link` lines in the node's `exec`.

An FRR node's config is its running config wrapped in the Cumulus
concatenated format, whose interfaces section declares the interfaces the
running config names. The running config does not print the kernel's VRFs,
bridges, VXLAN and VLAN devices, or which VRF an interface is in. A lab that
creates them in `exec` collects `ip -d -j link show` and
`bridge -j vlan show` under `collect:`, and the interfaces section then
declares them as Cumulus Linux would (`vrf-table auto`, `vrf`, `vxlan-id`,
`vxlan-local-tunnelip`, `bridge-access`, `vlan-id`, `vlan-raw-device`,
`bridge-ports`, `bridge-vids`, `bridge-vlan-aware`). Batfish finds an FRR
VRF's L3 VNI only there.

### Step 7: Download Snapshot

```bash
scp -r lab:/tmp/snapshots/junos_my_feature snapshots/
```

### Step 8: Tear Down

```bash
AWS_PROFILE=<profile> ./ec2-teardown.sh
```

### Step 9: Validate Against Batfish

Locally (requires Batfish running). `tools/bazel_run.sh` in the batfish
repo starts a server that never exits; it is ready when
`curl -s localhost:9996/v2/version` responds.

```bash
pytest lab_tests/test_labs.py --labname=junos_my_feature -v --tb=short
```

### Step 10: Triage Failures

For each test failure, determine the cause:

- **Parser bug**: the lab-validation parsers can't handle the device output.
  Fix the parser, add unit tests.
- **Batfish modeling discrepancy**: Batfish predicts different routes or
  interfaces than the real device. File a GitHub issue in batfish/batfish or
  batfish/lab-validation and add a sickbay entry.
- **Config error in the lab**: fix the config, re-deploy, re-collect.
- **Expected difference**: management interfaces, pseudo-interfaces, etc. that
  Batfish intentionally doesn't model. Update the validator's exclusion logic.

## Convergence Expectations

Once a vJunos node is booted and SSH-reachable, routing protocol
convergence and config operations are fast:

- **BGP convergence** after config push: < 30 seconds for small labs
  (2-4 nodes, < 200 prefixes).
- **`commit check`**: < 5 seconds for any reasonable policy.
- **`commit`**: < 15 seconds for labs of this size.
- **Health-check after deploy**: SSH comes up ~3-5 min after
  `containerlab deploy`; BGP converges within seconds of SSH.

If a command hasn't completed within 2× its expected time, something
is wrong — investigate rather than retry with a longer timeout.

### Operational principles

- **Verify the tool works before looping.** Run the check command once
  interactively before wrapping it in a polling loop. If it fails on
  the first try, fix the command — don't blindly retry.
- **Prefer bulk operations.** Push 100 config lines via `load set
terminal` (< 5 seconds) rather than per-line `send_command_timing`
  (minutes). Use binary search to isolate failures in a batch.
- **No absurd timeouts.** A 60-minute timeout on a command expected to
  finish in 10 seconds masks bugs. Set timeouts at 2× expected runtime.
- **Keep progress visible.** health-check prints a line per node per
  poll. Piping it through `| tail` hides those lines until it exits, so a
  check that will never pass looks hung for the whole `--timeout`. While
  iterating, pass a short `--timeout` and read the output as it streams.

## Iterating on a Lab

To modify configs without full redeploy (saves 5-10 min boot time):

```bash
# Push new config to a node
ssh lab \
    'cd ~/lab && PYTHONPATH=src python3 -m lab_builder push-config mylab/topology.clab.yml r1 /path/to/new-config.txt'

# Re-collect just that node
ssh lab \
    'cd ~/lab && PYTHONPATH=src python3 -m lab_builder recollect mylab/topology.clab.yml r1 --output-dir /tmp/collected'
```

Then re-download and re-validate locally.

`push-config` commits on Junos, IOS XR, and SR OS. On the other vendors but
FortiOS it prints the session, with the node's answer to each line.

To look at a node or disturb it, such as by clearing a session before
collecting again, use `run`. Each argument is one command:

```bash
ssh lab \
    'cd ~/lab && PYTHONPATH=src python3 -m lab_builder run mylab/topology.clab.yml r1 "show ip bgp" "clear ip ospf process" --yes'
```

A command that asks to confirm needs `--yes`; without it `run` prints the
question and stops. `--vdom <name>` runs the commands in a FortiOS VDOM.
`--console` runs them on the serial console of a Junos VM (vJunos-router,
vJunos-switch, vJunosEvolved, or vSRX), for a node that SSH does not reach.
They share one session, so `configure` applies to the commands after it:

```bash
ssh lab \
    'cd ~/lab && PYTHONPATH=src python3 -m lab_builder run --console mylab/topology.clab.yml r1 "configure" "commit check"'
```

FRR and SONiC nodes give a Linux shell, so a routing
command there is `vtysh -c '...'` (with `sudo` on SONiC).

To restart one node and leave the others running, use containerlab. `<lab>`
is the topology's `name:`, and `-t ~/lab/mylab/topology.clab.yml` works in
place of `--name <lab>`:

```bash
ssh lab 'sudo containerlab restart --name <lab> --node r1'
```

`stop` and `start` take the same arguments, and stopping a node to start it
later tests which device comes up first. Afterwards, run `validate --timeout`
before `collect`. On cEOS, CSR1000v, and FRR, config pushed after the deploy
survives only if you save it first (`write memory`, in `vtysh` on FRR).

A FortiGate (tried on 8.0.3) does not come back: its container exits with
`Credential rejected`, so redeploy the lab. Stopping its peer and starting it
later still tests one of the two orders. A CSR1000v (17.03.08a) comes back,
but its container stays `unhealthy` and `validate --timeout` fails, so run
`validate` without `--timeout` until the checks pass. containerlab lists
[which nodes it cannot stop or start](https://containerlab.dev/cmd/start/#limitations).

To take a link down on a vrnetlab VM, shut the port in the device's own
CLI (`set status down` on FortiOS). `ip link set ethN down` in the
container leaves the VM's port up, because the VM's NIC is a separate tap
device.

### Pushing config to running Junos devices

When pushing config to a running vJunos device programmatically:

- **Use `load set terminal`** + paste all lines + `^D`. This is fast
  even for hundreds of lines. Do NOT push lines one at a time via
  netmiko's `send_command_timing` (~2s/line overhead).
- **Binary search on commit failure** — if bulk `commit check` fails,
  bisect the config into halves and re-check each. Isolates rejections
  in O(log N) commits instead of O(N).
- **Bracket syntax `[ A B ]`** cannot be reliably delivered through
  netmiko/SSH interactive sessions (`[` triggers Junos CLI multi-value
  entry mode). Use the desugared equivalent: two separate `set` lines
  (e.g., `community set A` + `community set B`). Junos stores them
  identically — `show configuration | display set` always emits the
  desugared form.
- **Large configs as startup**: if a config is too large or complex for
  interactive push, use it as the containerlab `startup-config`. If
  commit fails at boot, SSH never comes up (see
  [Troubleshooting](#troubleshooting)) — use a minimal startup config and
  push terms post-boot.

**Always re-collect after changing the lab.** The snapshot's
`configs/<node>/show_running-config.txt` and every file under
`show/<node>/` must come from the actual running device after your
change. Do not hand-edit collected show data to match an updated
startup config — the snapshot is the observed state of the real lab,
and editing it defeats the point of empirical validation. If you
change a startup config (e.g., add ECMP), redeploy (or push-config)
and re-run `collect` + `build-snapshot`.

### Adding or editing `checks.yaml`

`checks.yaml` lives alongside the topology in `snapshots/<lab>/source/`
and defines preconditions the lab must satisfy before collection
(interfaces up, specific routes learned, BGP peers Established). It can
also name [commands to collect](#commands-a-lab-names). To add or iterate
on one:

1. Write `snapshots/<lab>/source/checks.yaml` (see
   `snapshots/junos_evpn_type5/source/checks.yaml` for the schema).
2. Upload to the EC2 box alongside the topology and run:
   ```bash
   ssh lab \
       'cd ~/lab && PYTHONPATH=src python3 -m lab_builder validate mylab/topology.clab.yml --checks mylab/checks.yaml --timeout 600'
   ```
3. Adjust checks until everything passes against the deployed lab,
   then commit the final version to `snapshots/<lab>/source/`.

## What to check in

Only commit artifacts that were actually produced by (or fed into)
the lab process. Build inputs and collected outputs both live under
`snapshots/<lab>/`:

- `snapshots/<lab>/source/` — the inputs used to build the lab:
  `topology.clab.yml`, startup `configs/*.cfg`, and `checks.yaml`
  (if any). These must match what was last deployed to produce the
  snapshot.
- `snapshots/<lab>/configs/`, `show/`, `batfish/`, `validation/` —
  the outputs collected from the running lab plus hand-authored
  `batfish/layer1_topology.json` and `validation/sickbay.yaml`.

Do not commit files you did not exercise end-to-end. If `checks.yaml`
was never run against the lab, don't check it in yet — run it first.
If startup configs drifted from what produced the snapshot, either
redeploy+re-collect or revert the configs.

## Scripts Reference

| Script                 | Where it runs | Purpose                                                    |
| ---------------------- | ------------- | ---------------------------------------------------------- |
| `ec2-launch.sh`        | Local         | Launch EC2 with KVM, Docker, containerlab, images from S3  |
| `ec2-status.sh`        | Local         | Show all lab-validation instances, warn about orphans      |
| `ec2-teardown.sh`      | Local         | Terminate instance and clean up                            |
| `upload-image.sh`      | Local         | Upload OVA, qcow2, and container images to S3 (idempotent) |
| `build-aoscx-image.sh` | EC2           | Build and cache the Aruba vrnetlab Docker image            |
| `build-sonic-image.sh` | EC2           | Build and cache the SONiC vrnetlab Docker image            |
| `build-image.sh`       | EC2           | Build vrnetlab Docker image from qcow2, upload to S3       |
| `ec2-setup.sh`         | EC2 (auto)    | Bootstrap script, runs as user-data                        |

## lab_builder CLI Reference

Run on EC2 as `PYTHONPATH=src python3 -m lab_builder <command>`:

| Command                                                                  | Purpose                              |
| ------------------------------------------------------------------------ | ------------------------------------ |
| `deploy <topo.yml>`                                                      | Deploy containerlab topology         |
| `inspect <topo.yml>`                                                     | Show discovered nodes and IPs        |
| `health-check <topo.yml> [--timeout N]`                                  | Wait for boot + routing convergence  |
| `validate <topo.yml> --checks FILE [--timeout N]`                        | Run topology-level validation checks |
| `collect <topo.yml> --output-dir DIR`                                    | Collect show commands from all nodes |
| `recollect <topo.yml> NODE --output-dir DIR`                             | Re-collect one node                  |
| `push-config <topo.yml> NODE FILE`                                       | Push config lines to a node          |
| `run <topo.yml> NODE CMD... [--yes]`                                     | Run show or clear commands on a node |
| `build-snapshot <topo.yml> --name N --collected-dir D --snapshots-dir S` | Package as snapshot                  |
| `destroy <topo.yml>`                                                     | Tear down topology                   |

## Show Commands Collected

### Juniper (vJunos)

| Command                                                 | Goes to           | Purpose                            |
| ------------------------------------------------------- | ----------------- | ---------------------------------- |
| `show configuration \| display set`                     | `configs/<node>/` | Device config                      |
| `show route \| display json`                            | `show/<node>/`    | Main routing table                 |
| `show route protocol bgp detail \| display json`        | `show/<node>/`    | BGP routes (incl. communities)     |
| `show route table bgp.evpn.0 extensive \| display json` | `show/<node>/`    | AS paths of originated EVPN routes |
| `show interfaces \| display json`                       | `show/<node>/`    | Interface properties               |
| `show route instance \| display json`                   | `show/<node>/`    | VRF info                           |
| `show version \| display json`                          | `show/<node>/`    | Software version                   |
| `show bgp neighbor \| display json`                     | `show/<node>/`    | BGP peer status                    |
| `show ospf neighbor \| display json`                    | `show/<node>/`    | OSPF status                        |
| `show isis adjacency \| display json`                   | `show/<node>/`    | ISIS status                        |
| `show spanning-tree interface detail \| display json`   | `show/<node>/`    | Spanning-tree edge ports           |
| `show bridge domain \| display json` (vJunos-router)    | `show/<node>/`    | Ports of each bridge domain        |
| `show vlans \| display json` (vJunos-switch)            | `show/<node>/`    | Ports of each VLAN                 |

### Arista (cEOS)

| Command                                        | Goes to           | Purpose                |
| ---------------------------------------------- | ----------------- | ---------------------- |
| `show running-config`                          | `configs/<node>/` | Device config          |
| `show ip route vrf all \| json`                | `show/<node>/`    | Main routing table     |
| `show ip bgp vrf all \| json`                  | `show/<node>/`    | BGP routes             |
| `show bgp ipv4 unicast detail vrf all \| json` | `show/<node>/`    | BGP route communities  |
| `show ip bgp neighbors vrf all \| json`        | `show/<node>/`    | BGP peer details       |
| `show interfaces \| json`                      | `show/<node>/`    | Interface properties   |
| `show vrf \| json`                             | `show/<node>/`    | VRF info               |
| `show version \| json`                         | `show/<node>/`    | Software version       |
| `show bgp evpn \| json`                        | `show/<node>/`    | EVPN routes            |
| `show bgp evpn detail \| json`                 | `show/<node>/`    | EVPN route communities |
| `show ip ospf neighbor \| json`                | `show/<node>/`    | OSPF status            |
| `show isis neighbors \| json`                  | `show/<node>/`    | ISIS status            |

### Cisco NX-OS (N9Kv)

| Command                    | Goes to           | Purpose              |
| -------------------------- | ----------------- | -------------------- |
| `show running-config`      | `configs/<node>/` | Device config        |
| `show interface`           | `show/<node>/`    | Interface properties |
| `show ip route vrf all`    | `show/<node>/`    | Main routing table   |
| `show ip bgp vrf all`      | `show/<node>/`    | BGP routes           |
| `show ip bgp all neighbor` | `show/<node>/`    | BGP peer details     |
| `show version`             | `show/<node>/`    | Software version     |
| `show vrf`                 | `show/<node>/`    | VRF info             |

### Cisco IOS-XE (CSR1000v)

| Command                    | Goes to           | Purpose               |
| -------------------------- | ----------------- | --------------------- |
| `show running-config`      | `configs/<node>/` | Device config         |
| `show version`             | `show/<node>/`    | Software version      |
| `show interfaces`          | `show/<node>/`    | Interface properties  |
| `show ip route`            | `show/<node>/`    | Global routing table  |
| `show vrf`                 | `show/<node>/`    | VRF list              |
| `show ip route vrf <name>` | `show/<node>/`    | Per-VRF routing table |
| `show ip bgp all`          | `show/<node>/`    | BGP routes, all AFs   |
| `show ip bgp all detail`   | `show/<node>/`    | BGP paths, all AFs    |
| `show ip bgp all neighbor` | `show/<node>/`    | BGP peer details      |
| `show ip ospf neighbor`    | `show/<node>/`    | OSPF status           |
| `show clns neighbors`      | `show/<node>/`    | IS-IS status          |
| `show ip eigrp neighbors`  | `show/<node>/`    | EIGRP status          |
| `show ip eigrp topology`   | `show/<node>/`    | EIGRP topology table  |
| `show ip protocols`        | `show/<node>/`    | Routing protocols     |

The collector runs `show ip route vrf <name>` for each VRF in `show vrf`,
including `clab-mgmt`.

### Cisco IOS XR (XRv, XRv9k)

| Command                      | Goes to           | Purpose              |
| ---------------------------- | ----------------- | -------------------- |
| `show running-config`        | `configs/<node>/` | Device config        |
| `show version`               | `show/<node>/`    | Software version     |
| `show interfaces`            | `show/<node>/`    | Interface properties |
| `show route`                 | `show/<node>/`    | Global routing table |
| `show route vrf all`         | `show/<node>/`    | All VRF routes       |
| `show bgp all all`           | `show/<node>/`    | BGP routes, all AFs  |
| `show bgp all all neighbors` | `show/<node>/`    | BGP peer details     |
| `show bgp vrf all neighbors` | `show/<node>/`    | BGP peers in VRFs    |
| `show ospf neighbor`         | `show/<node>/`    | OSPF status          |

The collector first runs `terminal exec prompt no-timestamp`; the
IosXrValidator parsers do not accept the timestamp line. eth1 maps to
GigabitEthernet0/0/0/0. health-check covers BGP only, and validate covers
interface_up, route_exists (IPv4), and bgp_peer_established.

### Cisco ASA (ASAv)

| Command               | Goes to           | Purpose              |
| --------------------- | ----------------- | -------------------- |
| `show running-config` | `configs/<node>/` | Device config        |
| `show version`        | `show/<node>/`    | Software version     |
| `show interface`      | `show/<node>/`    | Interface properties |
| `show route`          | `show/<node>/`    | Routing table        |
| `show bgp`            | `show/<node>/`    | BGP routes           |
| `show bgp neighbors`  | `show/<node>/`    | BGP peer details     |
| `show ospf neighbor`  | `show/<node>/`    | OSPF status          |

eth1 maps to GigabitEthernet0/0; Management0/0 is management. AsaValidator
leaves out Management0/0 and its routes, and reads `show bgp` only when it
prints `% BGP not active`. health-check covers BGP only, and validate covers
interface_up, route_exists (global table), bgp_peer_established, and
packet_tracer.

### Fortinet FortiOS (FortiGate VM)

| Command                             | Goes to           | Purpose                  |
| ----------------------------------- | ----------------- | ------------------------ |
| `show`                              | `configs/<node>/` | Device config            |
| `get system status`                 | `show/<node>/`    | Software version         |
| `get system interface`              | `show/<node>/`    | Interface properties     |
| `get system interface physical`     | `show/<node>/`    | Physical interface speed |
| `get router info routing-table all` | `show/<node>/`    | Routing table            |
| `get router info bgp network`       | `show/<node>/`    | BGP routes               |
| `get router info bgp summary`       | `show/<node>/`    | BGP peer status          |
| `get router info bgp neighbors`     | `show/<node>/`    | BGP peer details         |
| `get router info ospf neighbor`     | `show/<node>/`    | OSPF status              |

eth1 maps to port2; port1 is management. health-check covers BGP and OSPF,
and validate covers interface_up, route_exists, and bgp_peer_established.

In multi-VDOM mode, `get system status` reports `Virtual domain
configuration: multiple`. Interface commands then work only under
`config global` and routing commands only in a VDOM, so the collector
runs them in those contexts and writes each VDOM's routing output to
`vdom_<name>_<command>.txt`. health-check does not enter a VDOM; a check
in `checks.yaml` does when it names one (see `vdom` under "Validate Lab
State"). vrnetlab cannot switch to multi-VDOM mode from a startup
config, since FortiOS asks to confirm and logs out; boot without one and
use `push-config`, which answers the prompt and logs back in. See
`snapshots/fortios_vdom_static/source/`.

The evaluation VM allows one traffic VDOM. A second VDOM can be created
once root is an admin VDOM (`set vdom-type admin` under
`config system settings`). An admin VDOM has no `config firewall policy`,
so two VDOMs cannot both have firewall policies. See
`snapshots/fortios_vdom_address_names/source/`, on FortiOS 8.0.3.

### Nokia SR OS (SR-SIM)

SR OS runs MD-CLI. It does NOT support Junos-style `show … | display json`, but it
DOES emit JSON from the **`info`** family: `info json <path>` (json modifier BEFORE the
path) renders config or operational state as JSON keyed by the YANG modules. Automation
reads the operational `state` branch with `info json /state …` — the SR OS analog of
`show | display json`. (Confirmed live on SR-SIM 26.3.R1, 2026-06-05; 26.3.R1 MD-CLI
Quick Reference, Table 4.) A few plain-text `show router …` are also captured for humans.

| Command                                         | Goes to           | Purpose                   |
| ----------------------------------------------- | ----------------- | ------------------------- |
| `admin show configuration`                      | `configs/<node>/` | Device config (MD-CLI)    |
| `info json /state system`                       | `show/<node>/`    | System state (JSON)       |
| `info json /state router "Base" interface *`    | `show/<node>/`    | Interface state (JSON)    |
| `info json /state router "Base" route-table`    | `show/<node>/`    | Main routing table (JSON) |
| `info json /state router "Base" bgp neighbor *` | `show/<node>/`    | BGP peer state (JSON)     |
| `info json /state router "Base" bgp rib`        | `show/<node>/`    | BGP RIB (JSON)            |
| `info json /state router "Base" ospf *`         | `show/<node>/`    | OSPF state (JSON)         |
| `info json /state router "Base" isis *`         | `show/<node>/`    | ISIS state (JSON)         |
| `show version` + `show router …`                | `show/<node>/`    | Plain-text cross-check    |

### SONiC (sonic-vm)

SSH lands in a bash shell; FRR commands go through the host `vtysh`
wrapper. Batfish reads each device from `sonic_configs/<node>/`.

| Command                                         | Goes to                               | Purpose                    |
| ----------------------------------------------- | ------------------------------------- | -------------------------- |
| `sonic-cfggen -d --print-data`                  | `sonic_configs/<node>/config_db.json` | Running config_db          |
| `vtysh -c 'show running-config'`                | `sonic_configs/<node>/frr.conf`       | FRR config                 |
| `show interfaces status`                        | `show/<node>/`                        | Front-panel port state     |
| `show ip interfaces`, `show ipv6 interfaces`    | `show/<node>/`                        | L3 interface addresses     |
| `vtysh -c 'show interface vrf all'`             | `show/<node>/`                        | FRR/kernel interface state |
| `vtysh -c 'show ip route vrf all json'`         | `show/<node>/`                        | Main routing table         |
| `vtysh -c 'show bgp vrf all ipv4 unicast json'` | `show/<node>/`                        | BGP routes                 |
| `vtysh -c 'show bgp vrf all summary json'`      | `show/<node>/`                        | BGP peer status            |
| `show version`, `show vlan brief`, `show vrf`   | `show/<node>/`                        | Software version, VLANs    |

## Snapshot Directory Structure

The output matches the lab-validation framework's expected layout:

```
snapshots/<name>/
├── source/                   # build inputs (hand-authored)
│   ├── topology.clab.yml
│   ├── configs/              # startup configs in vendor source format
│   │   └── <node>.cfg
│   ├── checks.yaml           # optional preconditions
│   └── README.md             # optional lab notes
├── configs/                  # collected from running device
│   ├── <node1>/
│   │   └── show_configuration_|_display_set.txt
│   └── <node2>/
│       └── show_configuration_|_display_set.txt
├── show/
│   ├── host_nos.txt          # {"node1": "junos", "node2": "junos"}
│   ├── <node1>/
│   │   ├── show_route_|_display_json.txt
│   │   ├── show_route_protocol_bgp_|_display_json.txt
│   │   ├── show_interfaces_|_display_json.txt
│   │   └── ...
│   └── <node2>/
│       └── ...
└── validation/               # optional
    ├── sickbay.yaml          # expected failure entries
    └── parse_warnings.yaml   # parser-rejection assertions (see below)
```

### `validation/sickbay.yaml` (optional)

Each entry marks a test as an expected failure:

```yaml
entries:
  - hostname: nx1|nx2 # regular expression; omit for tests with no host
    test_name: test_evpn_rib_routes
    failures: [":32777'", ":32797'"]
    skip:
      reason: https://github.com/batfish/batfish/issues/10739
  - hostname: nx1|nx2
    test_name: test_evpn_rib_routes
    failures: ["Device only: NxosEvpnRoute("]
    skip:
      reason: https://github.com/batfish/lab-validation/issues/156
```

`skip.skip_type` is `xfail` (the default: run the test, and expect it to
fail) or `dont_run`.

`failures` is optional. Without it, any `ValidationError` is expected,
and a new difference in the same test and host goes unseen. With it:

- Each text is a plain substring of one failure. A failure is one entry
  of the validator's result with its detail, or one item of a detail that
  is a dict or list, as the test prints it. `10.1.1.0/24` is also in
  `110.1.1.0/24`, so write a prefix with its quote: `"'10.1.1.0/24'"`.
- The test xfails only if every failure contains a listed text and every
  listed text is in some failure. Otherwise it fails.
- Several entries may match one test and host if each has `failures`.
  When the issue of one is fixed, the test fails until that entry is
  removed.
- `failures` cannot be empty, or used with `dont_run`.

A test with no failures fails as a strict XPASS, with or without
`failures`.

### `validation/parse_warnings.yaml` (optional)

Without this file, `test_recognized_lines` still fails a host for each line of
its collected config that Batfish reports as unrecognized syntax and that is
also in the host's file in `source/configs/` (`<host>.cfg`, `<host>.conf`):

- Junos: a collected `set` line counts if its words after `set` appear in
  order in one statement of the source.
- FortiOS: the line and the `config` and `edit` lines around it must be the
  same. `end` and `next` do not count.
- Others: the text is equal, with spaces collapsed.

A line that only the device wrote fails nothing, and neither does any line of
a host without a source file. Each line is one failure, quoted. There are two
exceptions:

- A line that matters to the lab gets a sickbay entry for
  `test_recognized_lines` with `failures` and the Batfish issue.
- A line that is right to ignore in any lab goes in `IGNORED_LINES` in
  `lab_tests/parse_warnings.py`, with its reason.

`expects_recognized` entries, each a `host` and a `contains` substring, make
the test fail for lines that the source file does not have, such as those the
device writes itself.

`expects_supported` entries, with the same fields, are for
`test_supported_lines`: it fails for each line of the host's collected config
that contains the substring and that Batfish gives the parse warning "This
feature is not currently supported". A host without such an entry skips it.

Without this file, every host is also asserted to produce zero FATAL parse warnings
(`Parse warning (redflag)` rows whose `Details` start with `FATAL:`). To
assert that a host _should_ produce a FATAL warning — e.g., a snapshot
that exists to verify parser rejection like
`snapshots/junos_commit_check/` — add an `expects_fatal_warning` entry
naming the host and a `contains` substring that must appear in the
warning details. `expects_risky_warning` uses the same fields to assert
RISK warnings. Multiple entries may name the same host. With
`strict: true`, every red flag must match an expectation, and the warning
count must equal the number of expectations. A host with no expectations
must then produce no red flags.

To suppress a known FATAL warning on a host, sickbay
the `test_parse_warnings` test for that host in
`validation/sickbay.yaml`.

## EC2 Instance Details

### Instance Types

Default is **m8i.2xlarge** (8 vCPU, 32 GB RAM). These support nested
virtualization via `--cpu-options NestedVirtualization=enabled`, which vrnetlab
needs to run VM-based router images inside Docker containers.

| Instance    | vCPU | RAM   | ~$/hr  | Routers |
| ----------- | ---- | ----- | ------ | ------- |
| m8i.xlarge  | 4    | 16 GB | ~$0.23 | 1-2     |
| m8i.2xlarge | 8    | 32 GB | ~$0.46 | 2-4     |
| m8i.4xlarge | 16   | 64 GB | ~$0.92 | 4-8     |

Each vJunos-router needs ~5 GB RAM and 4 vCPUs.

For spot pricing (~70% cheaper), add `--spot`.

### ec2-launch.sh Options

```
--instance-type TYPE   EC2 instance type (default: m8i.2xlarge)
--key-name NAME        Use existing EC2 key pair (auto-created if omitted)
--timeout-hours N      Auto-terminate after N hours (default: 4)
--spot                 Request spot instance
--images FILTER        Comma-separated list of images to load (default: all)
                       Available: aoscx, asav, ceos, csr1000v, fortios, xrv, xrv9k,
                       vjunos-router, vjunos-switch, vjunos-evolved, nxos,
                       sonic, srsim, all
```

Setup prints a `WARNING: no <name> image was loaded` line for each name in
`--images` that nothing in the bucket gave.

For example, `--images ceos` loads only the Arista cEOS image, skipping
the large Juniper VM images and reducing bootstrap time from ~5 min to
~2 min.
Labs whose image comes from a public registry need no S3 images: the
`frr` kind pulls `quay.io/frrouting/frr` at deploy time, so pass
`--images none`.

### Networking

The instance runs in a private subnet of the default VPC with no public IP.
It reaches the internet through a NAT gateway and S3 through a gateway
endpoint. VPC Block Public Access in `block-ingress` mode drops traffic
through an internet gateway, including replies to connections the
instance opens, but allows traffic through a NAT gateway.

`ec2-launch.sh` creates the private subnet (`lab-validation-private`, the
first free /20 from 172.31.128.0), its route table, and the S3 endpoint
once and keeps them; they are free. It creates a NAT gateway and Elastic
IP on each launch, or reuses one an earlier launch left behind, and
`ec2-teardown.sh` deletes them. Instances launched from different hosts
into one account share the NAT gateway, so `ec2-teardown.sh` keeps it
while another lab-validation instance is pending or running, and that
instance's teardown deletes it. An instance that auto-terminates deletes
its NAT gateway a minute before shutting down, whether or not another
instance uses it; the next launch or teardown releases the Elastic IP.
All of these carry the tag `Project=lab-validation`.

Lab nodes have no internet access. `ec2-setup.sh` drops traffic forwarded
from containerlab's management bridges (`br-*`) out the instance's
uplink, so emulated devices cannot reach license, update, or cloud
services. Image builds use `docker0` and are not affected.

### Cost Safety

- Auto-terminate alarm after 4 hours (configurable)
- NAT gateway (~$0.045/hr) deleted by the last instance's teardown or at
  auto-terminate
- `ec2-status.sh` warns about orphaned instances
- The launch script prevents creating multiple tracked instances

### What Gets Installed (ec2-setup.sh)

- Docker CE
- containerlab (from netdevops apt repo)
- KVM/QEMU tools (qemu-kvm, libvirt)
- Python 3 with netmiko, paramiko, PyYAML, awscli
- Pre-built Docker images from S3 (or builds from qcow2 as fallback)

## Lab Design Principles

- **Simplicity**: minimum routers to demonstrate the feature (2-3 typical)
- **Feature isolation**: one feature per lab
- **Corner cases**: misconfigurations, asymmetric settings, boundary values
- **Determinism**: eliminate ties that can be broken differently by the
  device vs. Batfish, or non-deterministically across reboots (e.g.,
  some vendors' default BGP tiebreaker is "oldest path"). Common
  techniques, using whatever the vendor's equivalent CLI is:
  - **Deterministic tiebreakers**: force tiebreaks to use router-id
    rather than path age.
  - **ECMP**: enable multipath so equal-cost paths are all active,
    sidestepping tiebreakers entirely.
  - **Differentiated candidates**: give routes distinct local-prefs,
    MEDs, or AS-path lengths so best-path selection is unambiguous
    before the tiebreak stage.
- **Documentation**: README explaining what the lab tests and why

## Supported Vendor Profiles

| containerlab kind       | Vendor              | Default creds      | Boot time | KVM required |
| ----------------------- | ------------------- | ------------------ | --------- | ------------ |
| `juniper_vjunosrouter`  | Junos (MX)          | admin / admin@123  | 5-10 min  | Yes          |
| `juniper_vjunosswitch`  | Junos (QFX)         | admin / admin@123  | 5-10 min  | Yes          |
| `juniper_vjunosevolved` | Junos Evolved (PTX) | admin / admin@123  | ~15 min   | Yes          |
| `juniper_vsrx`          | Junos (vSRX 3.0)    | admin / admin@123  | 2-3 min   | Yes          |
| `juniper_crpd`          | Junos cRPD          | root / clab123     | ~1 min    | No           |
| `arista_ceos`           | Arista EOS          | admin / admin      | ~1 min    | No           |
| `cisco_n9kv`            | Cisco NX-OS (N9Kv)  | admin / admin      | 5-10 min  | Yes          |
| `cisco_csr1000v`        | Cisco IOS-XE        | admin / admin      | ~2 min    | Yes          |
| `cisco_xrv`             | Cisco IOS XR (XRv)  | clab / clab@123    | ~3 min    | Yes          |
| `cisco_xrv9k`           | Cisco IOS XR (9000) | clab / clab@123    | ~7 min    | Yes          |
| `cisco_asav`            | Cisco ASA           | admin / CiscoAsa1! | ~3 min    | Yes          |
| `fortinet_fortigate`    | Fortinet FortiOS    | admin / admin      | ~1 min    | Yes          |
| `nokia_srsim`           | Nokia SR OS (SR-1)  | admin / admin      | ~2 min    | No\*         |
| `aruba_aoscx`           | Aruba AOS-CX        | admin / admin      | ~2 min    | Yes          |
| `sonic-vm`              | SONiC (VS)          | admin / admin      | ~2 min    | Yes          |
| `frr`                   | FRRouting           | root / SSH key     | ~10 s     | No           |

\* SR-SIM is a native container, but the install guide specifies Intel x86
and will not boot on ARM. Our default m8i instances satisfy this.

**Junos platform selection**: vJunos-router (MX) does NOT support `family
ethernet-switching`, VLANs with IRBs, or EVPN bridge domains. Labs that use
these features must use vJunos-switch (QFX). Use vJunos-router only for
pure IP routing (underlay, L3VPN, route reflectors, CE devices).

**Junos on vJunos**:

- vJunos-router's FPC does not come online unless the node has a data
  link; it has been seen to stay in `Testing` and reboot every 900 s. A
  one-node lab that needs a `ge-` or tunnel interface must cable a port,
  even port to port on that node, as
  `snapshots/junos_logical_tunnel_peer_unit/source/topology.clab.yml`
  does.
- `chassis fpc 0 pic 0 tunnel-services` creates its interfaces on port 10:
  `lt-0/0/10`, `gr-0/0/10`.
- The images' base config sets `system host-name` to the node's name. A
  lab that needs it absent, or set only in a group, puts
  `delete: host-name;` inside `system { }`, as
  `snapshots/junos_apply_groups_host_name/source/configs/r1.cfg` does.
- vrnetlab gives the management interface 10.0.0.15/24 (gateway 10.0.0.2)
  and 2001:db8::2/64, so pick other subnets for a lab. With a LAN of
  10.0.0.0/24, a vJunos-router's pings to LAN addresses failed with
  `sendto: Can't assign requested address`, and its static ARP entries were
  not installed.

**Arista cEOS**: Container-native EOS image. No KVM required, boots in
under a minute. Startup configs use standard EOS CLI format. cEOS-64
(64-bit) is required for containerlab. `containerlab destroy` without
`--cleanup` keeps the node's flash, and the next `containerlab deploy`
boots the startup-config saved there instead of your edited one. Pass
`--cleanup` to `destroy` or `--reconfigure` to `deploy`; `lab_builder
destroy` and `lab_builder deploy` already do.

**Cisco NX-OS (N9Kv)**: Nexus 9000v virtual switch image running NX-OS.
Requires KVM (vrnetlab-based). Startup configs use standard NX-OS CLI
format. Interface mapping: eth1 → Ethernet1/1, eth2 → Ethernet1/2, etc.

**Nokia SR OS (SR-SIM)**: Native container loaded from `srsim.tar.xz` via
`docker load` (image tag `localhost/nokia/srsim:<version>`). Requires a Nokia
license mounted at `/nokia/license/license.txt`; in containerlab this is the
`license:` key under the `nokia_srsim` kind, and SR-SIM will not boot without
a valid one (license rejection happens inside the container, not at deploy).
Datapath interface mapping differs from other vendors: the containerlab link
endpoint encodes the SR OS port directly (`e1-1-c1-1` → port `1/1/c1/1`).
See `examples/srsim-ceos-ebgp/`.

## Troubleshooting

**SSH connection refused after deploy**: vJunos-router takes 5-10 minutes to
boot. Wait for `(healthy)` in `containerlab inspect` output before attempting
SSH.

**Junos VM is `(healthy)` but SSH never answers**: `health-check` and
`validate --timeout` then print what the node's serial console says to
`show system core-dumps` and `commit check`. The container turns
`(healthy)` because vrnetlab waits only for the login prompt. Two causes
are known:

- A startup config that Junos refused to commit. The console's login
  banner says `Amnesiac`, the prompt is `admin>` with no host name, and SSH
  fails with `Error reading SSH protocol banner`. The config is loaded, so
  `show configuration` prints it as if it were in force, but
  `show system commit` lists only the image's own commit. `docker logs`
  shows the `Amnesiac` banner but not the error, which `commit check`
  prints. Seen on vJunos-router 25.4R1.12.
- rpd dumping core until it is no longer restarted, which takes the
  management instance down with it. `show system core-dumps` lists the
  cores. A refused config can do this: the community member
  `target:655360:*` did on vJunos-router 25.4R1.12, where `commit check`
  then took over two minutes and left another core. A config that `commit`
  accepts can do it too (seen on vJunos-switch), so a clean `commit check`
  does not rule rpd out.

Fix the startup config and redeploy. To run other commands on the console,
use [`run --console`](#step-45-validate-lab-state).

**`ssh lab` hangs or "TargetNotConnected"**: the SSM agent registers ~30-60s
after the instance enters `running`. Confirm registration with
`aws ssm describe-instance-information`. If it never registers, the instance
has no outbound path to the SSM endpoints (it needs the auto-assigned public
IP + internet gateway, or VPC endpoints) — check it was launched in a subnet
with internet egress. `Bad SSM document` / `command not found` means the
local **session-manager-plugin** is missing (see Prerequisites).

**`ec2-launch.sh` says "no AWS region configured"**: set the region via
`AWS_REGION`/`AWS_DEFAULT_REGION` (the script now honors both) or
`aws configure set region <region>`. Use the region where the image S3 bucket
lives.

**`Unknown parameter in CpuOptions: "NestedVirtualization"`**: the AWS CLI is
older than 2.34 (see Prerequisites); upgrade it.

**Startup config not applied**: Configs must be in curly-brace format, not
set format. vrnetlab concatenates the config with its init.conf and mounts
it as a USB config disk.

**KVM not available**: Verify the instance type supports nested virtualization
(M8i/C8i/R8i families) and that `--cpu-options NestedVirtualization=enabled`
was used at launch. Check with `ls /dev/kvm` on the instance.

**Docker image not loaded**: Check `docker images | grep vjunos`. If empty,
the S3 bucket may not have the Docker tarball. The setup script falls back to
building from qcow2 if available.

**Node names wrong in collected data**: containerlab names containers as
`clab-<topology>-<node>`. The lab_builder extracts node names by stripping
this prefix. If node names contain hyphens, verify with
`python3 -m lab_builder inspect topology.clab.yml`.
