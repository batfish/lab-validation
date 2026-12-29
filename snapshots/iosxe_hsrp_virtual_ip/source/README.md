# iosxe_hsrp_virtual_ip

Shows which router owns an HSRP virtual IP on Cisco IOS-XE, by having a
third router peer eBGP with that virtual IP (batfish/batfish#4593: IP
owners should include HSRP virtual IPs).

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) share one LAN, 10.0.1.0/24. A Linux node `sw` bridges the
three LAN ports into one broadcast domain and does nothing else; it has
no configuration in the snapshot.

```text
                 10.0.1.0/24, GigabitEthernet2 on each router
  lan 10.0.1.1 ------+
  br1 10.0.1.2 ------+--- sw (Linux bridge)
  br2 10.0.1.3 ------+
                       HSRP version 2, group 1, virtual IP 10.0.1.254
                       br1 priority 110 with preempt, br2 priority 100

  lan: AS 65001, Loopback0 10.255.0.1/32, neighbor 10.0.1.254 (AS 65002)
  br1: AS 65002, Loopback0 10.255.0.2/32, neighbor 10.0.1.1 (AS 65001)
  br2: AS 65002, Loopback0 10.255.0.3/32, neighbor 10.0.1.1 (AS 65001)
```

Each router advertises its Loopback0 into BGP.

## What the devices do

- br1 wins the HSRP election (priority 110) and is Active; br2 is
  Standby.
- lan's connection to 10.0.1.254 lands on br1. br1 accepts it although
  its neighbor statement for 10.0.1.1 has no `update-source`, and the
  session runs with local address 10.0.1.254 on br1
  (`show/br1/show_ip_bgp_all_neighbor.txt`).
- lan learns br1's loopback 10.255.0.2/32 with next hop 10.0.1.254, and
  br1 learns lan's loopback 10.255.0.1/32. lan does not learn br2's
  loopback.
- br2's neighbor 10.0.1.1 stays Idle **by design**: lan has no neighbor
  for 10.0.1.3, and br2 does not own the virtual IP. `checks.yaml` has no
  check for it.

The result is the same across fresh deployments, `clear ip bgp *` on
either end, and a reload of br1. While br1's LAN port is down, br2
becomes Active and the session and route move to br2. When br1 returns
it preempts, and lan's session goes back to br1. br2's stale session
then lasts until its BGP hold timer (180 s) expires, so wait at least
that long after any disturbance before collecting.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF (10.0.0.15/24 on every node). The LAN is deliberately
not 10.0.0.0/24. The snapshot has no `batfish/layer1_topology.json`,
because the LAN links run through `sw`, so Batfish infers adjacency
from subnets.

## Results against Batfish

On IP ownership Batfish matches the device. It elects br1 for the
virtual IP: `bgpSessionCompatibility` matches lan's neighbor 10.0.1.254
to br1, and a TCP/179 flow from lan to 10.0.1.254 is accepted on br1.
But Batfish gives br1's neighbor 10.0.1.1 the local IP 10.0.1.2, the
interface address on that subnet, and refuses an incoming session whose
destination is not that local IP. So the session is not established, and
`test_main_rib_routes` and `test_bgp_rib_routes` fail on lan and br1
(see `validation/sickbay.yaml` and batfish/batfish#10741). All other
tests pass.
