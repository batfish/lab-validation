# iosxr_static_route_description_tag

Tests an IOS XR static route that has `description` followed by `tag` and
`permanent` (batfish/batfish#11009): whether the router keeps the tag that
follows the description.

## Topology

One IOS XRv 6.0.1 router under test and one FRR 10.7.1 peer.

| Node | AS    | Links                              |
| ---- | ----- | ---------------------------------- |
| xr   | 65001 | Gi0/0/0/0 10.1.1.0/31, to frr eth1 |
| frr  | 65002 | eth1 10.1.1.1/31                   |

xr has four static routes, all via frr's address 10.1.1.1:

| Prefix      | Options                                |
| ----------- | -------------------------------------- |
| 10.0.1.0/24 | `description to-lab tag 100`           |
| 10.0.2.0/24 | `description to-lab tag 100 permanent` |
| 10.0.3.0/24 | `tag 100`                              |
| 10.0.4.0/24 | `description to-lab`                   |

It redistributes static routes into BGP with the route-policy
`STATIC_TAG_100`, which passes a route whose tag is 100 and drops any
other, and has one eBGP session to frr with a pass-all policy each way.
So the routes frr learns from xr are the static routes to which xr gave
tag 100.

`checks.yaml` sets `configs_from_startup: true`: Batfish is given
`source/configs/xr.cfg` as written, with `description` before `tag`, and
the device's own running config is kept in `show/xr/`.

## Results

xr accepts each line and gives tag 100 to 10.0.1.0/24, 10.0.2.0/24 and
10.0.3.0/24 (`Tag 100` in `show route <prefix> detail`), keeps 10.0.2.0/24
`permanent`, and gives 10.0.4.0/24 no tag. It redistributes the first three
into BGP, and frr learns them; it does not advertise 10.0.4.0/24.

IOS XR prints `description` last in its running config, whatever order it
was given in:

```
  10.0.1.0/24 10.1.1.1 tag 100 description to-lab
  10.0.2.0/24 10.1.1.1 tag 100 permanent description to-lab
```

Batfish takes the rest of the line after `description` as its text, so it
gives 10.0.1.0/24 and 10.0.2.0/24 no tag and drops them from BGP
(batfish/batfish#11009). `validation/sickbay.yaml` expects those two routes
to be missing from xr's BGP RIB and from frr's BGP and main RIBs.

`checks.yaml` checks the static routes and their tags on xr, the session,
the three tagged routes on frr, and that 10.0.4.0/24 is not on frr.
