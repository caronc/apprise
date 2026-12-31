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

# Read and escape the parts of a line of CommonMark: code spans, links,
# autolinks and backslash escapes.

from bisect import bisect_left
from functools import lru_cache
import re
import unicodedata

from ...utils.format import MARKDOWN_BLANK_LINE_RE

# Keep related constants together and define dependent patterns afterward.

# CommonMark ASCII punctuation; Unicode categories cover other characters.
_CM_ASCII_PUNCTUATION = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"

# Characters a backslash acts on. Before a line ending it marks a hard line
# break, and before anything else (such as a letter) it is ordinary text.
COMMONMARK_ESCAPABLE = _CM_ASCII_PUNCTUATION + "\r\n"

# Allow several full-body destination scans while keeping total work linear.
SCAN_BUDGET_MULTIPLIER = 4

# How deeply link labels may nest; a deeper "[" is kept as plain text so
# heavily nested input cannot make the conversion slow
MAX_LINK_DEPTH = 32

# After the shared scan budget is spent, allow a short probe for nearby URL
# endings without permitting an unbounded search.
MIN_SCAN_ALLOWANCE = 256

# A CommonMark autolink scheme: a letter followed by 1-31 more letters,
# digits, "+", "-", or "." -- 2 to 32 characters before the ":".
_AUTOLINK_SCHEME_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]{1,31}:")

# What may follow the ">" of an address, on the same line or the next one: the
# end of the link, the start of a title, or nothing yet
_AFTER_ADDRESS_RE = re.compile(
    r"[ \t]*(?:(?:\r\n?|\n)[ \t]*)?(?:([)\"'(])|\Z)"
)

# An escaped character, or a backslash that the next chunk may complete. A
# backslash does not hide the end of a line.
_ESCAPED_PATTERN = r"\\(?:[^\r\n]|\Z)"

# An escaped character, a ">" that ends an address, or a blank line
_ADDRESS_END_RE = re.compile(
    rf"{_ESCAPED_PATTERN}|>{_AFTER_ADDRESS_RE.pattern}"
    rf"|{MARKDOWN_BLANK_LINE_RE.pattern}"
)

# An escaped character, one that may end a title, or a blank line
_TITLE_END_RE = re.compile(
    rf"{_ESCAPED_PATTERN}|[\"')]|{MARKDOWN_BLANK_LINE_RE.pattern}"
)

# Escape these CommonMark characters when they must remain literal.
_COMMONMARK_LITERAL_CHARS = "\\`*_[]()<>"


def commonmark_index_backtick_runs(text):
    r"""List where every run of backticks starts, grouped by its length.

    - Lets code-span lookups jump straight to a matching run of the same
      length instead of rescanning the text.
    - Escaped backticks (``\```) are plain text, so they are listed apart
      under ``("escaped", length)``. Each has the start of its line too.
      They can still end code, where a backslash means nothing.

    Example: ``"a`b``c"`` returns ``{1: [1], 2: [3]}`` (one single
    backtick at index 1, one double at index 3).
    """

    # Group positions by delimiter width.
    index = {}

    # Scan each character once.
    i = 0
    n = len(text)

    # Where the current line starts; \n, \r\n and \r all end one
    line = 0

    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            if text[i + 1] == "`":
                # Measure the whole run, as code would see it.
                j = i + 1
                while j < n and text[j] == "`":
                    j += 1
                index.setdefault(("escaped", j - i - 1), []).append(
                    (i + 1, line)
                )

            elif text[i + 1] in "\r\n":
                line = i + 2

            # Skip escaped characters so escaped backticks remain literal.
            i += 2
            continue

        if ch in "\r\n":
            line = i + 1

        if ch == "`":
            # Measure and record the complete backtick run.
            j = i
            while j < n and text[j] == "`":
                j += 1
            index.setdefault(j - i, []).append(i)
            i = j
            continue

        i += 1

    return index


def commonmark_find_backtick_run(index, start, run):
    """Find the next backtick run of an exact length at or after a position.

    - ``index`` comes from ``commonmark_index_backtick_runs()``.
    - Returns the run's start index, or ``None`` if there is no such run.
    - An escaped run only counts on the line that ``start`` is on, so a stray
      backtick can not reach into the text that follows.

    Example: ``commonmark_find_backtick_run({1: [0, 4]}, 1, 1)`` returns
    ``4``.
    """

    # Find the first run at or after the requested position.
    positions = index.get(run, ())
    pos = bisect_left(positions, start)
    found = positions[pos] if pos < len(positions) else None

    # An escaped run may come before it, such as the end of `C:\\`
    escaped = index.get(("escaped", run), ())
    pos = bisect_left(escaped, (start,))
    if pos < len(escaped):
        position, line = escaped[pos]
        if line <= start and (found is None or position < found):
            return position

    return found


def commonmark_decode_backslash_escapes(text):
    r"""Remove the backslash from escaped punctuation.

    - Use it on text that is not Markdown, such as a link URL or label.
    - Only punctuation that CommonMark allows to be escaped is changed,
      so Windows paths keep their backslashes.

    Example: ``r"a\_b"`` becomes ``"a_b"``, but ``r"C:\Users"`` stays
    the same.
    """
    out = []

    # Scan the text without allocating intermediate match objects.
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n and text[i + 1] in _CM_ASCII_PUNCTUATION:
            # Discard the backslash and keep only the escaped character.
            out.append(text[i + 1])
            i += 2
            continue
        out.append(ch)
        i += 1

    return "".join(out)


def commonmark_escape_link_url(url):
    r"""Make a Markdown link URL safe inside a ``<url|label>`` style link.

    - Removes Markdown backslash escapes.
    - ``&``, ``<`` and ``>`` become HTML entities.
    - ``|`` becomes ``%7C`` so it is not read as the label separator.

    Example: ``r"a\|b&c"`` becomes ``"a%7Cb&amp;c"``.
    """

    # Step 1: strip CommonMark backslash escapes so we recover the raw URL
    # characters before re-applying any encoding the target dialect needs.
    url = commonmark_decode_backslash_escapes(url)

    # Step 2: re-encode the characters that the <url|label> delimiter syntax
    # would mis-parse if left bare in the URL string.
    # "&" must come first to avoid double-encoding the entities below.
    url = url.replace("&", "&amp;").replace("<", "&lt;")
    url = url.replace(">", "&gt;")
    # "|" is the separator between the URL and label inside <url|label>;
    # percent-encode it so it cannot be mistaken for the delimiter.
    return url.replace("|", "%7C")


def commonmark_new_scan_budget(body):
    """Create a work limit shared by the link scanners for one message.

    - Pass the result as ``budget`` to ``commonmark_scan_angle_dest()``
      and ``commonmark_scan_paren_dest()``.
    - Each scan uses up some of it. Once it is gone, scans only look a
      short distance ahead, so a message full of broken links cannot make
      scanning slow.

    Example: ``commonmark_new_scan_budget("abc")`` returns ``[12]``.
    """
    return [len(body) * SCAN_BUDGET_MULTIPLIER]


def commonmark_open_link_label(out: list[str], link_stack: list[int]) -> bool:
    """Start buffering a link label at a ``[``.

    - Records where the label starts and adds the ``[`` to ``out``.
    - Returns ``False`` once labels nest deeper than ``MAX_LINK_DEPTH``;
      the caller then keeps the ``[`` as plain text.
    """
    if len(link_stack) >= MAX_LINK_DEPTH:
        return False

    link_stack.append(len(out))
    out.append("[")
    return True


def commonmark_take_link_label(out: list[str], link_stack: list[int]) -> str:
    """Remove the innermost buffered link label from ``out``.

    - Drops the label's opening ``[`` and everything after it.
    - Returns the label text, without the ``[``.
    """
    open_index = link_stack.pop()
    text = "".join(out[open_index + 1 :])
    del out[open_index:]
    return text


def commonmark_scan_angle_dest(body, i, n, budget=None):
    r"""Find where a ``](<url>)`` link ends.

    - ``i`` is the index of the ``]``.
    - Returns the index of the closing ``>``, or ``None`` if not found.
    - Escaped characters such as ``\>`` are skipped.
    - ``budget`` is optional (see ``commonmark_new_scan_budget()``).

    Example: in ``"[x](<https://a>)"``, ``i=2`` returns ``14``.
    """
    # Start immediately after the opening ``](<`` sequence.
    start = i + 3
    k = start

    # After the shared budget is spent, allow a small local scan. Include room
    # for ``>)`` so a URL at the fallback length can still close.
    limit = (
        n
        if budget is None or budget[0] > 0
        else min(n, start + MIN_SCAN_ALLOWANCE + 2)
    )

    # Scan until a complete two-character terminator can no longer fit.
    while k < limit - 1:
        if body[k] == "\\" and k + 1 < n:
            # Skip escape sequences -- they cannot be the terminator.
            k += 2
            continue
        if body[k] == ">" and body[k + 1] == ")":
            if budget is not None:
                budget[0] -= k - start
            return k
        k += 1

    if budget is not None:
        budget[0] -= k - start
    return None


def commonmark_scan_paren_dest(text, i, n, budget=None):
    """Find where a ``](url)`` link ends.

    - ``i`` is the index of the ``(``.
    - Returns the index of the matching ``)``, or ``None`` if the URL is
      not valid (for example, it contains a space or ``<``).
    - Balanced brackets inside the URL are allowed.
    - ``budget`` is optional (see ``commonmark_new_scan_budget()``).

    Example: in ``"[x](a_(b))"``, ``i=3`` returns ``9``.
    """
    depth = 1
    start = i + 1
    k = start

    # After the budget is spent, leave room for a nearby closing ``)``.
    limit = (
        n
        if budget is None or budget[0] > 0
        else min(n, start + MIN_SCAN_ALLOWANCE + 1)
    )

    while k < limit:
        ch = text[k]
        if ch == "\\" and k + 1 < n:
            k += 2
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                if budget is not None:
                    budget[0] -= k - start
                return k
        else:
            is_control = ord(ch) < 0x20 or ord(ch) == 0x7F
            if ch == "<" or is_control or _cm_is_whitespace(ch):
                if budget is not None:
                    budget[0] -= k - start
                return None
        k += 1

    if budget is not None:
        budget[0] -= k - start
    return None


def commonmark_scan_autolink_dest(text, i, n):
    """Check whether ``<scheme:...>`` at ``i`` is an autolink.

    - ``i`` is the index of the ``<``.
    - Returns ``(end, still_valid)``:

      - ``end`` is the index of the closing ``>``, or ``None``.
      - ``still_valid`` is ``False`` once a space or other character that
        is not allowed is seen. It stays ``True`` if the text simply ends
        first.

    Examples:

    - ``"<https://a*b>"`` returns ``(12, True)``.
    - ``"<https://a b>"`` returns ``(None, False)``.
    """
    match = _AUTOLINK_SCHEME_RE.match(text, i + 1)
    if not match:
        return None, False

    k = match.end()
    while k < n:
        ch = text[k]
        if ch == ">":
            return k, True
        # A nested "<", a control character, or whitespace rules out a
        # genuine autolink -- CommonMark allows none of these in its
        # destination.
        is_control = ord(ch) < 0x20 or ord(ch) == 0x7F
        if ch == "<" or is_control or _cm_is_whitespace(ch):
            return None, False
        k += 1

    # Ran out of text before finding a terminator or a disqualifier.
    return None, True


def _commonmark_escape_literal(text):
    """Escape syntax characters in fragments known to be literal text."""
    return "".join(
        f"\\{ch}" if ch in _COMMONMARK_LITERAL_CHARS else ch for ch in text
    )


def _commonmark_link_rest(text, i, pending):
    """Return where a ``<address>`` link that was cut in two ends.

    - ``pending`` says which part of the link comes first, and is updated
      when the link is still not finished at the end of ``text``:

      - ``in_link_dest``: the address, up to its ``>``.
      - ``dest_gt``: set as well when only the ``>`` was seen so far.
      - ``in_title``: the title, up to this closing character.
      - ``in_escape``: set as well when the first character is escaped.

    - A ``>`` ends the address only if a ``)`` or a title comes next. Spaces
      and one line break may come between them.
    - A blank line ends the paragraph, so the link was never finished.
    - The ``)`` after a title is left for the caller, as it is plain text.
    """
    if i >= len(text):
        # There is nothing to read yet
        return i

    if pending.pop("in_escape", False) and text[i] not in "\r\n":
        # The backslash before this character was in the last chunk
        i += 1

    closer = pending.pop("in_title", None)
    if closer is None:
        match = None
        del pending["in_link_dest"]
        if pending.pop("dest_gt", False):
            # The ">" was the last thing seen, so look at what follows it
            match = _AFTER_ADDRESS_RE.match(text, i)

        if not match:
            # Find the end of the address, stepping over escaped characters
            for found in _ADDRESS_END_RE.finditer(text, i):
                if found[0][0] == ">":
                    match = found
                    break

                if found[0][0] != "\\":
                    # A blank line
                    return found.end()

                if found[0] == "\\":
                    pending["in_escape"] = True

        if not match or not match[1]:
            # The link goes on in the next chunk
            pending["in_link_dest"] = True
            if match:
                pending["dest_gt"] = True

            return len(text)

        i = match.end()
        if match[1] == ")":
            # There is no title
            return i

        closer = ")" if match[1] == "(" else match[1]

    # Find the end of the title
    for found in _TITLE_END_RE.finditer(text, i):
        if found[0] == closer or found[0][0] in "\r\n":
            return found.end()

        if found[0] == "\\":
            pending["in_escape"] = True

    pending["in_title"] = closer
    return len(text)


# These checks depend only on their arguments, so their results are safe to
# cache. Repeated characters can then reuse earlier Unicode lookups.


@lru_cache(maxsize=8192)
def _cm_is_whitespace(ch):
    """Return whether ``ch`` is CommonMark whitespace or a boundary."""
    if ch is None:
        return True
    if ch in " \t\n\r\f\v":
        return True
    return unicodedata.category(ch) == "Zs"


@lru_cache(maxsize=8192)
def _cm_is_punctuation(ch):
    """Return whether ``ch`` is CommonMark punctuation or a symbol."""
    if ch is None:
        # Callers classify a missing boundary as whitespace first, so this
        # fallback is defensive only.
        return False
    if ch in _CM_ASCII_PUNCTUATION:
        return True
    return unicodedata.category(ch)[0] in ("P", "S")
