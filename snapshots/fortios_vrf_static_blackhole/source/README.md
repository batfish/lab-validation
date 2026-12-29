# fortios_vrf_static_blackhole

One FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3) and
two FRR routers. port2 is in VRF 0 and port3 in VRF 1. Each VRF has one
static route through its own neighbor, and there are two blackhole
static routes:

- 203.0.113.0/24, `set blackhole enable` with no `vrf` setting;
- 198.18.1.0/24, `set blackhole enable` and `set vrf 1`.

```text
                 10.0.12.0/30                    10.0.23.0/30
  r1 eth1 ------------------ port2 fgt port3 ------------------ eth1 r2
                             VRF 0     VRF 1
```

On the device, a blackhole static route is in the routing table of its
`vrf` setting only, shown as `is a summary, Null`. A route configured
without `vrf` has the default, 0: the device's own `show` prints it with
`set vrf 0`, and it is in VRF 0 and not in VRF 1. The route with
`set vrf 1` is in VRF 1 and not in VRF 0. The routes through a device
are in their device's VRF, as in `fortios_vrf_static`. The same holds
across redeploys, with port2 and port3 flapped, and with the blackhole
routes deleted and added again in the other order.

batfish/batfish#10629 puts a FortiOS static route in the VRF of its
device. A blackhole route has no device, and Batfish puts it in every
VRF of its VDOM; it does not parse `set vrf` under `config router
static`. The lab covers that gap (batfish/lab-validation#309).

`checks.yaml` checks that both links are up and that each of the four
static routes is in the VRF the device puts it in.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name fortios_vrf_static_blackhole --collected-dir collected --snapshots-dir snapshots
```

## Results

Sickbayed:

- fgt main RIB: Batfish has each blackhole route in both VRFs
  (batfish/lab-validation#309).
