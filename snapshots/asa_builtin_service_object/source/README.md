# asa_builtin_service_object: a service object-group naming the built-in object `icmp`

One Cisco ASAv (9.5(2)204) between two Linux hosts. Its ACLs name a
service object-group whose only member is the ASA's built-in (pre-defined)
service object `icmp`. The ASA matches only ICMP with it. Batfish defines
the object with no protocol, so the group matches every packet, and the
lab's two tcp/443 cases are expected failures.

The group is the construct of batfish/batfish#5223. The config does not
define `object service icmp`:

```
object-group service OGS-BUILTIN-ICMP
 service-object object icmp
```

```
h1 10.10.10.1 --- Gi0/0 "inside"  10.10.10.254  asa1
h2 10.11.11.1 --- Gi0/1 "outside" 10.11.11.254  asa1
```

| ACL        | applied       | lines                                                                                          |
| ---------- | ------------- | ---------------------------------------------------------------------------------------------- |
| `ACL-IN`   | in on inside  | `permit object-group OGS-BUILTIN-ICMP host 10.10.10.1 host 10.11.11.1`                         |
| `ACL-DENY` | in on outside | `deny object-group OGS-BUILTIN-ICMP host 10.11.11.1 host 10.10.10.1`, then `permit ip any any` |

## What the device does

`show running-config all object service`
(`show/asa1/show_running-config_all_object_service.txt`) lists the built-in
objects; `icmp` is

```
object service icmp pre-defined
 service icmp
 description This is a pre-defined object
```

so the group matches ICMP and nothing else. `show access-list`
(`show/asa1/show_access-list.txt`) prints each object-group line with its
expansion under it, `... permit icmp host 10.10.10.1 host 10.11.11.1` and
`... deny icmp host 10.11.11.1 host 10.10.10.1`. Its packet-tracer, which
`checks.yaml` runs for each packet below, reports:

| packet                                            | ACL        | device | deciding line           |
| ------------------------------------------------- | ---------- | ------ | ----------------------- |
| icmp echo 10.10.10.1 -> 10.11.11.1 in inside      | `ACL-IN`   | allow  | the object-group permit |
| tcp 10.10.10.1:40000 -> 10.11.11.1:443 in inside  | `ACL-IN`   | drop   | implicit deny           |
| icmp echo 10.11.11.1 -> 10.10.10.1 in outside     | `ACL-DENY` | drop   | the object-group deny   |
| tcp 10.11.11.1:40000 -> 10.10.10.1:443 in outside | `ACL-DENY` | allow  | `permit ip any any`     |

`validation/filter_matches.json` records these verdicts, and the lab test
`test_filter_matches` asks Batfish's `testFilters` for the same packets.

batfish/batfish#5223 also reports that the ASA refuses to redefine a
built-in object (`object service icmp` in config mode answers `ERROR: cannot
modify system-defined object (icmp)`). The lab does not exercise that: a
rejected line does not reach the running config, which is what Batfish is
given.

## What Batfish does

Batfish accepts `service-object object icmp` and reports no undefined
reference, but it defines the built-in object with no protocol, so the group
matches every packet: `ACL-IN` permits tcp/443 and `ACL-DENY` denies it. The
two tcp/443 cases of `test_filter_matches` fail, and `validation/sickbay.yaml`
expects that, citing batfish/batfish#5223.

## Notes

- The startup config begins with `terminal width 511`. Without it the ASAv
  console scrolls long lines horizontally while the startup config is typed
  in, and the boot hangs on the first long line.
- The lab has no routing sessions; the ACL decisions are taken from the
  ASA's own packet-tracer, and no traffic needs to cross it.
