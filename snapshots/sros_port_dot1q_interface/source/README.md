# sros_port_dot1q_interface: a router interface on a dot1q-tagged port

Four Nokia SR-SIM routers (SR OS 26.3.R1). The lab shows that a `router "Base"`
interface bound by `port <port>:<tag>` runs on the physical port `<port>`,
with `<tag>` as its dot1q VLAN. The tag is not part of the port's name.
batfish/batfish#10791.

```
r1 [to-r2: port 1/1/c1/1:100] ---- [to-r1: port 1/1/c1/1:100] r2
     10.0.0.0/31, system 1.1.1.1         10.0.0.1/31, system 2.2.2.2

r3 [to-r4: port 1/1/c1/1:100] ---- [to-r3: port 1/1/c1/1:100] r4
     10.0.0.0/31, system 3.3.3.3         10.0.0.1/31, system 4.4.4.4
```

- Every router has port 1/1/c1/1 in `ethernet mode network` with
  `encap-type dot1q`. Its interface toward its neighbor is bound by
  `port 1/1/c1/1:100`.
- The two links, r1-r2 and r3-r4, are not connected to each other, and both
  use 10.0.0.0/31: r1 and r3 have 10.0.0.0, r2 and r4 have 10.0.0.1.
- Every router runs OSPF area 0 on its system interface and on its link
  interface, both point-to-point. The router ID is its system address.

The reused subnet is what makes the port name matter. Only the layer-1 links,
which name the ports `1/1/c1/1`, tell which 10.0.0.1 each 10.0.0.0 can reach.

## What the device does

Each router forms one OSPF adjacency, with its neighbor on its own link, over
the tagged interface. r1 and r2 learn each other's system /32 and nothing from
r3 or r4. r3 and r4 learn each other's system /32 and nothing from r1 or r2.

`checks.yaml` checks both halves: each router has its neighbor's system /32,
and has no route to the system /32 of either router on the other link. Every
session in the lab is meant to be up.

## What Batfish does

As of batfish/batfish#10791, Batfish takes `1/1/c1/1:100` as the name of the
physical port. The layer-1 topology names `1/1/c1/1`, so it does not apply to
these interfaces. Batfish then connects every interface in 10.0.0.0/31, which
adds layer-3 edges r1-r4 and r2-r3 that are not cabled. Over those edges it
forms OSPF adjacencies, so each router gets routes to the system addresses on
the other link. `test_main_rib_routes` fails on every node, and so does
`test_interface_properties`, which finds no port `1/1/c1/1` and no VLAN 100.
Both are expected failures in `../validation/sickbay.yaml`.
