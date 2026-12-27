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

# Match and render the ``*`` and ``_`` runs that make text bold or italic.

from functools import lru_cache
import re

from .inline import (
    _cm_is_punctuation,
    _cm_is_whitespace,
)

# Unicode's Private Use areas, where placeholder characters are taken from
_PRIVATE_USE_RANGES = (
    (0xE000, 0xF8FF),
    (0xF0000, 0xFFFFD),
    (0x100000, 0x10FFFD),
)

# The total number of Private Use characters
_PRIVATE_USE_TOTAL = sum(end - start + 1 for start, end in _PRIVATE_USE_RANGES)

# One Private Use character, in any of the areas above
_PRIVATE_USE_CLASS = "".join(
    f"{chr(start)}-{chr(end)}" for start, end in _PRIVATE_USE_RANGES
)
_PRIVATE_USE_RE = re.compile(f"[{_PRIVATE_USE_CLASS}]")

# A run of anything that is not a Private Use character
_NON_PRIVATE_USE_RE = re.compile(f"[^{_PRIVATE_USE_CLASS}]+")


def _private_use_chars():
    """Yield every Private Use character, in slot order."""
    for start, end in _PRIVATE_USE_RANGES:
        yield from map(chr, range(start, end + 1))


def commonmark_pick_emphasis_sentinel(body):
    r"""Pick a marker character that does not appear anywhere in ``body``.

    - Converters temporarily swap ``*`` and ``_`` runs for numbered
      placeholders like ``S0S``, ``S1S`` (``S`` is the marker). Once they
      know which runs pair up, the placeholders are replaced with the
      service's bold or italic syntax.
    - The marker must not already be in the message, or user text could
      be mistaken for a placeholder.
    - It is taken from Unicode's Private Use area, which normal text
      almost never uses. Usually this is ``"\ue000"``.
    - If the message already uses every Private Use character, a
      two-character marker is returned instead.

    Examples:

    - ``commonmark_pick_emphasis_sentinel("hi *there*")`` returns
      ``"\ue000"``.
    - ``commonmark_pick_emphasis_sentinel("x\ue000")`` returns
      ``"\ue001"``.
    """
    if not _PRIVATE_USE_RE.search(body):
        # Most messages use no Private Use characters at all
        return chr(_PRIVATE_USE_RANGES[0][0])

    # Keep only the Private Use characters; a bounded set of them is all
    # that is needed to see which are in use
    private = _NON_PRIVATE_USE_RE.sub("", body)
    present = set(private)
    for char in _private_use_chars():
        if char not in present:
            # The first Private Use character the message does not use
            return char

    # Every one is taken, so pair one with a character that never follows
    # it.  A character used k times has at most k different followers, so
    # one used fewer times than there are Private Use characters always
    # has a free partner; only a few need counting to find one.
    first = next(
        char
        for char in _private_use_chars()
        if private.count(char) < _PRIVATE_USE_TOTAL - 1
    )
    follows = re.compile(re.escape(first) + f"(?=([{_PRIVATE_USE_CLASS}]))")
    taken = {match.group(1) for match in follows.finditer(body)}

    # A pair is always two different characters
    taken.add(first)
    return first + next(
        char for char in _private_use_chars() if char not in taken
    )


def _commonmark_emphasis_marker_pattern(sentinel):
    """Match sentinel-wrapped indexes in the accompanying delimiter list."""
    escaped = re.escape(sentinel)
    return re.compile(escaped + r"(\d+)" + escaped)


def commonmark_emphasis_run(body, i, n, delimiters, out, sentinel):
    """Swap the ``*`` or ``_`` run at ``i`` for a numbered placeholder.

    - Adds a description of the run to ``delimiters`` (its character,
      length, and whether it can open or close emphasis).
    - Appends ``sentinel + index + sentinel`` to ``out``.
    - Returns the index just past the run.
    - Call ``commonmark_render_emphasis_markers()`` when done.

    Example: for ``"**bold**"`` at ``i=0`` with ``sentinel="S"``, ``out``
    gets ``"S0S"`` and ``2`` is returned.
    """
    ch = body[i]

    # Measure the full delimiter run starting at i.
    j = i
    while j < n and body[j] == ch:
        j += 1

    prev_ch = body[i - 1] if i > 0 else None
    next_ch = body[j] if j < n else None

    delimiters.append(
        {
            "char": ch,
            "numdelims": j - i,
            "origdelims": j - i,
            "can_open": commonmark_can_open_emphasis(ch, prev_ch, next_ch),
            "can_close": commonmark_can_close_emphasis(ch, prev_ch, next_ch),
            "events": [],
        }
    )

    index = len(delimiters) - 1
    out.append(f"{sentinel}{index}{sentinel}")

    # Return the position right after the full delimiter run.
    return j


def commonmark_render_emphasis_events(events, strong_markers, regular_markers):
    """Build the markers to output for one ``*`` or ``_`` run.

    - ``events`` is the run's list of ``("open" | "close", is_strong)``.
    - Returns ``(close_part, open_part)``. Closing markers come first.

    Example: ``[("open", True)]`` with strong markers ``("<b>", "</b>")``
    returns ``("", "<b>")``.
    """
    close_part = "".join(
        (strong_markers[1] if is_strong else regular_markers[1])
        for kind, is_strong in events
        if kind == "close"
    )
    # Open markers nest around content collected after them, so the
    # outermost open (the first one recorded) must render last.
    open_part = "".join(
        (strong_markers[0] if is_strong else regular_markers[0])
        for kind, is_strong in reversed(events)
        if kind == "open"
    )
    return close_part, open_part


def commonmark_render_emphasis_markers(
    text, delimiters, strong_markers, regular_markers, sentinel
):
    """Replace the placeholders with the service's bold and italic markers.

    - ``text`` and ``delimiters`` come from
      ``commonmark_emphasis_run()``.
    - ``strong_markers`` and ``regular_markers`` are ``(open, close)``
      pairs.
    - A run with no partner is put back as its original ``*`` or ``_``.

    Example: ``"**hi** and *x*"`` becomes ``"S0ShiS1S and S2SxS3S"``, and
    with ``("<b>", "</b>")`` and ``("<i>", "</i>")`` this returns
    ``"<b>hi</b> and <i>x</i>"``.
    """
    commonmark_match_emphasis(delimiters)

    def _substitute(match):
        descriptor = delimiters[int(match.group(1))]
        leftover = descriptor["char"] * descriptor["numdelims"]
        close_part, open_part = commonmark_render_emphasis_events(
            descriptor["events"], strong_markers, regular_markers
        )
        return close_part + leftover + open_part

    marker_re = _commonmark_emphasis_marker_pattern(sentinel)
    return marker_re.sub(_substitute, text)


# These checks depend only on their arguments, so their results are safe to
# cache. Repeated characters can then reuse earlier lookups.


@lru_cache(maxsize=8192)
def _cm_flanking(prev_ch, next_ch):
    """Return a delimiter run's left- and right-flanking flags."""
    left_flanking = not _cm_is_whitespace(next_ch) and (
        not _cm_is_punctuation(next_ch)
        or _cm_is_whitespace(prev_ch)
        or _cm_is_punctuation(prev_ch)
    )
    right_flanking = not _cm_is_whitespace(prev_ch) and (
        not _cm_is_punctuation(prev_ch)
        or _cm_is_whitespace(next_ch)
        or _cm_is_punctuation(next_ch)
    )
    return left_flanking, right_flanking


@lru_cache(maxsize=8192)
def commonmark_can_open_emphasis(delim_char, prev_ch, next_ch):
    """Return whether a ``*`` or ``_`` run can start emphasis.

    - ``prev_ch`` and ``next_ch`` are the characters around the run
      (``None`` at the start or end of the text).
    - Follows the CommonMark rules: a run followed by a space cannot open.

    Example: ``commonmark_can_open_emphasis("*", " ", "x")`` is ``True``.
    """
    left_flanking, right_flanking = _cm_flanking(prev_ch, next_ch)
    if not left_flanking:
        return False

    if delim_char != "_":
        return True

    # Prevent right-flanking intraword underscores from opening emphasis.
    return not right_flanking or _cm_is_punctuation(prev_ch)


@lru_cache(maxsize=8192)
def commonmark_can_close_emphasis(delim_char, prev_ch, next_ch):
    """Return whether a ``*`` or ``_`` run can end emphasis.

    - ``prev_ch`` and ``next_ch`` are the characters around the run
      (``None`` at the start or end of the text).
    - Follows the CommonMark rules: a run after a space cannot close.

    Example: ``commonmark_can_close_emphasis("*", "x", " ")`` is ``True``.
    """
    left_flanking, right_flanking = _cm_flanking(prev_ch, next_ch)
    if not right_flanking:
        return False

    if delim_char != "_":
        return True

    # Prevent left-flanking intraword underscores from closing emphasis.
    return not left_flanking or _cm_is_punctuation(next_ch)


def commonmark_scan_delimiter_run(
    text, i, boundary_prev_ch=None, boundary_next_ch=None
):
    """Measure the ``*`` or ``_`` run at ``i``.

    - Returns ``(end, prev_ch, next_ch)``: the index after the run and
      the characters on either side (``None`` at an edge).
    - ``boundary_prev_ch`` and ``boundary_next_ch`` give the neighbours
      when ``text`` is only part of a longer message.

    Example: ``commonmark_scan_delimiter_run("**word", 0)`` returns
    ``(2, None, "w")``.
    """
    ch = text[i]
    n = len(text)
    j = i
    while j < n and text[j] == ch:
        j += 1
    prev_ch = text[i - 1] if i > 0 else boundary_prev_ch
    next_ch = text[j] if j < n else boundary_next_ch
    return j, prev_ch, next_ch


def commonmark_match_emphasis(delimiters):
    """Pair up opening and closing ``*`` and ``_`` runs.

    - ``delimiters`` comes from ``commonmark_emphasis_run()``.
    - Follows the CommonMark pairing rules.
    - Adds ``("open" | "close", is_strong)`` entries to each run's
      ``"events"`` list. Returns the same list.

    Example: for ``"*text*"`` the first run gets ``[("open", False)]``
    and the second gets ``[("close", False)]``.
    """
    total = len(delimiters)

    # Link surviving markup positions in both directions. Matching can then
    # skip removed entries instead of repeatedly walking over them.
    prev_active = list(range(-1, total - 1))
    next_active = list(range(1, total + 1))
    # Use a mutable cell because removing the first entry changes the head.
    head = [0 if total else total]

    def _unlink(index):
        # Remove one entry by linking its neighbors directly together.
        before = prev_active[index]
        after = next_active[index]
        if before == -1:
            head[0] = after
        else:
            next_active[before] = after
        if after != total:
            prev_active[after] = before

    # Remember failed searches so later closers skip known-impossible ranges.
    search_bound = {}

    closer_index = head[0]
    while closer_index < total:
        closer = delimiters[closer_index]
        if not closer["can_close"]:
            closer_index = next_active[closer_index]
            continue

        bucket = (closer["char"], closer["can_open"], closer["origdelims"] % 3)
        bound = search_bound.get(bucket, -1)

        opener_index = prev_active[closer_index]
        found = -1
        while opener_index > bound:
            opener = delimiters[opener_index]
            if opener["char"] == closer["char"] and opener["can_open"]:
                # Apply the multiple-of-three ambiguity rule.
                ambiguous = (
                    (closer["can_open"] or opener["can_close"])
                    and closer["origdelims"] % 3 != 0
                    and (opener["origdelims"] + closer["origdelims"]) % 3 == 0
                )
                if not ambiguous:
                    found = opener_index
                    break
            opener_index = prev_active[opener_index]

        if found == -1:
            # Cache the failed range for later closers in this bucket.
            search_bound[bucket] = closer_index - 1
            if not closer["can_open"]:
                # This run cannot participate in a later match.
                next_pos = next_active[closer_index]
                _unlink(closer_index)
                closer_index = next_pos
            else:
                closer_index = next_active[closer_index]
            continue

        opener = delimiters[found]
        # Strong emphasis (2 delimiters) is preferred whenever both
        # sides have enough width left for it.
        use_delims = (
            2 if closer["numdelims"] >= 2 and opener["numdelims"] >= 2 else 1
        )

        opener["numdelims"] -= use_delims
        closer["numdelims"] -= use_delims
        opener["events"].append(("open", use_delims == 2))
        closer["events"].append(("close", use_delims == 2))

        # Markup inside this match cannot pair with text outside it. Link the
        # opener and closer directly so the enclosed entries are skipped.
        if found + 1 != closer_index:
            next_active[found] = closer_index
            prev_active[closer_index] = found

        if opener["numdelims"] == 0:
            _unlink(found)
        if closer["numdelims"] == 0:
            next_pos = next_active[closer_index]
            _unlink(closer_index)
            closer_index = next_pos
        # Retry a partially consumed closer on the next pass.

    # Anything still reachable was not fully consumed by a match.
    still_active = [False] * total
    pos = head[0]
    while pos < total:
        still_active[pos] = True
        pos = next_active[pos]
    for index, descriptor in enumerate(delimiters):
        descriptor["extendable"] = still_active[index]

    return delimiters
