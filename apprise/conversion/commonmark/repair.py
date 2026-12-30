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

# Fix one piece of a split CommonMark message so it displays correctly.

import re

from ...utils.format import MARKDOWN_BLANK_LINE_RE, markdown_address_end
from .emphasis import (
    commonmark_can_close_emphasis,
    commonmark_can_open_emphasis,
    commonmark_match_emphasis,
    commonmark_render_emphasis_events,
    commonmark_scan_delimiter_run,
)
from .inline import (
    _commonmark_escape_literal,
    _commonmark_link_rest,
    commonmark_find_backtick_run,
    commonmark_index_backtick_runs,
    commonmark_scan_autolink_dest,
    commonmark_scan_paren_dest,
)

# What may come before a bullet on its line: indentation, quote markers and
# the markers of outer lists.
_BULLET_PREFIX_RE = re.compile(
    r"(?:[ \t>]|[-+*](?=[ \t])|[0-9]{1,9}[.)](?=[ \t]))*"
)

# The longest marker is nine digits, a "." or ")", and a space or a tab. This
# is how far past a cut to read, in case the cut falls inside one.
_BULLET_MARKER_MAX = 11

# A line break, then the start of a line that ends the paragraph before it.
# Quote markers may come first. The match ends just before the last character
# of what makes it so, which is one of:
#  - the line break that finishes a blank line
#  - the marker of a list item, such as "-", "+" or "2."
#  - the last "#" of a heading
# A "*" list item is left out, as it is told apart from emphasis elsewhere.
_NEW_BLOCK_RE = re.compile(
    r"(?:\r\n|\r(?!\n)|\n)[ \t>]*(?:"
    r"(?=[\r\n]|[-+][ \t])"
    r"|[0-9]{1,9}(?=[.)][ \t])"
    r"|\#{0,5}(?=\#[ \t\r\n])"
    r")"
)


def _commonmark_paragraph_end(text, pos, start, end):
    """Return where the paragraph at ``pos`` ends, or ``end`` if it goes on.

    - A blank line, a list item or a heading ends a paragraph, and emphasis
      cannot carry on past it.
    - ``start`` and ``end`` limit how much of ``text`` is read.

    Example: ``_commonmark_paragraph_end("ab\\n\\ncd", 1, 0, 6)`` returns
    ``3``.
    """
    # The cut may fall partway through what ends the paragraph, so begin with
    # the line break before it
    newline = max(text.rfind("\n", start, pos), text.rfind("\r", start, pos))
    if newline != -1:
        match = _NEW_BLOCK_RE.match(text, newline, end)
        if match and match.end() >= pos:
            return match.end()

    # Otherwise look at the lines that follow
    match = _NEW_BLOCK_RE.search(text, pos, end)
    return match.end() if match else end


def commonmark_bullet_start(text, pos, start=0, bullet_start=0):
    """Say where a bullet may begin in the piece of ``text`` cut at ``pos``.

    - Pass the result to ``commonmark_repair_chunk()``, since a piece does
      not show what came before it on its line. It is one of:

      - ``0``: only indentation, quote markers and the markers of outer
        lists came first, so a bullet may begin right away.
      - ``1``: the same, but the cut split a list number from its ``.`` or
        ``)``. That character is stepped over.
      - ``None``: ordinary text came first, so there is no bullet before the
        next line.

    - ``start`` is where the piece before this one began, and
      ``bullet_start`` is the result for that piece. Nothing before it is
      read again, which keeps very long lines quick.

    Example: for ``"12. * item"`` this is ``1`` at ``2``, ``0`` at ``4`` and
    ``None`` at ``6``.
    """
    if pos == start:
        # Nothing was read since the last cut
        return bullet_start

    # Find where the line holding this position begins
    newline = max(text.rfind("\n", start, pos), text.rfind("\r", start, pos))
    if newline != -1:
        first = newline + 1
    elif bullet_start is None:
        # Still on a line that began with ordinary text
        return None
    else:
        first = start + bullet_start

    # Read a little further, so a marker the cut falls inside is seen whole
    match = _BULLET_PREFIX_RE.match(text, first, pos + _BULLET_MARKER_MAX)
    if match.end() < pos:
        return None

    # A digit here belongs to a list number, which may end just past the cut
    after_number = (
        first < pos
        and text[pos - 1] in "0123456789"
        and text[pos] in (".", ")")
    )
    return 1 if after_number else 0


class _CmBulletFinder:
    """Tell bullets from emphasis while reading ``text`` from left to right.

    The repair and the checks of the text that follows a cut share this, so
    they always agree on what is a bullet.
    """

    __slots__ = ("_newline_pos", "_prefix_pos", "_text")

    def __init__(self, text, bullet_start):
        self._text = text
        # How much of the current line could still lead up to a bullet. Text
        # that begins partway through a line has none before its next line.
        self._prefix_pos = len(text) if bullet_start is None else bullet_start
        # Where to look for the next line
        self._newline_pos = 0

    def found(self, i, next_ch):
        """Return whether the lone ``*`` at ``i`` is a bullet.

        ``next_ch`` is the character after it, or ``None`` at the end.
        """
        # A space, a tab or the end of the line must follow a bullet. Other
        # kinds of whitespace do not make one.
        if next_ch is not None and next_ch not in " \t\r\n":
            return False

        # Move to the current line if a new one has begun
        newline = max(
            self._text.rfind("\n", self._newline_pos, i),
            self._text.rfind("\r", self._newline_pos, i),
        )
        self._newline_pos = i
        if newline != -1:
            self._prefix_pos = newline + 1

        # Continue from the last position so nothing is read twice
        if self._prefix_pos <= i:
            self._prefix_pos = _BULLET_PREFIX_RE.match(
                self._text, self._prefix_pos, i
            ).end()

        # Only indentation or other markers may come first
        return self._prefix_pos == i


def _commonmark_carried_end(text, pending):
    """Return how much of ``text`` belongs to what the last cut divided.

    That may be code, a link, an autolink or an escaped character. Any markup
    in it is plain text. All of ``text`` belongs to it if it does not end.
    """
    if pending.get("in_code"):
        width = pending["in_code"]
        closers = commonmark_index_backtick_runs(text).get(width)
        return closers[0] + width if closers else len(text)

    if "in_link_dest" in pending or "in_title" in pending:
        return _commonmark_link_rest(text, 0, dict(pending))

    if pending.get("in_autolink"):
        return text.find(">") + 1 or len(text)

    return 1 if pending.get("in_escape") else 0


def _commonmark_link_end(text, i, n):
    """Return where the link address opened at ``i`` closes, or -1.

    A plain address that nests too deeply to have its title checked still
    counts when it is complete.
    """
    link_end = markdown_address_end(text, i, n)
    if link_end != -1:
        return link_end

    close = commonmark_scan_paren_dest(text, i, n)
    return -1 if close is None else close


def commonmark_lookahead_closer_widths(
    next_chunk,
    boundary_prev_ch=None,
    boundary_next_ch=None,
    bullet_start=None,
    start=0,
):
    """Find which emphasis runs could be closed by text that follows.

    - ``next_chunk`` is the start of the next piece of the message.
    - Returns ``{char: width}`` for each ``*`` or ``_`` closer found.
    - Markers inside code or links do not count.
    - A ``*`` list item begins a new block of text, so nothing from its
      bullet onwards counts either. The caller leaves out the text after any
      other new block.
    - ``bullet_start`` says where a bullet may begin on the first line (see
      ``commonmark_bullet_start()``).
    - ``start`` is where to begin, when the first part belongs to code or a
      link that was cut.

    Examples:

    - ``commonmark_lookahead_closer_widths("tail** end")`` returns
      ``{"*": 2}``.
    - ``commonmark_lookahead_closer_widths("`**` x")`` returns ``{}``.
    """
    if not next_chunk:
        return {}

    # Scan once for all pending openers.
    widths = {}
    i = start
    n = len(next_chunk)
    # Index backticks so ``*`` and ``_`` inside code are not treated as markup.
    backtick_runs = commonmark_index_backtick_runs(next_chunk)
    # Tells a bullet from a closing marker
    bullets = _CmBulletFinder(next_chunk, bullet_start)
    while i < n:
        ch = next_chunk[i]
        # Skip escape pairs -- an escaped delimiter can never close a span.
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "`":
            j = i
            while j < n and next_chunk[j] == ch:
                j += 1
            run = j - i
            close = commonmark_find_backtick_run(backtick_runs, j, run)
            if close is not None:
                # Complete code span -- its contents are not delimiters.
                i = close + run
                continue
            # Ignore the rest because it is still part of the unfinished code.
            break
        if ch == "]" and next_chunk.startswith("(", i + 1):
            link_end = _commonmark_link_end(next_chunk, i + 1, n)
            if link_end != -1:
                # Skip this URL and its title so markup in them stays text.
                i = link_end + 1
                continue

            # Ignore the rest because it is still part of the unfinished URL.
            break
        if ch == "<":
            close, still_valid = commonmark_scan_autolink_dest(
                next_chunk, i, n
            )
            if close is not None:
                # Skip this autolink; its markup-like characters are text.
                i = close + 1
                continue
            if still_valid:
                # Same reasoning as an unterminated code span above.
                break
            # Not an autolink -- fall through and scan it as ordinary text.
        if ch in "*_":
            j, prev_ch, next_ch = commonmark_scan_delimiter_run(
                next_chunk,
                i,
                boundary_prev_ch=boundary_prev_ch,
                boundary_next_ch=boundary_next_ch,
            )
            run = j - i
            if ch == "*" and run == 1 and bullets.found(i, next_ch):
                if next_ch in (" ", "\t"):
                    # Emphasis cannot carry on into a list item
                    break
                # An empty bullet leaves the text around it as it was
                i = j
                continue
            if commonmark_can_close_emphasis(ch, prev_ch, next_ch):
                width = min(run, 3)
                if width > widths.get(ch, 0):
                    widths[ch] = width
            i = j
            continue
        i += 1

    return widths


def commonmark_repair_chunk(
    text,
    pending,
    next_chunk=None,
    next_chunk_boundary_ch=None,
    record_atoms=None,
    bullet_start=0,
):
    """Fix one piece of a split Markdown message so it displays correctly.

    - When a long message is split, bold or italic text can be cut in
      half. This closes it at the end of the piece.
    - ``pending`` tracks styles still open from earlier pieces. Start
      with ``{}`` and pass the returned state to the next call.
    - ``next_chunk`` is the text that comes next, used to check that a
      style really does close later.
    - ``bullet_start`` says where a bullet may begin when ``text`` starts
      partway through a line, so a ``*`` there is not mistaken for one. Use
      ``commonmark_bullet_start()`` to work it out.
    - Returns ``(fixed_text, pending)``.

    Example: ``commonmark_repair_chunk("**hello", {}, " world**")``
    returns ``("**hello**", {"**": 1})``.

    ``record_atoms`` (optional) is a list that collects
    ``(start, end, kind, payload)`` entries. Each ``kind`` is one of:

    - ``"plain"``: ordinary text, safe to cut anywhere.
    - ``"literal"``: one escape, code span, or link that must stay whole.
    - ``"block"``: where a list item, a heading or a blank line ends the
      text before it. Emphasis cannot carry on past it.
    - ``"delimiter"``: a ``*`` or ``_`` run.
    - ``"consumed"``: markup already closed by an earlier piece.
    - ``"resume"``: text plus the updated ``pending`` state.
    """

    def _record(start, end, kind, payload):
        """Record one parsed section when the caller requests reusable data."""
        if record_atoms is not None:
            record_atoms.append((start, end, kind, payload))

    # Collect fragments for one final join.
    out = []
    # Collect source-ordered delimiter runs for one matching pass.
    delimiters = []
    # Preserve the caller's state dictionary.
    pending = dict(pending)

    # Track possible link-label openings in this chunk.
    link_stack = []
    # Track labels so delayed records can be restored to source order.
    had_link_label = False

    # Initialize the single-pass scanner.
    i = 0
    n = len(text)
    # Index backtick runs for efficient matching.
    backtick_runs = commonmark_index_backtick_runs(text)

    # Resume code, links, or escapes started in the previous chunk.
    # Keep these fragments together and save the resulting state so a later
    # prefix query can replay this section without rebuilding it.
    _resume_start = len(out)
    in_code_width = pending.pop("in_code", None)
    if in_code_width:
        # Search this chunk for the carried code span's closing fence.
        # The code may have begun on an earlier line, so an escaped run is
        # left as part of it.
        closers = backtick_runs.get(in_code_width)
        close = closers[0] if closers else None
        if close is not None:
            # Carried content plus the leftover fence are plain text now.
            out.append(_commonmark_escape_literal(text[:close]))
            i = close + in_code_width
        else:
            # Still doesn't close in this chunk either; carry it onward.
            out.append(_commonmark_escape_literal(text))
            pending["in_code"] = in_code_width
            i = n
        _record(
            0,
            i,
            "resume",
            {"text": "".join(out[_resume_start:]), "pending": dict(pending)},
        )

    elif "in_link_dest" in pending or "in_title" in pending:
        # Keep the rest of a link that was cut as plain text.
        i = _commonmark_link_rest(text, 0, pending)
        out.append(_commonmark_escape_literal(text[:i]))
        _record(
            0,
            i,
            "resume",
            {"text": "".join(out[_resume_start:]), "pending": dict(pending)},
        )

    elif pending.pop("in_autolink", False):
        # Complete a still-forming autolink split from the previous chunk.
        close = text.find(">") if text else -1
        if close != -1:
            # Escape the remaining destination and its closing marker.
            out.append(_commonmark_escape_literal(text[:close]))
            out.append("\\>")
            i = close + 1
        else:
            # Still doesn't close in this chunk either; carry it onward.
            out.append(_commonmark_escape_literal(text))
            pending["in_autolink"] = True
            i = n
        _record(
            0,
            i,
            "resume",
            {"text": "".join(out[_resume_start:]), "pending": dict(pending)},
        )

    elif pending.pop("in_escape", False):
        # The prior backslash already escapes this chunk's first character.
        if text:
            out.append(text[0])
            i = 1
            _record(
                0,
                i,
                "resume",
                {
                    "text": "".join(out[_resume_start:]),
                    "pending": dict(pending),
                },
            )
        else:
            # Still nothing to consume; keep waiting for a real chunk.
            pending["in_escape"] = True

    # Tells a bullet from emphasis
    bullets = _CmBulletFinder(text, bullet_start)
    # Where each new block of text begins, with the next one last. Include the
    # character after the cut, since a marker needs a space after it.
    new_blocks = [
        match.end()
        for match in _NEW_BLOCK_RE.finditer(text + (next_chunk or "")[:1])
        if match.end() < n
    ][::-1]
    # How many delimiter runs came before the latest new block
    block_start = 0

    # Scan the remainder of this chunk.
    while i < n:
        # Remember where this parsed section begins so it can be reused later.
        start = i
        ch = text[i]

        # Pass over any new block that was inside code or a link read above
        while new_blocks and new_blocks[-1] < i:
            new_blocks.pop()

        # Preserve escapes already present in the CommonMark source.
        if ch == "\\":
            if i + 1 < n:
                out.append(text[i : i + 2])
                i += 2
                _record(start, i, "literal", out[-1])
                continue
            # Carry a trailing backslash's escape state into the next chunk.
            out.append(ch)
            pending["in_escape"] = True
            i = n
            # Save the state because this escape continues in the next chunk.
            _record(
                start, i, "resume", {"text": out[-1], "pending": dict(pending)}
            )
            continue

        # Preserve complete code spans or carry split spans forward.
        if ch == "`":
            j = i
            # Measure the opening backtick run.
            while j < n and text[j] == "`":
                j += 1
            run = j - i
            # Look for the matching close run in the pre-built index.
            close = commonmark_find_backtick_run(backtick_runs, j, run)
            if close is not None:
                # Complete span in this chunk: copy verbatim.
                out.append(text[i : close + run])
                i = close + run
                _record(start, i, "literal", out[-1])
                continue

            # Drop a split fence and carry its width. Some targets decode
            # escapes before rendering, so escaping the fence is unsafe.
            pending["in_code"] = run
            out.append(_commonmark_escape_literal(text[j:]))
            i = n
            # Save the new state because this code span continues later.
            _record(
                start, i, "resume", {"text": out[-1], "pending": dict(pending)}
            )
            continue

        # Preserve a complete standalone autolink or carry a split one
        # forward. Its interior must never be scanned for emphasis
        # delimiters -- a "*" or "_" inside a URL is literal, not markup.
        if ch == "<":
            close, still_valid = commonmark_scan_autolink_dest(text, i, n)
            if close is not None:
                # Complete autolink in this chunk: copy verbatim.
                out.append(text[i : close + 1])
                i = close + 1
                _record(start, i, "literal", out[-1])
                continue
            if still_valid:
                # Carry the still-forming autolink onward, rendered as
                # escaped literal text in the meantime.
                out.append(_commonmark_escape_literal(text[i:]))
                pending["in_autolink"] = True
                i = n
                # This sets pending too -- same reasoning as above.
                _record(
                    start,
                    i,
                    "resume",
                    {"text": out[-1], "pending": dict(pending)},
                )
                continue
            # Not an autolink -- fall through and preserve it literally.

        # Classify delimiters from source text, not unresolved placeholders.
        if ch in "*_":
            j, prev_ch, next_ch = commonmark_scan_delimiter_run(
                text,
                i,
                boundary_next_ch=(next_chunk[0] if next_chunk else None),
            )
            run = j - i

            if ch == "*" and run == 1 and bullets.found(i, next_ch):
                # This is a bullet and not emphasis, so leave it as it is
                out.append(ch)
                i = j
                if next_ch in (" ", "\t"):
                    # Emphasis cannot carry on into a list item
                    block_start = len(delimiters)
                    _record(start, i, "block", ch)
                else:
                    # An empty bullet leaves the text around it as it was
                    _record(start, i, "literal", ch)
                continue

            # Consume closers already rendered in the previous chunk.
            # Save consumed markers so reused scans update state too.
            consumed_markers = []
            while run > 0:
                marker = ch * 2 if run >= 2 else ch
                if pending.get(marker, 0) > 0:
                    pending[marker] -= 1
                    run -= len(marker)
                    consumed_markers.append(marker)
                else:
                    break

            # The characters on either side decide what this run can do
            can_open = commonmark_can_open_emphasis(ch, prev_ch, next_ch)
            can_close = commonmark_can_close_emphasis(ch, prev_ch, next_ch)

            if not (can_open or can_close or consumed_markers):
                # This run can never be emphasis, so it is escaped right away
                # instead of being looked at again for every cut tried.
                out.append(f"\\{ch}" * run)
                _record(start, j, "literal", out[-1])

            elif run > 0:
                # Record remaining width for the chunk-wide matching pass.
                descriptor = {
                    "char": ch,
                    "numdelims": run,
                    "origdelims": run,
                    "can_open": can_open,
                    "can_close": can_close,
                    "events": [],
                    # Where its markers go once the matching is done
                    "position": len(out),
                }
                delimiters.append(descriptor)
                out.append("")
                # Save a description before matching changes the live copy.
                # Each reused prefix must begin with the same original values.
                _record(
                    start,
                    j,
                    "delimiter",
                    {
                        "char": descriptor["char"],
                        "numdelims": descriptor["numdelims"],
                        "origdelims": descriptor["origdelims"],
                        "can_open": descriptor["can_open"],
                        "can_close": descriptor["can_close"],
                        "events": [],
                        "consumed_markers": consumed_markers,
                    },
                )
            else:
                # The previous chunk consumed this run. Record that state
                # change even though this section produces no output.
                _record(
                    start,
                    j,
                    "consumed",
                    {"consumed_markers": consumed_markers},
                )

            i = j
            continue

        # Track link labels for carry-over across chunk boundaries.
        if ch == "[":
            # Keep output and source positions until the link completes.
            link_stack.append((len(out), i))
            out.append(ch)
            i += 1
            # Add the label record after its outcome is known.
            had_link_label = True
            continue

        if ch == "]" and link_stack:
            # This ends the innermost label, so its "[" is now settled
            open_index, open_start = link_stack.pop()
            _record(open_start, open_start + 1, "literal", out[open_index])

            link_end = (
                _commonmark_link_end(text, i + 1, n)
                if text.startswith("(", i + 1)
                else -1
            )
            if link_end != -1:
                # Copy the end of a complete link, with any title it has.
                out.append(text[i : link_end + 1])
                i = link_end + 1
                _record(start, i, "literal", out[-1])
                continue

        # The "](<" may be cut in two as well
        opening = text[i : i + 3] if ch == "]" else ""
        if opening and i + 3 > n:
            opening += (next_chunk or "")[: i + 3 - n]

        if opening == "](<":
            # This "](<" does not end a complete link.
            # Keep an incomplete link as escaped literal text.
            # The shared scanner stops at a real ``[``, so reaching this point
            # without a label is safe to record as literal or continued text.
            pending["in_link_dest"] = True
            i = _commonmark_link_rest(text, min(start + 3, n), pending)
            out.append(
                _commonmark_escape_literal(
                    text[start : start + 2] + text[start + 3 : i]
                )
            )
            if "in_link_dest" in pending or "in_title" in pending:
                # The next chunk carries on from here
                _record(
                    start,
                    i,
                    "resume",
                    {"text": out[-1], "pending": dict(pending)},
                )
            elif text[i - 1] in "\r\n":
                # It ended at a blank line, which emphasis cannot carry past
                block_start = len(delimiters)
                _record(start, i, "block", out[-1])
            else:
                _record(start, i, "literal", out[-1])
            continue

        if text.startswith("](", i):
            # A bare "](" that does not end a complete link either (the
            # angle-bracket form above already handled "](<").
            close = commonmark_scan_paren_dest(text, i + 1, n)

            if close is not None:
                # Without a matching ``[``, escape this URL as literal text so
                # any ``*`` or ``_`` inside it cannot become markup.
                _dest_start = len(out)
                out.append("\\]\\(")
                out.append(_commonmark_escape_literal(text[i + 2 : close]))
                out.append("\\)")
                i = close + 1
                _record(start, i, "literal", "".join(out[_dest_start:]))
                continue

            # Leave the unfinished URL untouched and do not inspect its markup.
            # Only angle-style URLs carry state because Apprise creates them.
            # A link cannot carry on past the end of its paragraph.
            i = new_blocks[-1] if new_blocks else n
            out.append(text[start:i])
            # No cross-chunk state changed, so record this as literal text.
            _record(start, i, "literal", out[-1])
            continue

        if new_blocks and new_blocks[-1] == i:
            # Emphasis cannot carry on past this point
            block_start = len(delimiters)
            out.append(ch)
            i += 1
            _record(start, i, "block", ch)
            continue

        # Ordinary text goes no further than the next new block
        plain_end = new_blocks[-1] if new_blocks else n

        # Group ordinary characters to reduce repeated append calls.
        # An unhandled markup-like character stands alone so the
        # following character is checked normally on the next pass.
        if ch in "\\`<*_[]":
            i += 1
        else:
            while i < plain_end and text[i] not in "\\`<*_[]":
                i += 1
        out.append(text[start:i])
        # Plain text can be safely shortened when rebuilding a smaller prefix.
        _record(start, i, "plain", out[-1])

    # Escape labels that did not complete within this chunk.
    for open_index, open_start in link_stack:
        out[open_index] = "\\" + out[open_index]
        _record(open_start, open_start + 1, "literal", out[open_index])

    if record_atoms is not None and had_link_label:
        # Restore source order after adding delayed label records.
        record_atoms.sort(key=lambda atom: atom[0])

    next_bullet_start = None
    if next_chunk:
        # Join both sides to see a marker or a blank line cut in two
        joined = text + next_chunk
        next_bullet_start = commonmark_bullet_start(joined, n, 0, bullet_start)

        # Only the rest of this paragraph can close emphasis
        paragraph_end = _commonmark_paragraph_end(joined, n, 0, len(joined))
        if paragraph_end < len(joined):
            next_chunk = joined[n:paragraph_end]
            next_chunk_boundary_ch = joined[paragraph_end]

    return _commonmark_resolve_emphasis(
        out,
        delimiters,
        text_len=n,
        last_char=(text[-1] if text else None),
        pending=pending,
        next_chunk=next_chunk,
        next_chunk_boundary_ch=next_chunk_boundary_ch,
        next_bullet_start=next_bullet_start,
        block_start=block_start,
    )


def _commonmark_resolve_emphasis(
    out,
    delimiters,
    text_len,
    last_char,
    pending,
    next_chunk,
    next_chunk_boundary_ch,
    closer_widths=None,
    next_bullet_start=None,
    block_start=0,
):
    """Resolve ``*`` and ``_`` runs and return ``(text, new_pending)``.

    ``text_len`` and ``last_char`` describe the requested prefix.
    ``closer_widths`` may supply precomputed closing-marker widths so the
    function does not need to scan ``next_chunk`` again. Otherwise
    ``next_bullet_start`` is the ``commonmark_bullet_start()`` of
    ``next_chunk``.
    ``block_start`` is how many runs came before the latest list item,
    heading or blank line. Those are not carried past the cut, as emphasis
    ends there.
    """
    # Resolve emphasis after every run in the chunk is known.
    commonmark_match_emphasis(delimiters)

    # Work on a copy so the caller's state is left as it was
    new_pending = dict(pending)

    if "in_link_dest" in new_pending or "in_title" in new_pending:
        # A link cannot go on past a blank line. Join both sides of the cut to
        # see one that was divided, or trimmed from between them.
        last = out[-1] if out else ""
        gap = last[len(last.rstrip(" \t\r\n")) :] + (next_chunk or "")
        gap += next_chunk_boundary_ch or ""
        if MARKDOWN_BLANK_LINE_RE.match(gap.lstrip(" \t")):
            for key in ("in_link_dest", "dest_gt", "in_title", "in_escape"):
                new_pending.pop(key, None)

    # Force eligible unmatched openers closed for this chunk and carry their
    # state forward. Runs already ruled out by CommonMark stay literal.

    # Treat a final single marker as literal and a final empty pair as noise.
    last_index = len(delimiters) - 1
    trailing_empty = (
        bool(delimiters) and delimiters[-1]["position"] == len(out) - 1
    )

    # Classify edge runs using the characters around the lookahead slice,
    # unless a caller already worked this out from a shared index.
    if closer_widths is None:
        # Pass over the rest of any code or link that was cut
        carried = (
            _commonmark_carried_end(next_chunk, new_pending)
            if next_chunk
            else 0
        )
        lookahead_closer_widths = commonmark_lookahead_closer_widths(
            next_chunk,
            boundary_prev_ch=last_char,
            boundary_next_ch=next_chunk_boundary_ch,
            bullet_start=next_bullet_start,
            start=carried,
        )
    else:
        lookahead_closer_widths = closer_widths

    # Track forced opens so the tail can close them in reverse order.
    forced_open_groups = []
    for index, descriptor in enumerate(delimiters):
        # Carry an opener only when lookahead contains a possible closer.
        available_width = lookahead_closer_widths.get(descriptor["char"], 0)
        if (
            index < block_start
            or not descriptor["can_open"]
            or not descriptor["extendable"]
            or descriptor["numdelims"] <= 0
            or not available_width
        ):
            continue

        # Drop empty trailing runs unless that would empty the whole chunk.
        whole_chunk_is_this_run = text_len == descriptor["origdelims"]
        if (
            trailing_empty
            and index == last_index
            and not whole_chunk_is_this_run
        ):
            # Drop leftover pairs and preserve at most one literal marker.
            descriptor["numdelims"] %= 2
            continue

        # Record at most one strong and one regular verified expectation.
        char = descriptor["char"]
        opened = []
        to_allocate = descriptor["numdelims"]
        if available_width >= 2 and to_allocate >= 2:
            opened.append(char * 2)
            to_allocate -= 2
        if available_width != 2 and to_allocate >= 1:
            opened.append(char)
            to_allocate -= 1

        # Escape unallocated width so dialect adapters keep it literal.
        excess = _commonmark_escape_literal(char * to_allocate)

        descriptor["numdelims"] = 0

        # Emit literal excess before the portion closed for this chunk.
        real_close_part, _ = commonmark_render_emphasis_events(
            descriptor["events"], (char * 2, char * 2), (char, char)
        )
        descriptor["_forced_text"] = real_close_part + excess + "".join(opened)

        for marker in opened:
            new_pending[marker] = new_pending.get(marker, 0) + 1

        forced_open_groups.append(opened)

    # Close forced-open runs from innermost to outermost.
    for opened in reversed(forced_open_groups):
        out.extend(opened)

    # Most runs share a few combinations of markers, so build each one once
    markers = {}

    # Put the markers of every run in the place kept for them
    for descriptor in delimiters:
        rendered = descriptor.get("_forced_text")
        if rendered is None:
            # Escape unmatched width that cannot become emphasis.
            char = descriptor["char"]
            rendered = f"\\{char}" * descriptor["numdelims"]
            if descriptor["events"]:
                key = (char, *descriptor["events"])
                if key not in markers:
                    markers[key] = commonmark_render_emphasis_events(
                        descriptor["events"],
                        (char * 2, char * 2),
                        (char, char),
                    )

                # Matched markers go on either side of what is left over
                close_part, open_part = markers[key]
                rendered = close_part + rendered + open_part

        out[descriptor["position"]] = rendered

    return "".join(out), new_pending
