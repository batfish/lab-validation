# iosxe_community_list_regex_invalid_java

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) running eBGP. The lab records what IOS-XE does with an expanded
community-list whose regex is `65000:**`, the line of batfish/batfish#10944.
Java's regex engine cannot compile that regex (`Dangling meta character
'*'`). IOS-XE does not accept it either: it rejects the line, and the list
is never defined.

```text
          10.0.1.0/24  GigabitEthernet2
  n1 -------------------------------------- dut
  AS 64512                                  AS 65000
```

n1 sends dut three routes (static routes to Null0), each with one
community. Both routers run `ip bgp-community new-format`.

dut's startup config has:

```text
ip community-list expanded CL permit 65000:**
!
route-map FROM-N1 permit 10
 match community CL
 set local-preference 200
route-map FROM-N1 permit 20
 set local-preference 150
```

and applies FROM-N1 inbound from n1.

## What the device does

IOS-XE rejects the community-list line. Entered at the CLI, it prints

```text
dut(config)#ip community-list expanded CL permit 65000:**
% nested *?+
```

and at boot it drops the line from the startup config in the same way: the
running config has `match community CL` in FROM-N1 and no community-list at
all (`show/dut/show_running-config_|_include_community.txt`). With CL
undefined, entry 10 of FROM-N1 matches no route, and entry 20 gives every
route local-preference 150:

| Prefix at dut   | Community | Local preference | Had CL been `65000(:*)*` |
| --------------- | --------- | ---------------- | ------------------------ |
| 192.0.2.0/24    | 65000:1   | 150              | 200                      |
| 198.51.100.0/24 | 64999:1   | 150              | 150                      |
| 203.0.113.0/24  | 1:65000   | 150              | 200                      |

(`show/dut/show_ip_bgp_<prefix>.txt`, lines 5-8.) The last column is what
a regex engine that read `**` as a repeated `*` would have done, and shows
that the local preference tells the two apart. The result was the same on
each of two deploys from scratch, and after a hard clear of the session
from each side, a soft inbound clear on dut, a neighbor shutdown on each
side and a shutdown of n1's GigabitEthernet2.

On the same IOS-XE, other regexes that Java cannot compile are rejected
too, each with its own message: `*65000` and `++` (`% ?+* follows
nothing`), `65000:+*` (`% nested *?+`), `65000:[` (`% unmatched []`),
`65000:(` (`% unmatched ()`), `65000:\` (`% trailing \`). `65000:1{` and
`65000:1}` are accepted; the lab does not check what they match.

## How this snapshot is built

The running config does not print the rejected line, so a snapshot that
gave Batfish the running config would not have it at all. `checks.yaml` sets
`configs_from_startup: true`: `configs/<node>/<node>.cfg`, the file Batfish
parses, is the startup config in `source/configs/` as the device was given
it, and the device's own `show running-config` is kept with the other show
outputs under `show/<node>/`. vrnetlab adds a bootstrap config of its own
(the `admin` user, GigabitEthernet1 in the `clab-mgmt` VRF). Each startup
config repeats its management lines (the `clab-mgmt` VRF, GigabitEthernet1
and the VRF's default route) so that Batfish has them too. On the device they
change nothing.

## Validation

`validation/routing_policy_matches.json` has one case for each route: it
gives dut's FROM-N1 the route as dut received it and expects
local-preference 150, as the device gave each one.

## Checks

`checks.yaml` requires the eBGP session up on both sides, that dut's
running config has FROM-N1's `match community CL` and no community-list,
and, on dut, each route with its community and local-preference 150. It
collects `show running-config | include community` and `show ip bgp
<prefix>` for the three routes on dut.
