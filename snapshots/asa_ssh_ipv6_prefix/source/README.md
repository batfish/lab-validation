# asa_ssh_ipv6_prefix

Which forms of the `ssh <address> <interface>` command a Cisco ASA accepts:
the IPv4 form, with an address and a mask, and the IPv6 form, with a prefix
(batfish/batfish#10796).

```
r1 (FRR) -- asa1 (ASAv 9.5)
      10.0.1.0/24, 2001:db8:1::/64
```

asa1's interface `inside` (GigabitEthernet0/0) has 10.0.1.1/24 and
2001:db8:1::1/64, and its configuration allows SSH on that interface from
an IPv4 subnet, an IPv6 prefix and an IPv6 host:

```
ssh 10.0.1.0 255.255.255.0 inside
ssh 2001:db8:1::/64 inside
ssh 2001:db8:1::2/128 inside
```

The ASAv image's own bootstrap adds `ssh 0.0.0.0 0.0.0.0 management` and
`ssh ::/0 management` for its management interface. r1 only gives `inside`
a link to come up on.

## What the device does

asa1 (ASAv 9.5(2)204) accepts every line and prints each one back in its
running config (`configs/asa1/show_running-config.txt`), the IPv6 prefixes
in the form they were entered.

## What Batfish should show

`test_recognized_lines` asserts, from `validation/parse_warnings.yaml`, that
Batfish recognizes each of the five `ssh` lines above. Batfish's ASA grammar
has no form of `ssh` that starts with an IPv6 prefix, so it reports the
three IPv6 lines as unrecognized syntax (batfish/batfish#10796); that test
is an expected failure in `validation/sickbay.yaml`.

lab-validation has no validator for ASA, so asa1's interface and RIB tests
are skipped; r1 is checked by the FRR validator.

The lab has no routing sessions. `checks.yaml` waits for asa1's `inside`
interface and for `show running-config ssh` to list the three `ssh` lines
of the startup config.

`terminal width 511` is the first line of asa1's startup config because
the console that loads the startup config wraps long lines.
