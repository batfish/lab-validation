# fortios_vdom_static

The `fortios_vrf_static` lab with the FortiGate in multi-VDOM mode. One
FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3) and two FRR
routers. All interfaces are in VDOM root: port2 in VRF 0 and port3 in VRF

1. Each VRF has one static route through its own neighbor, configured in
   `config vdom` / `edit root`.

```text
                 10.0.12.0/30                    10.0.23.0/30
  r1 eth1 ------------------ port2 fgt port3 ------------------ eth1 r2
                             VRF 0     VRF 1
                             (VDOM root)
```

In multi-VDOM mode, `show` prints the configuration in VDOM form: a
`config vdom` block listing the VDOMs, `config global` with the
interfaces, then `config vdom` / `edit root` with the routing
configuration. The lab covers parsing that form, from
batfish/batfish#10548.

The evaluation VM allows only the root VDOM. In multi-VDOM mode, `config
vdom` / `edit vd2` fails with "Could not create VD, all VD licenses have
been used." So this lab cannot cover static route IDs shared by two
VDOMs, which #10548 also raised.

## Startup config

vrnetlab cannot switch a FortiGate to multi-VDOM mode from a startup
config: FortiOS asks to confirm and then logs the admin out. fgt boots
without one, and `configs/fgt.cfg` is pushed after boot with
`lab_builder push-config`, which answers the prompt and logs back in.

## Collection

Routing commands fail outside a VDOM in multi-VDOM mode, and interface
commands outside `config global`. The collector finds the VDOMs with
`get system vdom-property` and writes each VDOM's routing output to
`vdom_<name>_<command>.txt`. health-check and validate do not run in a
VDOM, so this lab has no checks.yaml.

## Build

```bash
# On the EC2 host, after ec2-launch.sh --images fortios:
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder push-config topology.clab.yml fgt configs/fgt.cfg
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name fortios_vdom_static --collected-dir collected --snapshots-dir snapshots
```

## Results

fgt's interfaces, main RIB, and BGP RIB validate: Batfish parses the
multi-VDOM form and puts each static route in its device's VRF. Sickbayed:

- FRR loopback bandwidth (batfish/lab-validation#43).
