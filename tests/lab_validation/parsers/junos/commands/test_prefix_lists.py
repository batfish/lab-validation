from lab_validation.parsers.junos.commands.prefix_lists import (
    parse_show_configuration_policy_options_inheritance,
)

TEXT = """\
/* lo0's addresses. */
prefix-list LO6 {
    ##
    ## apply-path was expanded to:
    ##     2001:db8:100::1/128;\x20
    ##     192.0.2.1/32;\x20
    ##
    apply-path "interfaces lo0 unit <*> family <*> address <*>";
}
prefix-list MIXED {
    192.0.2.0/24;
    2001:db8:1::/48;
    10.1.1.1;
}
prefix-list EMPTY {
    apply-path "interfaces xe-9/9/9 unit <*> family inet address <*>";
}
policy-statement P {
    term MATCH {
        from {
            prefix-list MIXED;
        }
        then accept;
    }
}
"""


def test_parse_literal_and_expanded_entries() -> None:
    lists = parse_show_configuration_policy_options_inheritance(TEXT)
    assert lists == {
        "LO6": frozenset({"2001:db8:100::1/128", "192.0.2.1/32"}),
        "MIXED": frozenset({"192.0.2.0/24", "2001:db8:1::/48", "10.1.1.1/32"}),
        "EMPTY": frozenset(),
    }


def test_parse_no_prefix_lists() -> None:
    assert parse_show_configuration_policy_options_inheritance("") == {}
