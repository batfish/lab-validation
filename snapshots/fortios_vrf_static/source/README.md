# fortios_vrf_static

One FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3) and
two FRR routers. port2 is in VRF 0 and port3 in VRF 1, and each VRF has
one static route through its own neighbor.

```text
                 10.0.12.0/30                    10.0.23.0/30
  r1 eth1 ------------------ port2 fgt port3 ------------------ eth1 r2
                             VRF 0     VRF 1
```

On the device, a static route is in the routing table of its device's
VRF only: VRF 0 has 192.0.2.0/24 and vrnetlab's management default
route, and VRF 1 has 198.51.100.0/24.

The lab covers batfish/batfish#10548, which reports this for VDOMs. The
evaluation VM cannot create a second VDOM ("all VD licenses have been
used"), and Batfish puts every static route in every VRF of every VDOM,
so VRFs within the root VDOM show the same bug.

## Build

```bash
# On the EC2 host, after ec2-launch.sh --images fortios:
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name fortios_vrf_static --collected-dir collected --snapshots-dir snapshots
```

## Results

Sickbayed:

- fgt main RIB: Batfish has each static route in both VRFs
  (batfish/batfish#10548).
- FRR loopback bandwidth (batfish/lab-validation#43).
