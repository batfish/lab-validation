# junos_deactivate_substatement

What vJunos-router 25.4R1.12 does with statements deactivated below the
top of a stanza (`deactivate ...` in set form, `inactive:` in the
curly-brace form): a then-action inside a policy term, a whole policy
term, and one address of an interface. Junos keeps an inactive
statement in the configuration and ignores it everywhere else
(batfish/batfish#6187).

    r1 ge-0/0/0 -- r2 ge-0/0/0   10.0.12.0/31   eBGP 65001 -- 65002

r1 has three static discard routes and exports them to r2 through the
policy `EXPORT`. r2 accepts everything and is the observation point.

| Prefix      | `EXPORT` term on r1                                                      | Case                       |
| ----------- | ------------------------------------------------------------------------ | -------------------------- |
| 10.1.1.0/24 | `PREPEND-INACTIVE`: `inactive: as-path-prepend 12345; accept`            | deactivated then-action    |
| 10.1.2.0/24 | `PREPEND-ACTIVE`: `as-path-prepend 65001; accept`                        | control: an active prepend |
| 10.1.3.0/24 | `inactive: term TERM-INACTIVE` (prepend, accept), then `STATIC` (accept) | deactivated term           |

In the collected configuration (`show configuration | display set`)
these appear as, for example,

    set policy-options policy-statement EXPORT term PREPEND-INACTIVE then as-path-prepend 12345
    deactivate policy-options policy-statement EXPORT term PREPEND-INACTIVE then as-path-prepend

r1's ge-0/0/0 unit 0 also has `inactive: address 10.0.99.1/24`
(`deactivate interfaces ge-0/0/0 unit 0 family inet address 10.0.99.1/24`).

What the device does is in r2's BGP and main RIBs and r1's interfaces:
r2's AS path for 10.1.1.0/24 and 10.1.3.0/24 is `65001` and for
10.1.2.0/24 `65001 65001`; r1 has no address in 10.0.99.0/24 and no
route for it.

The control prepends r1's own AS so that its result does not depend on
where Junos puts a prepended AS relative to the one eBGP export adds.
With a foreign AS (`as-path-prepend 12345`) the device sends
`12345 65001`: the prepended AS goes in front of the local AS.

`checks.yaml` checks that the session is Established on both ends and
that r2 has all three prefixes.
