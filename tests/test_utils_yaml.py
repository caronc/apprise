# BSD 2-Clause License
#
# Apprise - Push Notification Library.
# Copyright (c) 2026, Chris Caron <lead2gold@gmail.com>
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice,
#    this list of conditions and the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above copyright notice,
#    this list of conditions and the following disclaimer in the documentation
#    and/or other materials provided with the distribution.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
# LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
# CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
# SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
# INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
# CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
# ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.

"""Tests for the small YAML/template inspection boundary."""

import copy
from unittest import mock

import pytest
import yaml

from apprise.exception import AppriseInvalidData
from apprise.utils.parse import QSD_FULL_MODE_KEYS
from apprise.utils.template import TemplatePlaceholderMap, TemplateSchema
from apprise.utils.yaml import (
    YAML_INT_DIGITS_MAX,
    WrittenNumber,
    dropped_template,
    expanded_size,
    merged_size,
    safe_load,
    template_in_schema,
    template_references,
    templated_tag,
    text_size,
    written_text,
)


def placeholders(*names):
    """Create the same placeholder map used while parsing YAML URLs."""
    return TemplatePlaceholderMap(TemplateSchema.parse(list(names)), "")


def test_yaml_template_references_walks_values_and_url_keys_once():
    """Scan supported containers without treating names as values."""
    loop = []
    loop.append(loop)
    shared = ("${TUPLE}",)
    value = [
        None,
        7,
        "${PLAIN} and malformed ${NO-DASH}",
        {
            "json://${HOST}/": {
                "+${LITERAL_KEY}": "${VALUE}",
                "nested": shared,
            },
            "ordinary": shared,
        },
        {"${SET}"},
        loop,
    ]

    assert template_references(value) == {
        "plain",
        "host",
        "value",
        "tuple",
        "set",
    }


@pytest.mark.parametrize(
    ("url", "declared", "expected"),
    [
        (None, {"t"}, None),
        ("json://host/${T}", {"t"}, None),
        ("${OTHER}://host/", {"t"}, None),
        ("${T}://host/", {"t"}, "t"),
        ("json${T}://host/", ("t",), "t"),
        ("${T}user:pass@host/", {"t"}, "t"),
        ("${T}/path://later", {"t"}, "t"),
        ("${T}localhost/?url=http://bad.actor.com", {"t"}, "t"),
        (r"abc${T}s\://localhost", {"t"}, "t"),
        ("json://host/${T}://later", {"t"}, None),
    ],
)
def test_yaml_template_schema_boundary(url, declared, expected):
    """Only declared markers at or before the schema boundary are refused."""
    assert template_in_schema(url, declared) == expected


def test_yaml_dropped_template_reports_stable_missing_name():
    """Parser loss is detected without considering the saved source URL."""
    mapping = placeholders("a", "b")
    url = mapping.encode_url("json://user:${B}@host/${A}")

    assert dropped_template(url, {}, None) is None
    assert dropped_template(url, {"path": url}, mapping) is None
    assert (
        dropped_template(
            url,
            {
                "url": url,
                "password": mapping.encode("${B}"),
            },
            mapping,
        )
        == "a"
    )


@pytest.mark.parametrize("bucket", ("qsd", *QSD_FULL_MODE_KEYS))
def test_yaml_templated_tag_ignores_url_values(bucket):
    """A tag in the URL query belongs to the plugin and is allowed."""
    mapping = placeholders("t")
    assert not templated_tag(
        {bucket: {"tag": mapping.encode("${T}")}}, mapping
    )


def test_yaml_templated_tag_handles_encoded_and_global_values():
    """Per-service placeholders and raw global tags are both detected."""
    mapping = placeholders("t")

    assert templated_tag({"tag": {mapping.encode("${T}")}}, mapping)
    assert templated_tag({"tag": {"${T}"}}, mapping)
    assert not templated_tag({"qsd": None, "tag": {"${OTHER}"}}, mapping)
    assert not templated_tag([], mapping)
    assert not templated_tag({"tag": set()}, None)


def test_yaml_merged_size():
    """Count entries that merge keys copy, and refuse merge loops."""
    # Nothing to build
    assert merged_size(None) == 0
    assert merged_size(yaml.compose("text")) == 0

    # Ordinary entries and lists copy nothing
    assert merged_size(yaml.compose("{a: 1, b: [1, 2]}")) == 0

    # Each merge copies every entry of the mappings it names
    assert (
        merged_size(
            yaml.compose(
                "base: &b {x: 1, y: 2}\n"
                "one: {<<: *b, z: 3}\n"
                "two: {<<: [*b, *b]}\n"
            )
        )
        == 2 + 4
    )

    # A merge chain grows quickly, so measuring stops past the limit
    lines = ["l0: &l0 {a: 1}"]
    for i in range(1, 300):
        lines.append(f"l{i}: &l{i} {{<<: [*l{i - 1}, *l{i - 1}]}}")
    assert merged_size(yaml.compose("\n".join(lines))) > 100000

    # An ordinary alias loop is left for the later checks
    assert merged_size(yaml.compose("a: &a [*a]")) == 0

    # A mapping that merges itself, or one it is inside of
    assert merged_size(yaml.compose("a: &a {b: 1, <<: *a}")) is None
    assert merged_size(yaml.compose("a: &a {b: {<<: [*a]}}")) is None


def test_yaml_safe_load():
    """Read YAML like yaml.safe_load(), refusing merges that cost too much."""
    # Ordinary content, an empty document and a small merge
    assert safe_load("a: 1\nb: [1, 2]") == {"a": 1, "b": [1, 2]}
    assert safe_load("") is None
    assert safe_load("base: &b {x: 1}\none: {<<: *b, y: 2}")["one"] == {
        "x": 1,
        "y": 2,
    }

    # A merge chain is refused before PyYAML copies anything
    lines = ["l0: &l0 {a: 1}"]
    for i in range(1, 300):
        lines.append(f"l{i}: &l{i} {{<<: [*l{i - 1}, *l{i - 1}]}}")
    with pytest.raises(AppriseInvalidData, match="merge keys"):
        safe_load("\n".join(lines))

    # A mapping that merges itself
    with pytest.raises(AppriseInvalidData, match="its own mapping"):
        safe_load("a: &a {b: 1, <<: *a}")

    # Content PyYAML can not read
    with pytest.raises(yaml.YAMLError):
        safe_load("a: [1")


def test_yaml_written_number():
    """A number keeps its YAML value, and remembers how it was written."""
    for text, value in (
        # Read as octal
        ("0654", 0o654),
        ("00666", 0o666),
        ("-0666", -0o666),
        ("015555550100", 0o15555550100),
        ("01_555_555_0100", 0o15555550100),
        # Read as hours and minutes
        ("123:45", 7425),
        ("-1001234:45", -60074085),
        # Other ways to write a number
        ("0", 0),
        ("+15555550100", 15555550100),
        ("-1001234", -1001234),
        ("0x1F4A0", 0x1F4A0),
        ("0b101010", 0b101010),
    ):
        number = safe_load(text)
        assert isinstance(number, WrittenNumber)
        assert number == value == yaml.safe_load(text)
        assert written_text(number) == text
        assert text_size(number) == len(text)

        # A copy remembers it too
        assert written_text(copy.deepcopy(number)) == text

    # A plain number already matches its text
    number = safe_load("15555550100")
    assert type(number) is int
    assert written_text(number) == "15555550100"

    # A list or mapping can not be tagged as a number
    for text in ("!!int [1]", "!!int {a: 1}"):
        with pytest.raises(yaml.YAMLError):
            safe_load(text)


def test_yaml_longest_number():
    """A sign or underscores do not count towards the most digits allowed."""
    digits = "9" * YAML_INT_DIGITS_MAX
    for sign in ("", "-", "+"):
        assert written_text(safe_load(sign + digits)) == sign + digits
        with pytest.raises(AppriseInvalidData, match="too large"):
            safe_load(f"{sign}{digits}9")

    # Underscores are only there to make it easier to read
    assert safe_load(f"9_{digits[1:]}") == int(digits)


def test_yaml_long_number():
    """Refuse a very long number before working it out."""
    with mock.patch.object(yaml.SafeLoader, "construct_yaml_int") as construct:
        for text in ("1" + ":1" * 60000, "0" + "7" * 60000, "9" * 60000):
            with pytest.raises(AppriseInvalidData, match="too large"):
                safe_load(text)

    # PyYAML was never asked to
    construct.assert_not_called()


def test_yaml_tagged_number_aliases():
    """Refuse nested aliases tagged as a number without expanding them."""
    # Every line doubles the one before it; written out in full this would
    # take far more memory than any machine has
    lines = ["a0: &a0 [1, 1]"]
    lines += [f"a{i}: &a{i} [*a{i - 1}, *a{i - 1}]" for i in range(1, 60)]
    lines.append("number: !!int [*a59]")
    with pytest.raises(yaml.YAMLError):
        safe_load("\n".join(lines))


def test_yaml_expanded_size():
    """Count expanded values and depth while rejecting loops."""
    assert expanded_size("text") == (1, 0, 4)
    assert expanded_size(None) == (1, 0, 0)
    assert expanded_size([]) == (1, 1, 0)
    # Every list or mapping counts as one, plus whatever it holds
    assert expanded_size({"a": ["b", "c"], "d": ("e",), "f": {"g"}}) == (
        8,
        2,
        7,
    )

    # Each level repeats the one below it twice
    shared = ["x"]
    for _ in range(80):
        shared = [shared, shared]

    assert expanded_size({"tag": shared}) == (3 * 2**80, 82, 2**80 + 3)

    # Siblings that share one list are not mistaken for a loop
    common = ["y"]
    assert expanded_size([common, {"to": common}, [common]]) == (9, 3, 5)

    loop = []
    loop.append(loop)
    assert expanded_size({"tag": loop}) is None

    looping_map = {}
    looping_map["self"] = [looping_map]
    assert expanded_size(looping_map) is None


def test_yaml_text_size():
    """Measure the text a value takes up, and refuse oversized numbers."""
    assert text_size("text") == 4
    assert text_size(b"abc") == 3
    for value in (None, 1.5, ["text"], {"a": "b"}):
        assert text_size(value) == 0

    # A number is close to its real length, and never shorter
    for value in (0, 7, 15555550100, -15555550100, 10**4000):
        digits = len(str(abs(value)))
        assert digits <= text_size(value) <= digits + 1

    # The longest numbers allowed are accepted; one more digit is not
    largest = 10**YAML_INT_DIGITS_MAX
    for value in (largest - 1, 1 - largest):
        assert text_size(value) >= YAML_INT_DIGITS_MAX
    for value in (largest, -largest, largest * 100):
        with pytest.raises(AppriseInvalidData):
            text_size(value)

    # Found inside of a list, or used as a name
    for value in ([1 << 20000], {1 << 20000: "a"}):
        with pytest.raises(AppriseInvalidData):
            expanded_size(value)
