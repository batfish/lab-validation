# junos_description_syntax

What vJunos-router 25.4R1.12 does with a curly-brace (hierarchical) text
configuration whose `description` lines use curly quotes (U+201C “,
U+201D ”) or have no trailing `;` (batfish/batfish#3636).

Each node boots from a startup config that holds one malformed form, next
to a well-formed control interface. Batfish is given the startup configs
as written (`configs_from_startup: true` in `checks.yaml`), byte for byte.
The device's normalized running config is in
`show/<node>/show_configuration_|_display_set.txt`.

Every case interface has this shape, with the line under test replaced:

    interfaces {
        ge-0/0/N {
            <line under test>
            unit 0 {
                family inet {
                    address 10.0.0.(2N+1)/31;
                }
            }
        }
    }

| Case        | Node        | Interface | Line under test                    |
| ----------- | ----------- | --------- | ---------------------------------- |
| A (control) | every node  | ge-0/0/0  | `description "dc1 mgmt network";`  |
| B           | curly       | ge-0/0/1  | `description “dc1 mgmt network “;` |
| C           | curlynosemi | ge-0/0/2  | `description “dc1 peer spine01”`   |
| D           | mixedquote  | ge-0/0/3  | `description “dc1 peer spine02"`   |
| E           | nosemi      | ge-0/0/4  | `description "dc1 peer spine03"`   |
| F           | nosemi      | ge-0/0/5  | `description dc1-spine04`          |
| G           | nosemi      | ge-0/0/6  | `mtu 9000`                         |

C, D, E, F and G have no `;`. G shows that what Junos does with a missing
`;` is not specific to `description`. Each case interface is wired to
another port of the same node so that it is up and its connected route is
installed. The curly-quote cases are on separate nodes so that what one
does to the file does not hide another.

## What Junos does

The same with the file loaded at boot, with `load merge <file>` and
`load merge terminal` in the CLI, and with NETCONF
`<load-configuration action="merge" format="text">`. In every case the
load was followed by a commit. The two load paths that report an error do
so in the same words.

**A missing `;` ends the statement at the end of the line (E, F, G).**
The load reports no error and no warning. The description is
`dc1 peer spine03` (E) and `dc1-spine04` (F). The MTU is 9000 (G).
`unit 0` and its address are kept on all three interfaces:

    set interfaces ge-0/0/4 description "dc1 peer spine03"
    set interfaces ge-0/0/4 unit 0 family inet address 10.0.0.9/31
    set interfaces ge-0/0/5 description dc1-spine04
    set interfaces ge-0/0/5 unit 0 family inet address 10.0.0.11/31
    set interfaces ge-0/0/6 mtu 9000
    set interfaces ge-0/0/6 unit 0 family inet address 10.0.0.13/31

**A curly quote is a syntax error (B, C, D).** Junos does not treat “ or ”
as a quote, and does not replace them with straight quotes. The first byte
of the UTF-8 encoding of “ (`0xe2`) is read as a one-character word, and
the second (`0x80`) is a syntax error. The load reports errors, but the
statements before the error, and those after the point where Junos
resumes, stay in the candidate configuration. A commit then succeeds. The
stored description is the single byte `0xe2`
(`"description" : [{"data" : "&#226;"}]` in `show interfaces | display json`):

- B, with a `;` on the same line: Junos resumes after the `;`. `unit 0`
  and its address are kept.

      terminal:3:(22) syntax error: \xe2
        [edit interfaces ge-0/0/1]
          'description “dc1 mgmt network “;'
            syntax error
      load complete (1 errors)

- C, no `;`: Junos skips input up to the `}` that closes `unit 0`, so
  `unit 0` and its address are not configured.

      terminal:3:(22) syntax error: \xe2
        [edit interfaces ge-0/0/2]
          'description “dc1 peer spine01”'
            syntax error
      terminal:8:(9) error recovery ignores input until this point: }
        [edit interfaces ge-0/0/2]
          '}'
            error recovery ignores input until this point
      load complete (2 errors)

- D, an opening curly quote and a closing straight quote, no `;`: as C.
  The straight quote also opens a string that the line does not close.

      terminal:3:(22) syntax error: \xe2
      terminal:3:(0) missing terminating quote: spine02
      terminal:8:(9) error recovery ignores input until this point: }
      load complete (3 errors)

  (Each error is followed by its `[edit ...]` context, as in C.)

NETCONF reports the same errors as `<rpc-error>` elements of
`<load-configuration-results>`, with `<error-severity>error</error-severity>`,
`<error-message>syntax error</error-message>` and
`<bad-element>&#128;</bad-element>` for the curly quote,
`missing terminating quote` (D) and
`error recovery ignores input until this point` (C, D). A following
`<commit/>` returns `<ok/>` and commits what was loaded, the same as the
CLI. `show configuration` then prints `description "\xe2";` for each of
B, C and D.

The device received the curly quotes as UTF-8 (`e2 80 9c`, `e2 80 9d`):
the files' SHA-256 on the device matched the files sent, and the
NETCONF trace on the device shows the request text with the curly quotes.

## What the snapshot records

- `nosemi`: ge-0/0/4.0, ge-0/0/5.0 and ge-0/0/6.0 with 10.0.0.9/31,
  10.0.0.11/31 and 10.0.0.13/31, and their connected routes.
- `curly`: ge-0/0/1.0 with 10.0.0.3/31.
- `curlynosemi`, `mixedquote`: ge-0/0/2 and ge-0/0/3 with no unit, and
  no route for 10.0.0.4/31 or 10.0.0.6/31.

`checks.yaml` waits until the connected route of each unit that Junos
keeps is installed, and the case ports of curlynosemi and mixedquote are
up. A unit that Junos drops is part of the result, and no check waits for
its absence.

The collector decodes the device's output as UTF-8 and drops the lone
`0xe2` byte. As a result, `show_configuration_|_display_set.txt` prints
`description ""` for B, C and D. `show_interfaces_|_display_json.txt`
holds the byte as `&#226;`.
