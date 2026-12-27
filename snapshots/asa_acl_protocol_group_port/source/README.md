# ASA: an ACL line with a protocol object-group and a port

This lab shows what a Cisco ASA does with an extended ACL line whose
protocol comes from a protocol object-group and that also names a
destination port.

For example:

```
object-group protocol TCPUDP
 protocol-object udp
 protocol-object tcp
access-list I extended permit object-group TCPUDP any host 10.0.2.1 eq domain
```

The ASA applies both the protocol group and the port: the line matches
TCP or UDP to port 53 only. Batfish (batfish/batfish#5984) keeps the
protocol group and the addresses but drops the `eq domain`, so it treats
the line as permitting all TCP and UDP to 10.0.2.1.

## Topology

```text
  r1 (FRR, AS 64501)        asa (ASAv 9.5)          r2 (FRR, AS 64502)
  lo 10.0.9.1   eth1 --- Gi0/0 inside   Gi0/1 outside --- eth1  lo 10.0.9.2
     10.0.1.1/24           10.0.1.254       10.0.2.254          10.0.2.1/24
```

r1 and r2 run two eBGP multihop sessions that cross the ASA. The ASA's
ACL `I` (inbound on `inside`) is

| line | entry                                                    | session |
| ---- | -------------------------------------------------------- | ------- |
| 1    | `permit object-group TCPUDP any host 10.0.2.1 eq domain` | A       |
| 2    | `permit object-group TCPUDP any host 10.0.9.2 eq bgp`    | B       |
| 3    | `deny ip any any`                                        |         |

and ACL `O` (inbound on `outside`) denies everything, so each session can
only be opened from r1, and its return traffic passes by the ASA's
connection table.

The startup config writes the ports as numbers (`eq 53`, `eq 179`) and
leaves out the optional `extended` keyword; the ASA stores them as above.
The lines are short on purpose: containerlab's ASAv image applies the
startup config over a serial console and stalls on a line that, with the
prompt, is 80 columns or longer, leaving the rest of the config unapplied.

r1 advertises 198.51.100.0/24 only over session A and 203.0.113.0/24 only
over session B. r2 advertises nothing.

## What the devices do

- Session B (10.0.9.1 <-> 10.0.9.2) is Established: TCP/179 matches
  line 2. r2 has 203.0.113.0/24 from r1. This is the control: the ASA
  forwards BGP, and a protocol-group line with a port permits that port.
- Session A (10.0.1.1 <-> 10.0.2.1) never comes up: TCP/179 does not match
  line 1, which is for port 53, and is denied by line 3. r2 does not have
  198.51.100.0/24.

## What Batfish gets wrong

Batfish drops the port from line 1, so it finds that r1's SYN to
10.0.2.1:179 is permitted, establishes session A, and predicts
198.51.100.0/24 in r2's BGP and main RIBs. The tests of r2's main RIB and
BGP RIB fail on that route; they are expected failures for
batfish/batfish#5984.

lab-validation has no validator for the ASA, so the ASA's own tests are
skipped; the gap is visible on r2.
