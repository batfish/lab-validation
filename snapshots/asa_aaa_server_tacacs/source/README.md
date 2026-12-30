# asa_aaa_server_tacacs

How a Cisco ASA reads `aaa-server` stanzas that define TACACS+ and RADIUS
servers (batfish/batfish#6421).

```
r1 (FRR) -- asa1 (ASAv 9.5)
      10.0.1.0/24
```

asa1's configuration has two server groups, both reached through its
interface `inside` (GigabitEthernet0/0, 10.0.1.1/24):

```
route inside 10.0.10.0 255.255.255.0 10.0.1.2
aaa-server TACACS+ protocol tacacs+
aaa-server TACACS+ (inside) host 10.0.10.10
 key <key>
aaa-server TACACS+ (inside) host 10.0.10.11
 key <key>
aaa-server RAD protocol radius
aaa-server RAD (inside) host 10.0.10.20
 key <key>
```

r1 only gives `inside` a link to come up on. No server is running, and
nothing in asa1's configuration authenticates against the groups, so asa1
never contacts them: the lab records how the ASA reads the configuration.

## What the device does

asa1 (ASAv 9.5(2)204) accepts every line. Its running config
(`configs/asa1/show_running-config.txt`) prints the stanzas back with each
key masked as ` key *****`. `show aaa-server` (`show/asa1/show_aaa-server.txt`)
lists one block per server: the group `TACACS+` with protocol `tacacs+`
and servers 10.0.10.10 and 10.0.10.11 on port 49, and the group `RAD` with
protocol `radius` and server 10.0.10.20, besides the built-in `LOCAL`
database. The ASA's TACACS+ servers are therefore 10.0.10.10 and
10.0.10.11, and not the RADIUS server 10.0.10.20.

## What Batfish should show

- `test_tacacs_servers` compares the servers of protocol `tacacs+` in
  `show aaa-server` with Batfish's `TACACS_Servers` for asa1:
  {10.0.10.10, 10.0.10.11}.
- `test_recognized_lines` asserts, from `validation/parse_warnings.yaml`,
  that Batfish recognizes the ` key *****` lines of the stanzas.

lab-validation has no validator for ASA, so asa1's interface and RIB
tests are skipped; r1 is checked by the FRR validator.

The lab has no routing sessions; `checks.yaml` waits for asa1's `inside`
interface and its static route to the servers' subnet, which show that
asa1 has applied its startup configuration.

`terminal width 511` is the first line of asa1's startup config because
the console that loads the startup config wraps long lines.
