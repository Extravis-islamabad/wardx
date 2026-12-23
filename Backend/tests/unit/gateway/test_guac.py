"""The Guacamole wire format: what is accepted, and that hostile input is not."""

from __future__ import annotations

import pytest

from src.gateway.desktop import split_domain
from src.gateway.guac import MAX_INSTRUCTION, GuacError, InstructionParser, encode


def test_encode_counts_characters_not_bytes():
    assert encode("key", 65, "é😀") == "3.key,2.65,2.é😀;"


def test_instructions_survive_being_cut_anywhere():
    stream = encode("size", 0, 1024) + encode("name", "a;b,c.d é😀") + encode("", "ping", "1")
    for cut in range(len(stream)):
        parser = InstructionParser()
        got = [*parser.feed(stream[:cut]), *parser.feed(stream[cut:])]
        assert [(i.opcode, *i.args) for i in got] == [
            ("size", "0", "1024"),
            ("name", "a;b,c.d é😀"),
            ("", "ping", "1"),
        ]
        assert "".join(i.raw for i in got) == stream


@pytest.mark.parametrize(
    "bad", ["x.key;", "3key,", "-1.a;", "3.keyX1.a;", ".a;", "123456", "٣.key;"]
)
def test_malformed_input_is_refused(bad):
    with pytest.raises(GuacError):
        InstructionParser().feed(bad)


def test_an_endless_instruction_is_refused():
    with pytest.raises(GuacError):
        InstructionParser().feed("99999." + "a" * (MAX_INSTRUCTION + 1))


def test_domain_is_taken_from_the_user_name():
    assert split_domain("CORP\\ali") == ("CORP", "ali")
    assert split_domain("ali@corp.example") == ("", "ali@corp.example")
    assert split_domain("Administrator") == ("", "Administrator")
