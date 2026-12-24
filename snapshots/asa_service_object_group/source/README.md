# asa_service_object_group: service object-group as an ACL's destination port

One Cisco ASAv (9.5(2)204) between two Linux hosts. Its extended ACLs name a
service object-group with a protocol type (`object-group service OGS-TEST-TCP
tcp` with `port-object eq https`) in the destination-port position, the
construct of batfish/batfish#9015. ASDM writes such groups itself
(`DM_INLINE_TCP_n`) when one rule lists several services.

```
h1 10.10.10.1 --- Gi0/0 "inside"  10.10.10.254  asa1
h2 10.11.11.1 --- Gi0/1 "outside" 10.11.11.254  asa1
```

| ACL         | applied        | lines                                                                                          |
| ----------- | -------------- | ---------------------------------------------------------------------------------------------- |
| `ACL-IN`    | in on inside   | `permit tcp host 10.10.10.1 host 10.11.11.1 object-group OGS-TEST-TCP`                         |
| `ACL-PLAIN` | out on outside | `permit tcp host 10.10.10.1 host 10.11.11.1 eq https` (the same match written inline)          |
| `ACL-DENY`  | in on outside  | `deny tcp host 10.11.11.1 host 10.10.10.1 object-group OGS-TEST-TCP`, then `permit ip any any` |

## What the device does

The ASA expands the object-group into the port it lists and matches on it.
`show access-list` (`show/asa1/show_access-list.txt`) prints each
object-group line with its expansion, `... eq https`, under it. Its
packet-tracer, which `checks.yaml` runs for each packet below, reports:

| packet                                            | ACL         | device | deciding line           |
| ------------------------------------------------- | ----------- | ------ | ----------------------- |
| tcp 10.10.10.1:40000 -> 10.11.11.1:443 in inside  | `ACL-IN`    | allow  | the object-group permit |
| same packet, out outside                          | `ACL-PLAIN` | allow  | `eq https`              |
| tcp 10.10.10.1:40000 -> 10.11.11.1:80 in inside   | `ACL-IN`    | drop   | implicit deny           |
| tcp 10.11.11.1:40000 -> 10.10.10.1:443 in outside | `ACL-DENY`  | drop   | the object-group deny   |
| tcp 10.11.11.1:40000 -> 10.10.10.1:80 in outside  | `ACL-DENY`  | allow  | `permit ip any any`     |

`validation/filter_matches.json` records these verdicts, and the lab test
`test_filter_matches` asks Batfish's `testFilters` for the same packets.

## What Batfish does

Batfish reports each ACL line that names the object-group as "This syntax is
unrecognized" and drops the whole line. So `ACL-IN` denies tcp/443 (no line
matches) and `ACL-DENY` permits it by `permit ip any any`: the opposite of
the device in both cases. The inline `eq https` line and the tcp/80 packets
agree with the device. `test_filter_matches` on `asa1` is an expected
failure for batfish/batfish#9015.

The report in batfish/batfish#9015 writes `port-object-group eq 443`. ASA
9.5 rejects that keyword (`% Invalid input detected`); `port-object` is the
command, and this lab uses it.

## Notes

- The startup config begins with `terminal width 511`. Without it the ASAv
  console scrolls long lines horizontally while the startup config is typed
  in, and the boot hangs on the first long line.
- The ASA has no lab-validation validator yet, so the interface and RIB tests
  are skipped for `asa1`; the lab is about filters.
- `show access-list` hit counts come from the packet-tracer runs of
  `checks.yaml`; no traffic is sent between the hosts.
