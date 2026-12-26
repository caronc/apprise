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

"""YAML-specific support for loading configuration and template variables.

PyYAML remains responsible for parsing and constructing configuration data.
``safe_load()`` only measures the merge keys (``<<``) in a document before
PyYAML builds it.  The other helpers inspect the resulting ``urls`` values so
template handling does not require a custom loader.
"""

from collections.abc import Collection
import sys
from typing import Any, Optional

from ..exception import AppriseInvalidData
from .template import (
    TEMPLATE_VAR_RE,
    TemplatePlaceholderMap,
    normalize_name,
)

# These values are assembled by ConfigBase rather than treated as ordinary
# plugin settings during the final YAML re-apply:
#
# - ``tag`` and ``tags`` have already been parsed and combined with global
#   tags. Reapplying the original string or list would discard that set.
# - ``asset`` is always the caller's AppriseAsset. A YAML option with the same
#   name must never replace that trusted object with configuration data.
#
# Keeping this list beside the other YAML rules makes the unusual second-pass
# behavior explicit without adding YAML details back to config/base.py.
YAML_REAPPLY_SKIP = frozenset(("tag", "tags", "asset"))

# Maximum values allowed after YAML aliases (``*name``) are expanded.
YAML_EXPANDED_MAX = 100000

# Maximum nesting allowed after YAML aliases are expanded.
YAML_DEPTH_MAX = 20

# Maximum characters allowed after YAML aliases are expanded.  A longer
# configuration is still accepted when its aliases are not the reason.
YAML_TEXT_MAX = 1000000

# Maximum characters allowed once the text that services share (their URL,
# the settings beside it and the global tags) is copied to each of them.
YAML_SHARED_TEXT_MAX = 2000000

# Most digits allowed in a whole number.  Python refuses to turn a longer one
# into text, and can be told to refuse even shorter ones.  A number written
# with more digits than this is refused before it is worked out.
YAML_INT_DIGITS_MAX = 4300

# The tag PyYAML gives a whole number.
INT_TAG = "tag:yaml.org,2002:int"

# The tag PyYAML gives a ``<<`` merge key.
MERGE_TAG = "tag:yaml.org,2002:merge"


class WrittenNumber(int):
    """A whole number that remembers how it was written.

    - Settings such as ``retry`` use it like any other number.
    - Text, such as a recipient, uses ``written`` instead.
    """

    # The text found in the configuration
    written = ""


def text_size(value: Any) -> int:
    """Return about how many characters ``value`` takes up as text.

    - Lists and mappings count as 0; what they hold is measured on its own.
    - AppriseInvalidData is raised for a number too large to become text.
    """
    if isinstance(value, (str, bytes)):
        return len(value)

    if not isinstance(value, int):
        return 0

    # Every bit is worth about 0.30103 of a digit.  Working it out this way
    # is quick no matter how large the number is.
    digits = value.bit_length() * 30103 // 100000 + 1

    # Python's own limit, where it has one (0 turns it off)
    limit = getattr(sys, "get_int_max_str_digits", lambda: 0)()
    limit = min(limit or YAML_INT_DIGITS_MAX, YAML_INT_DIGITS_MAX)

    # The estimate can be one digit too high, so a close call is checked
    # exactly
    if digits > limit + 1 or (digits > limit and abs(value) >= 10**limit):
        raise AppriseInvalidData(
            "Apprise YAML configuration contains a number that is too large."
        )

    return len(value.written) if isinstance(value, WrittenNumber) else digits


def expanded_size(value: Any) -> Optional[tuple[int, int, int]]:
    """Return ``(values, depth, text)`` after aliases expand.

    - ``text`` is about how many characters the values and keys hold.
    - None is returned for a loop.
    - AppriseInvalidData is raised for a number too large to become text.

    Each container is measured once, and iterative traversal safely handles
    shared or deeply nested structures.
    """
    sizes = {}
    active = set()
    pending = [(value, False)]

    while pending:
        current, measured = pending.pop()
        if not isinstance(current, (dict, list, tuple, set)):
            continue

        marker = id(current)
        children = (
            list(current.values()) if isinstance(current, dict) else current
        )

        if measured:
            # Every child has been measured; add up sizes, keep the deepest
            measures = [
                sizes[id(child)]
                if isinstance(child, (dict, list, tuple, set))
                else (1, 0, text_size(child))
                for child in children
            ]

            # The names in a mapping are repeated by aliases too
            keys = current if isinstance(current, dict) else ()
            sizes[marker] = (
                1 + sum(size for size, _, _ in measures),
                1 + max((depth for _, depth, _ in measures), default=0),
                sum(text for _, _, text in measures)
                + sum(text_size(key) for key in keys),
            )
            active.discard(marker)
            continue

        if marker in sizes:
            # An alias of something already measured
            continue

        if marker in active:
            # We reached a list or mapping from inside itself
            return None

        active.add(marker)
        pending.append((current, True))
        pending.extend((child, False) for child in children)

    # Anything that is not a list or mapping was never measured above
    return sizes.get(id(value)) or (1, 0, text_size(value))


def merged_size(node: Any) -> Optional[int]:
    """Return how many entries merge keys (``<<``) make PyYAML copy.

    - A merge key copies every entry of the mapping it names, so a short
      chain of merges can ask PyYAML to copy millions.
    - ``node`` is the document's structure before PyYAML builds it.
    - None is returned when a mapping merges itself or a mapping it is
      inside of.
    """
    # Entries each list or mapping holds once its merges are copied in.
    sizes = {}

    # Lists and mappings we are currently inside of.
    active = set()

    # Running total of entries copied by every merge key.
    total = 0

    # Work through the document without recursion.  Each entry is a node
    # and whether everything inside it has already been measured.
    pending = [(node, False)]
    while pending:
        current, measured = pending.pop()

        # An empty document is None.  Every other entry is a node.
        kind = getattr(current, "id", None)
        if kind not in ("mapping", "sequence"):
            # Plain values hold nothing to merge.
            continue

        # Aliases share one node, so its id identifies every copy of it.
        marker = id(current)
        if measured:
            # Everything inside has been measured; add up this one.
            size = 0
            if kind == "mapping":
                for key, value in current.value:
                    if key.tag != MERGE_TAG:
                        # An ordinary entry.
                        size += 1
                        continue

                    # A merge names one mapping or a list of them.
                    merged = value.value if value.id == "sequence" else [value]
                    for entry in merged:
                        if id(entry) in active:
                            # It merges a mapping it is inside of, which
                            # has no size yet.
                            return None

                        # Every entry of the named mapping is copied in.
                        copied = sizes.get(id(entry), 0)
                        size += copied
                        total += copied

                if total > YAML_EXPANDED_MAX:
                    # Already too large; no need to measure the rest.
                    return total

            sizes[marker] = size
            active.discard(marker)
            continue

        if marker in sizes or marker in active:
            # An alias of something already measured, or of a list or
            # mapping we are inside of.  Building the document handles
            # (or refuses) those like any other alias.
            continue

        # Measure everything inside first, then come back to this one.
        active.add(marker)
        pending.append((current, True))

        # A mapping holds (key, value) pairs; a list holds its items.
        children = (
            [item for pair in current.value for item in pair]
            if kind == "mapping"
            else current.value
        )
        pending.extend((child, False) for child in children)

    return total


def whole_number(loader: Any, node: Any) -> int:
    """Read a whole number, remembering its text when the two may differ.

    - YAML reads ``0654`` as octal (428) and ``123:45`` as hours and minutes
      (7425), but either could be a chat ID.
    - AppriseInvalidData is raised for a number too long to be real.
    """
    # A list or mapping can be tagged as a number (!!int) too.  Its value is
    # not text, and PyYAML refuses it below.
    text = node.value if isinstance(node.value, str) else ""

    # A sign, and underscores between the digits, do not count
    if len(text.lstrip("+-").replace("_", "")) > YAML_INT_DIGITS_MAX:
        # Working out a very long number can take a lot of time
        raise AppriseInvalidData(
            "Apprise YAML configuration contains a number that is too large."
        )

    number = loader.construct_yaml_int(node)
    if text.startswith("0") or not text.isdigit():
        # Keep what was written along with the number
        number = WrittenNumber(number)
        number.written = text

    return number


def safe_load(content: str) -> Any:
    """Read YAML like ``yaml.safe_load()``, checking merge keys first.

    - AppriseInvalidData is raised when merge keys (``<<``) loop, or copy
      more than YAML_EXPANDED_MAX entries.
    - A number such as ``0654`` or ``123:45`` also remembers how it was
      written; see ``whole_number()``.
    - Anything else wrong is reported by PyYAML, as ``yaml.safe_load()``
      would.
    """
    # PyYAML is only loaded once YAML is read.
    import yaml

    loader = yaml.SafeLoader(content)

    # Only this loader is changed; other users of PyYAML are not affected
    loader.yaml_constructors = {
        **loader.yaml_constructors,
        INT_TAG: whole_number,
    }
    try:
        # Read the document's layout first.  Merge keys (<<) copy whole
        # mappings while PyYAML builds it, so check that cost beforehand.
        node = loader.get_single_node()
        merged = merged_size(node)
        if merged is None:
            raise AppriseInvalidData(
                "A merge key (<<) in Apprise YAML configuration refers to"
                " its own mapping."
            )

        if merged > YAML_EXPANDED_MAX:
            raise AppriseInvalidData(
                "Apprise YAML configuration copies more than"
                f" {YAML_EXPANDED_MAX} values through its merge keys (<<)."
            )

        # An empty document has nothing to build.
        return None if node is None else loader.construct_document(node)

    finally:
        # Release what the loader is holding.
        loader.dispose()


def written_text(value: Any) -> str:
    """Return ``value`` as text, the way it was written when that is known."""
    return value.written if isinstance(value, WrittenNumber) else str(value)


def numbers_to_text(value: Any) -> Any:
    """Return ``value`` with its whole numbers turned into text.

    - Numbers inside of a list are turned into text too.
    - Anything else, including True and False, is returned as is.
    """
    if isinstance(value, (list, tuple, set)):
        return [numbers_to_text(entry) for entry in value]

    return (
        written_text(value)
        if isinstance(value, int) and not isinstance(value, bool)
        else value
    )


def template_references(value: Any) -> set[str]:
    """Return normalized ``${NAME}`` references from YAML URL values.

    URL mapping keys are inspected because Apprise permits a URL to introduce
    settings below it. Other mapping keys are literal YAML/plugin setting names
    and must never become variables; only their values are searched.

    Traversal is iterative and visits aliased containers once. This handles
    YAML anchors and cycles without recursion growth while the bounded template
    expression keeps each string scan linear.
    """
    references = set()
    visited = set()
    pending = [value]

    while pending:
        current = pending.pop()
        if isinstance(current, str):
            references.update(
                normalize_name(match.group("name"))
                for match in TEMPLATE_VAR_RE.finditer(current)
            )
            continue

        if not isinstance(current, (dict, list, tuple, set)):
            # Numbers, flags, nulls, and other scalar values cannot contain a
            # template marker and need no further inspection.
            continue

        marker = id(current)
        if marker in visited:
            # YAML aliases can reuse a container or form a loop. Neither case
            # should duplicate diagnostics or make this debug scan unbounded.
            continue
        visited.add(marker)

        if isinstance(current, dict):
            for key, item in current.items():
                # Only URL-shaped keys carry configurable text. A key such as
                # ``+X-${NAME}`` is a literal setting name by design.
                if isinstance(key, str) and "://" in key:
                    pending.append(key)
                pending.append(item)
        else:
            pending.extend(current)

    return references


def template_in_schema(url: Any, declared: Collection[str]) -> Optional[str]:
    """Return a declared variable used before a URL's ``://`` separator.

    The schema chooses the temporary parser before template values are known,
    so it can never be variable. Marker-like text that was not declared remains
    ordinary text and follows Apprise's normal invalid-URL handling.
    """
    if not isinstance(url, str):
        return None

    # Use the first literal separator. A later URL in a path/query cannot move
    # the schema boundary past a marker, and a preceding backslash does not
    # escape ``://`` or make a variable schema valid.
    separator = url.find("://")
    declared = set(declared)
    for match in TEMPLATE_VAR_RE.finditer(url):
        name = normalize_name(match.group("name"))
        if name in declared and (separator < 0 or match.start() < separator):
            return name

    return None


def dropped_template(
    url: str,
    results: dict,
    placeholders: Optional[TemplatePlaceholderMap],
) -> Optional[str]:
    """Return a declared marker discarded by a service URL parser.

    Some URL positions are type-sensitive. A parser may appear to accept a
    placeholder while dropping it or damaging a nearby field. Rejecting that
    entry is safer than later constructing a service from incomplete values.
    """
    if not placeholders:
        return None

    # The saved source URL still contains every marker, so compare only the
    # fields that the plugin parser actually retained.
    parsed = placeholders.used(
        {key: value for key, value in results.items() if key != "url"}
    )
    missing = placeholders.used(url) - parsed

    # Stable selection keeps logs and tests deterministic if several markers
    # were lost by the same parser.
    return sorted(missing)[0] if missing else None


def templated_tag(
    results: Any, placeholders: Optional[TemplatePlaceholderMap]
) -> bool:
    """Return whether a parsed entry makes ``tag`` or ``tags`` variable.

    Tags control Apprise routing and therefore must be known before a pending
    notification service is resolved. A tag or tags value on the URL itself
    belongs to the plugin and is not checked.
    """
    if not placeholders or not isinstance(results, dict):
        return False

    # The YAML tag and tags keys both end up here before this check runs.
    tags = results.get("tag", ())
    if placeholders.used(tags):
        # Per-service YAML tag values have already been encoded.
        return True

    # Global tags are deliberately not encoded with plugin arguments. Inspect
    # their original marker text and reject only names declared as variables.
    return bool(template_references(tags) & set(placeholders.schema.names))
