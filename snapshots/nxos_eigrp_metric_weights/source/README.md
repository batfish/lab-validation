# nxos_eigrp_metric_weights

How Cisco N9Kv 10.3.9.M computes the EIGRP composite metric when the K-values
are not the defaults (`metric weights`), for
[batfish/batfish#8314](https://github.com/batfish/batfish/issues/8314).

Two N9Kv routers, joined by two links, run two EIGRP processes. Each process
has its own link and its own loopbacks, and nxos1 redistributes a connected
route (a loopback that does not run EIGRP) into each with the same
`default-metric`.

```
         Ethernet1/1  10.0.12.0/31  EIGRP AS 1
  nxos1 ----------------------------------------- nxos2
        ----------------------------------------
         Ethernet1/2  10.0.21.0/31  EIGRP AS 2
```

| EIGRP AS | K-values                                     | nxos1 advertises                                        | nxos2 advertises  |
| -------- | -------------------------------------------- | ------------------------------------------------------- | ----------------- |
| 1        | `metric weights 0 2 2 2 2 2 0` on both nodes | lo0 10.255.0.1/32; lo10 192.0.2.0/24 (redistributed)    | lo0 10.255.0.2/32 |
| 2        | default (K1 = K3 = 1, others 0): the control | lo1 10.255.1.1/32; lo11 198.51.100.0/24 (redistributed) | lo1 10.255.1.2/32 |

nxos1 sets `default-metric 10000 100 255 1 1500` in both processes, so the
redistributed connected routes start with bandwidth 10000 kb/s, delay 1000 us,
reliability 255, load 1 and MTU 1500.

EIGRP neighbors form only when their K-values match, so both routers set
the same `metric weights` in AS 1.

## What the device does

The routes each router installs, with the metrics that `checks.yaml`
asserts:

| Router | Prefix          | AS  | Metric |
| ------ | --------------- | --- | ------ |
| nxos2  | 10.255.0.1/32   | 1   | 2036   |
| nxos1  | 10.255.0.2/32   | 1   | 2036   |
| nxos2  | 192.0.2.0/24    | 1   | 4402   |
| nxos2  | 10.255.1.1/32   | 2   | 130816 |
| nxos1  | 10.255.1.2/32   | 2   | 130816 |
| nxos2  | 198.51.100.0/24 | 2   | 281856 |

The control in AS 2 gets the classic metric with the default K-values,
256 * (10^7 / min bandwidth + total delay in tens of us). For a loopback over
one 1 Gb/s link that is 256 * (10 + 500 + 1) = 130816, and for the
redistributed connected route 256 * (1000 + 100 + 1) = 281856. Those same
routes in AS 1 come out far lower, because the device applies K1 to K5 = 2.
That includes the K5 / (reliability + K4) factor, 2 / 257.

Sickbay:

- nxos1, nxos2 main RIB: batfish/batfish#8314. Batfish does not parse
  `metric weights` on NX-OS (it reports the line as unrecognized syntax) and
  computes AS 1's metrics with the default K-values: 130816 for the
  loopbacks and 281856 for 192.0.2.0/24. The routes of AS 2 match.

## Notes

- The `default-metric` line in batfish/batfish#8314,
  `default-metric 10000 100 100 255 1 1500`, has six values. NX-OS takes five
  (bandwidth, delay, reliability, load, MTU) and rejects that line: it reads
  `1` as the MTU, whose range is 128 to 9216. In a startup config, the
  device drops the line without a message. This lab uses the five-value form.
- NX-OS shows `metric weights 0 2 2 2 2 2 0` in its running config as
  `metric weights 0 2 2 2 2 2`, without the K6 of 0.
- nxos1 redistributes connected loopbacks rather than static routes to
  Null0: lab-validation's NX-OS route parser reads a Null0 next hop only on
  lines that end in `discard`, and the device prints a static route to
  Null0 without it.
- lab_builder has no EIGRP neighbor check. `checks.yaml` asserts the route
  that each adjacency carries, and its metric.

## Build

Built with `lab_builder` (see `infra/README.md`).
