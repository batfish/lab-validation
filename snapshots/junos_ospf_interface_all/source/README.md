# junos_ospf_interface_all

Shows which interfaces Junos puts in OSPF, and at what cost, when an area
has `interface all` with a metric (batfish/batfish#6399).

```
protocols {
    ospf {
        area 0.0.0.0 {
            interface all {
                metric 7;
            }
            interface ge-0/0/1.0;
        }
    }
}
routing-instances {
    VR {
        instance-type virtual-router;
        protocols {
            ospf {
                area 0.0.0.0 {
                    interface all {
                        metric 9;
                    }
                }
            }
        }
    }
}
```

Three cases on one router:

- ge-0/0/0.0 and lo0.0 are named only by the master's `interface all`.
- ge-0/0/1.0 is also named explicitly, with no settings of its own. The
  lab shows whether it keeps `metric 7` from `interface all` or falls back
  to the default cost.
- ge-0/0/2.0 and lo0.1 are in the virtual-router VR, which has its own
  `interface all`.

## Topology

dut (vJunos-router) runs OSPF area 0 with r1 and r2 (FRR) in the master
instance and with r3 (FRR) in VR, each on its own broadcast link. The FRR
routers cost their links 10; their loopbacks cost 0.

| Link | dut        | Instance | peer    | Subnet        |
| ---- | ---------- | -------- | ------- | ------------- |
| 1    | ge-0/0/0.0 | master   | r1 eth1 | `10.0.1.0/30` |
| 2    | ge-0/0/1.0 | master   | r2 eth1 | `10.0.2.0/30` |
| 3    | ge-0/0/2.0 | VR       | r3 eth1 | `10.0.3.0/30` |

Loopbacks: dut lo0.0 `10.255.0.1/32` and lo0.1 (VR) `10.255.1.1/32`, r1
`10.255.0.11/32`, r2 `10.255.0.12/32`, r3 `10.255.1.13/32`.

Each interface's cost on dut shows up in a route metric:

| Route                          | Metric                        |
| ------------------------------ | ----------------------------- |
| dut to `10.255.0.11/32` (r1)   | cost of dut's ge-0/0/0.0      |
| dut to `10.255.0.12/32` (r2)   | cost of dut's ge-0/0/1.0      |
| dut VR to `10.255.1.13/32`     | cost of dut's ge-0/0/2.0      |
| r1 to `10.255.0.1/32` (dut)    | 10 + cost of dut's lo0.0      |
| r1 to `10.255.0.12/32` (r2)    | 10 + cost of dut's ge-0/0/1.0 |
| r2 to `10.255.0.11/32` (r1)    | 10 + cost of dut's ge-0/0/0.0 |
| r3 to `10.255.1.1/32` (dut VR) | 10 + cost of dut's lo0.1      |

The management interface fxp0 is in the `mgmt_junos` instance
(`system management-instance`), not in the master instance whose OSPF has
`interface all`.

## Results (vJunos-router 25.4R1.12)

`show version`: `Junos: 25.4R1.12`.

| dut interface | Named by                                           | Cost |
| ------------- | -------------------------------------------------- | ---- |
| ge-0/0/0.0    | master `interface all` only                        | 7    |
| lo0.0         | master `interface all` only                        | 7    |
| ge-0/0/1.0    | master `interface all` and `interface ge-0/0/1.0;` | 1    |
| ge-0/0/2.0    | VR `interface all` only                            | 9    |
| lo0.1         | VR `interface all` only                            | 9    |

- `interface all` puts every interface of its own instance in the area,
  loopbacks included, at its metric. lo0.0 takes the metric too (7), not
  the loopback's usual cost of 0.
- An interface that is also named explicitly takes none of the
  `interface all` settings: the empty `interface ge-0/0/1.0;` has the
  default cost of 1, not 7.
- Each instance's `interface all` covers only that instance's
  interfaces. The master's (metric 7) does not reach ge-0/0/2.0 or lo0.1
  in VR, and VR's (metric 9) does not reach the master's interfaces.
  `show ospf interface` lists only ge-0/0/0.0, ge-0/0/1.0 and lo0.0 in the
  master, and only ge-0/0/2.0 and lo0.1 in VR.

Route metrics in the collected data:

| Route                            | Metric |
| -------------------------------- | ------ |
| dut `inet.0` `10.255.0.11/32`    | 7      |
| dut `inet.0` `10.255.0.12/32`    | 1      |
| dut `VR.inet.0` `10.255.1.13/32` | 9      |
| r1 `10.255.0.1/32`               | 17     |
| r1 `10.255.0.12/32`              | 11     |
| r2 `10.255.0.11/32`              | 17     |
| r3 `10.255.1.1/32`               | 19     |

The result was the same each time the lab was brought up from scratch,
and after clearing the OSPF neighbors on dut, restarting OSPF on r1, r2
and r3, flapping dut's interfaces, and deactivating and reactivating OSPF
on dut with the neighbors coming up in a different order.

Batfish computes the same interface costs and route metrics, and the
lab's tests pass.

Every OSPF adjacency in the lab is expected to be Full; `checks.yaml`
checks each one by its routes, and checks each of dut's costs by the
metric an FRR neighbor sees.
