# eos_aaa_group_server_tacacs

How Arista EOS reads a TACACS+ server group whose members are given as
`server <ip> [vrf <vrf>]` (batfish/batfish#8156).

One cEOS node, r1, with no links:

```
tacacs-server host 10.0.0.10 vrf TACVRF
tacacs-server host 10.0.0.11
!
aaa group server tacacs+ TAC
   server 10.0.0.10 vrf TACVRF
   server 10.0.0.11
   server 10.0.0.12 vrf TACVRF
```

What the device does (cEOS 4.36.0.1F):

- It accepts all three `server` lines under the group. They are in its
  running config, and `show tacacs | json` lists all three, with their
  VRFs, as members of group `TAC`.
- Its TACACS+ servers (`tacacsServers` in `show tacacs | json`) are the
  two `tacacs-server host` definitions, 10.0.0.10 in TACVRF and 10.0.0.11.
  10.0.0.12 is a member of the group but not a server: it has no
  `tacacs-server host` line. With
  `aaa authentication login default group TAC local` added by hand (this
  is not in the collected data), a failed login made r1 try both defined
  servers and send nothing to 10.0.0.12, although 10.0.0.12 was a
  reachable address in TACVRF.

The lab's tests:

- `test_recognized_lines` asserts, from `validation/parse_warnings.yaml`,
  that Batfish recognizes each of the group's `server` lines.
- `test_tacacs_servers` compares the device's TACACS+ servers in
  `show tacacs | json` with Batfish's `TACACS_Servers` for the node:
  {10.0.0.10, 10.0.0.11}, and not 10.0.0.12.

The lab has no routing sessions; `checks.yaml` waits for the loopbacks,
one of them in TACVRF, which shows that r1 has applied its startup config.
