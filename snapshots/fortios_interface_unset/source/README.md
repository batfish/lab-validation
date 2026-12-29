# fortios_interface_unset

One FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3) whose
`config system interface` has an `unset` line inside an interface's edit.
port2 and port3 are cabled to each other so that both have link.

```text
  fgt port2 (10.0.0.1/24) -------------- port3 (10.0.1.1/24) fgt
```

## What this lab exercises

An `unset` inside a `config system interface` edit, tracked in
batfish/batfish#10693. The startup config's port3 edit is:

```text
    edit "port3"
        set vdom "root"
        set mode static
        set ip 10.0.1.1 255.255.255.0
        set allowaccess ping
        set type physical
        unset allowaccess
    next
```

What the device does: it accepts the `unset` and keeps every interface.
port3 is up with its address and its connected route 10.0.1.0/24, like
port2. The `unset` takes effect: the `set allowaccess ping` before it is
gone, and the running config lists `set allowaccess ping` for port2 only.

The same result was seen on every bring-up, after entering the edit again
in another order (port3 before port2, `unset allowaccess` first and last)
and after setting both ports' status down and up.

## How this snapshot is built

The running config never prints `unset allowaccess` for an interface:
an empty allowaccess is the default, and `show` omits defaults. (Only
`show full-configuration` prints it, which is where configs with this line
come from.) A snapshot that gave Batfish the running config would not
exercise the line at all. So `checks.yaml` sets
`configs_from_startup: true`: `configs/fgt/fgt.cfg`, the file Batfish
parses, is the startup config in `source/configs/` as the device was given
it, and the device's own `show` is kept with the other show outputs in
`show/fgt/show.txt`.

The startup config also declares what vrnetlab and the factory default
configure on their own, so that Batfish knows what the running config
would have listed: port1's management address and allowaccess, the static
default route 9999 through port1, and the tunnel interfaces `naf.root`,
`l2t.root` and `ssl.root`. These change nothing on the device. The
topology pins the management address at 172.20.20.2 so that it matches.

## Checks

`checks.yaml` requires port2 and port3 up and both connected routes in the
routing table.

## Batfish coverage

Batfish does not accept `unset` in an interface edit. It reports every
line after it, to the `end` of `config system interface`, as unrecognized
syntax, and drops every interface of the device, the ones before port3
included. The static route 9999 is then ignored too, since its device
port1 is undefined. So `test_interface_properties` (every interface missing
in Batfish) and `test_main_rib_routes` (no connected or static route) are
expected failures for batfish/batfish#10693. Without the `unset` line, the
same config gives Batfish every interface, address and route the device
has.
