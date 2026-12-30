# junos_description_non_ascii

What vJunos-router 25.4R1.12 does with a curly-brace (hierarchical) text
configuration whose `description` lines hold non-ASCII characters outside
quotes (batfish/batfish#3636). It extends what `junos_description_syntax`
shows for curly double quotes (U+201C, U+201D) to other characters: Latin
letters with accents, an em dash, curly single quotes, the euro sign, CJK
characters, and a curly double quote inside a word.
It is a separate lab so that the collected files of
`junos_description_syntax` stay as they are.

Each node boots from a startup config, saved as UTF-8, that holds the
cases next to a well-formed control interface. Batfish is given the
startup configs as written (`configs_from_startup: true` in
`checks.yaml`), byte for byte. The device's normalized running config is
in `show/<node>/show_configuration_|_display_set.txt`.

Every case interface has this shape, with the line under test replaced:

    interfaces {
        ge-0/0/N {
            <line under test>
            unit 0 {
                family inet {
                    address 10.1.0.(2N+1)/31;
                }
            }
        }
    }

| Case        | Node           | Interface | Line under test                   | Character and UTF-8 bytes                    |
| ----------- | -------------- | --------- | --------------------------------- | -------------------------------------------- |
| A (control) | every node     | ge-0/0/0  | `description "dc1 mgmt network";` | ASCII only                                   |
| H           | unquoted       | ge-0/0/1  | `description café-uplink;`        | é, `c3 a9`                                   |
| I           | unquoted       | ge-0/0/2  | `description écran;`              | é as the first character                     |
| J           | unquoted       | ge-0/0/3  | `description dc1—spine;`          | em dash, `e2 80 94`                          |
| K           | unquoted       | ge-0/0/4  | `description ‘dc1’;`              | curly single quotes, `e2 80 98`, `e2 80 99`  |
| L           | unquoted       | ge-0/0/5  | `description €uro;`               | euro sign, `e2 82 ac`                        |
| M           | unquoted       | ge-0/0/6  | `description 東京;`               | `e6 9d b1 e4 ba ac`                          |
| N           | unquoted       | ge-0/0/7  | `description dc1“spine;`          | curly double quote inside a word, `e2 80 9c` |
| O           | unquotednosemi | ge-0/0/1  | `description café-uplink`         | é, and no `;`                                |
| P (control) | unquoted       | ge-0/0/8  | `description "café — 東京";`      | all inside straight quotes                   |

Each case interface is wired to another port of the same node so that it
is up and its connected route is installed (ge-0/0/8 of unquoted to the
unconfigured ge-0/0/9). Case O is on a node of its own because Junos drops
its `unit 0` (see below), so that the routes of the other cases are
compared on a node where every unit is kept.

## What Junos does

The same with the file loaded at boot and with `load merge terminal` in
the CLI, followed by a commit.

**A non-ASCII character outside quotes is a syntax error (H to O).**
Junos does not take a non-ASCII byte as part of an unquoted word. An
unquoted word ends at the first non-ASCII byte, and that byte is a
syntax error. When the character is the first of the word (I, K, L, M),
its first byte is read as a one-byte word and the second byte is the
syntax error. The load reports the error, but the statements before it,
and those after the point where Junos resumes, stay in the candidate
configuration, and a commit succeeds. This is what `junos_description_syntax`
shows for a curly double quote at the start of a description.

| Case | Load error                                                                                                   | Stored description     |
| ---- | ------------------------------------------------------------------------------------------------------------ | ---------------------- |
| H    | `terminal:3:(24) syntax error: \xc3`                                                                         | `caf`                  |
| I    | `terminal:3:(22) syntax error: \xa9`                                                                         | the single byte `0xc3` |
| J    | `terminal:3:(24) syntax error: \xe2`                                                                         | `dc1`                  |
| K    | `terminal:3:(22) syntax error: \x80`                                                                         | the single byte `0xe2` |
| L    | `terminal:3:(22) syntax error: \x82`                                                                         | the single byte `0xe2` |
| M    | `terminal:3:(22) syntax error: \x9d`                                                                         | the single byte `0xe6` |
| N    | `terminal:3:(24) syntax error: \xe2`                                                                         | `dc1`                  |
| O    | `terminal:3:(24) syntax error: \xc3`, then `terminal:8:(9) error recovery ignores input until this point: }` | `caf`                  |

(The line and column are those of the case loaded alone with
`load merge terminal`. Each error is followed by its `[edit interfaces ...]`
context and the line, and the load ends `load complete (1 errors)`, or
`(2 errors)` for O.)

- H to N, with a `;` on the same line: Junos resumes after the `;`.
  `unit 0` and its address are kept.
- O, no `;`: Junos skips input up to the `}` that closes `unit 0`, so
  `unit 0` and its address are not configured on ge-0/0/1 of
  unquotednosemi.

**Inside straight quotes the same characters are text (P).** The load
reports nothing and the description is stored whole, `café — 東京`.

## What the snapshot records

- `unquoted`: ge-0/0/0.0 to ge-0/0/8.0 with 10.1.0.1/31 to 10.1.0.17/31,
  and their connected routes. The descriptions of ge-0/0/1 to ge-0/0/7
  are those in the table above.
- `unquotednosemi`: ge-0/0/0.0 with 10.1.0.1/31; ge-0/0/1 with the
  description `caf`, no unit, and no route for 10.1.0.2/31.

`checks.yaml` waits until the connected route of each unit that Junos
keeps is installed, and the case port of unquotednosemi is up. The unit
that Junos drops is part of the result, and no check waits for its
absence.

`show interfaces | display json` prints each non-ASCII byte of a
description as a numeric character reference of the byte: `café — 東京`
(P) is `caf&#195;&#169; &#226;&#128;&#148; ...`, and the lone byte `0xe2`
is `&#226;`. lab-validation's Junos parser decodes each run of them as
UTF-8, and a byte that is not part of valid UTF-8 as `\xNN`, as
`show configuration` prints it. `show_configuration_|_display_set.txt`
holds the lone bytes as the device sent them, so it is not valid UTF-8.
