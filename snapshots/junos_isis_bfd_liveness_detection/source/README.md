# junos_isis_bfd_liveness_detection

What Junos does with `protocols isis interface <if> bfd-liveness-detection`
(batfish/batfish#1607).

## Topology

Two vJunos-router nodes, r1 and r2, run IS-IS level 2 on two
point-to-point links. Each link sets BFD for IS-IS in a different way:

| link | interface | IPv4        | `bfd-liveness-detection` on both ends                                                |
| ---- | --------- | ----------- | ------------------------------------------------------------------------------------ |
| A    | ge-0/0/0  | 10.0.1.0/31 | `minimum-interval 300`                                                               |
| B    | ge-0/0/1  | 10.0.2.0/31 | `transmit-interval minimum-interval 400; minimum-receive-interval 500; multiplier 4` |

r1 has .0 on each link and lo0 10.255.0.1/32; r2 has .1 and lo0
10.255.0.2/32. The IS-IS metrics differ by direction: r1 has metric 20
on link A and 10 on link B, r2 has 10 on link A and 20 on link B. So r1
reaches r2's loopback only over link B and r2 reaches r1's only over
link A, and `checks.yaml` checks those two routes: each holds only while
that link's adjacency is up.

## What the device does

`show bfd session extensive | display json` holds one BFD session per
link, each with IS-IS L2 as its client:

- Link A: `minimum-interval 300` sets both the transmit and the receive
  interval to 300 ms. The multiplier, not configured, is 3, so the
  detection time is 0.9 s.
- Link B: the transmit interval (400 ms) and the minimum receive interval
  (500 ms) are set separately and the multiplier is 4. The session
  transmits every 500 ms (the peer's receive interval is the larger), and
  the detection time is 2.0 s (4 x 500 ms).

Each session starts at Junos's 2 s slow transmit interval and moves to
these values within about a minute of coming up; the IS-IS adjacency is
up before the BFD session is.

vJunos-router 25.4 accepts the interface-level `bfd-liveness-detection`
and marks it `## Warning: 'bfd-liveness-detection' is deprecated` in
`show configuration`.

## What is tested

`validation/parse_warnings.yaml` lists each `bfd-liveness-detection` line
of r1 and r2 under `expects_recognized`: the device committed them, so
Batfish must not report them as unrecognized syntax. Batfish's Junos
grammar recognizes `minimum-interval` and `multiplier` there, but not
`transmit-interval minimum-interval` or `minimum-receive-interval`, so
`test_recognized_lines` is an expected failure for r1 and r2
(`validation/sickbay.yaml`). No test compares the BFD intervals,
multiplier, or detection time with Batfish's model.

The main RIB test checks the IS-IS routes. `test_isis_interface_timers`
is an expected failure for r1 and r2 for a separate gap
(batfish/batfish#1606): neither configures a hello interval or hold time,
`show isis interface detail` reports 9 s and 27 s on both links, and
Batfish leaves both unset.
