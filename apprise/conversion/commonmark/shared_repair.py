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

# Shared repair scans the source once, then rebuilds many shorter prefixes from
# recorded sections. Links fall back to a direct repair because their meaning
# can change at each cut. Closing ``*`` and ``_`` runs use a shared lookup too.

from bisect import bisect_left, bisect_right

from .emphasis import (
    commonmark_can_close_emphasis,
    commonmark_pick_emphasis_sentinel,
    commonmark_scan_delimiter_run,
)
from .repair import (
    _NEW_BLOCK_RE,
    _CmBulletFinder,
    _commonmark_paragraph_end,
    _commonmark_resolve_emphasis,
    commonmark_bullet_start,
    commonmark_repair_chunk,
)


def _cm_build_range_max_table(values):
    """Precompute range maximums for quick repeated lookups.

    Each row covers larger power-of-two windows. ``_cm_range_max()`` combines
    two of those windows to find the largest value in any requested range.
    """
    n = len(values)
    table = [list(values)]
    width = 1
    while width * 2 <= n:
        prev_row = table[-1]
        table.append(
            [
                max(prev_row[k], prev_row[k + width])
                for k in range(n - width * 2 + 1)
            ]
        )
        width *= 2
    return table


def _cm_range_max(table, lo, hi):
    """Return ``max(values[lo:hi])`` using a table built by
    ``_cm_build_range_max_table()``. Requires ``hi > lo``.
    """
    length = hi - lo
    level = length.bit_length() - 1
    row = table[level]
    width = 1 << level
    # Cover the requested range from both ends; overlap does not affect max().
    return max(row[lo], row[hi - width])


class _CmCloserRunIndex:
    """Find the widest closing-marker run in a requested text range.

    ``commonmark_scan_closer_runs()`` builds one index for ``*`` and one for
    ``_`` so repeated prefix checks do not scan the same text again.
    """

    __slots__ = ("_blocks", "_ends", "_starts", "_table")

    def __init__(self, starts, ends, widths, blocks):
        # Runs arrive in source order, so no sorting is needed. Keep every run
        # for boundary checks; a zero width means it cannot close markup.
        self._starts = starts
        self._ends = ends
        self._table = _cm_build_range_max_table(widths)
        # Where each new block of text begins, in order. Emphasis cannot
        # carry on past one.
        self._blocks = blocks

    def widest_in_window(self, window_start, window_end):
        """Return the widest closing run visible in this range, up to 3.

        Partly visible runs are shortened to the visible width. Call
        ``straddles()`` first and use a direct scan when a boundary cuts a run.
        """
        # Stop at the first new block in the range
        block = bisect_left(self._blocks, window_start)
        if block < len(self._blocks):
            window_end = min(window_end, self._blocks[block])

        starts = self._starts
        ends = self._ends
        n = len(starts)
        if n == 0 or window_start >= window_end:
            return 0

        # The first table row stores usable widths; zero means ignore the run.
        run_widths = self._table[0]

        # At most one non-overlapping run can cross the window's left edge.
        idx = bisect_right(starts, window_start) - 1
        best = 0
        if idx >= 0 and ends[idx] > window_start:
            visible = min(ends[idx], window_end) - window_start
            best = min(visible, run_widths[idx])
            idx += 1
        else:
            idx += 1

        stop = bisect_left(starts, window_end)
        if stop > idx:
            # These runs are inside the window, so one lookup covers them.
            best = max(best, _cm_range_max(self._table, idx, stop))

        return best

    def straddles(self, position):
        """Return whether ``position`` falls inside a recorded marker run.

        A boundary inside a run changes which neighboring characters are
        visible, so callers must directly rescan that range for a safe result.
        """
        starts = self._starts
        idx = bisect_right(starts, position) - 1
        return idx >= 0 and starts[idx] < position < self._ends[idx]


def commonmark_scan_closer_runs(text, boundary_next_ch=None, bullet_start=0):
    """Index the ``*`` and ``_`` runs in ``text`` that could close emphasis.

    - Built once so the same text can be checked many times quickly.
    - Stops at the first escape, code span, or link, because those can
      change the meaning of text after them.
    - ``bullet_start`` says where a bullet may begin on the first line (see
      ``commonmark_bullet_start()``).
    - Returns ``(index_by_char, covered_end)``:

      - ``index_by_char`` has one index for ``*`` and one for ``_``.
      - ``covered_end`` is how far into ``text`` the index can be used.

    Example: ``commonmark_scan_closer_runs("a** b_ `c*`")`` gives a
    ``covered_end`` of ``7``, where the code span starts.
    """
    starts = {"*": [], "_": []}
    ends = {"*": [], "_": []}
    widths = {"*": [], "_": []}
    # Tells a bullet from a closing marker
    bullets = _CmBulletFinder(text, bullet_start)
    # Where each new block of text begins
    blocks = [match.end() for match in _NEW_BLOCK_RE.finditer(text)]

    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in "\\`<]":
            # Stop here because ranges beginning later may interpret this
            # escape, code span, or link differently.
            break
        if ch in "*_":
            j, prev_ch, next_ch = commonmark_scan_delimiter_run(
                text, i, boundary_next_ch=boundary_next_ch
            )
            is_bullet = ch == "*" and j - i == 1 and bullets.found(i, next_ch)
            if is_bullet and next_ch in (" ", "\t"):
                blocks.append(i)

            # Record every run so boundaries that split an unusable run are
            # detected too. Store zero when it cannot close markup.
            starts[ch].append(i)
            ends[ch].append(j)
            widths[ch].append(
                min(j - i, 3)
                if not is_bullet
                and commonmark_can_close_emphasis(ch, prev_ch, next_ch)
                else 0
            )
            i = j
            continue
        i += 1

    # Bullets were added after the others, so put them in order
    blocks.sort()

    index_by_char = {
        ch: _CmCloserRunIndex(starts[ch], ends[ch], widths[ch], blocks)
        for ch in ("*", "_")
    }
    return index_by_char, i


def commonmark_scan_repair_region(
    text, pending, lookahead_span, bullet_start=0
):
    """Scan text once and return ``(sections, covered_end, sentinel)``.

    - Does the same as ``commonmark_scan_repair_sections()``, which explains
      the arguments and the first two values.
    - ``sentinel`` is the marker from ``commonmark_pick_emphasis_sentinel()``.
      The repair does not need it, but existing callers expect three values.
    """
    atoms, covered_end = commonmark_scan_repair_sections(
        text, pending, lookahead_span, bullet_start
    )
    return (
        atoms,
        covered_end,
        commonmark_pick_emphasis_sentinel(text[:covered_end]),
    )


def commonmark_scan_repair_sections(
    text, pending, lookahead_span, bullet_start=0
):
    """Scan text once so many shorter cuts of it can be repaired quickly.

    - Used when searching for the longest piece that fits a length limit.
    - Pass the results to ``commonmark_materialize_repair()``, with the
      same ``pending`` and ``lookahead_span``.
    - ``bullet_start`` says where a bullet may begin when ``text`` starts
      partway through a line (see ``commonmark_repair_chunk()``).
    - Returns ``(recorded_sections, covered_end)``:

      - ``recorded_sections``: ``(start, end, kind, payload)`` entries
        (see ``commonmark_repair_chunk()``).
      - ``covered_end``: how far the sections can be reused.

    Example: ``"**hello world**"`` records a ``"delimiter"``, a
    ``"plain"`` section ``"hello world"``, and another ``"delimiter"``.
    """
    bracket_pos = text.find("[")
    covered_end = len(text) if bracket_pos == -1 else bracket_pos
    region = text[:covered_end]

    # Start lookahead at the reusable region's end, which may be shortened by a
    # link opening. Read it from the supplied text so it need not be predicted.
    lookahead_end = covered_end + lookahead_span
    lookahead = text[covered_end:lookahead_end]
    lookahead_boundary_ch = text[lookahead_end : lookahead_end + 1] or None

    atoms = []
    commonmark_repair_chunk(
        region,
        pending,
        next_chunk=(lookahead or None),
        next_chunk_boundary_ch=lookahead_boundary_ch,
        record_atoms=atoms,
        bullet_start=bullet_start,
    )

    # An unfinished ``<`` may become an autolink when more text is available.
    # Keep only the recorded sections before it, whose meaning cannot change.
    for atom_index, (atom_start, _end, kind, payload) in enumerate(atoms):
        if kind == "plain" and payload == "<":
            covered_end = atom_start
            atoms = atoms[:atom_index]
            break

    return atoms, covered_end


def commonmark_materialize_repair(
    body,
    offset,
    cut,
    pending,
    scan_atoms,
    covered_end,
    sentinel,
    lookahead_span,
    closer_index=None,
    closer_covered_end=None,
    bullet_start=0,
):
    """Repair the first ``cut`` characters of ``body`` from ``offset``,
    reusing a scan from ``commonmark_scan_repair_region()``.

    - Gives the same result as ``commonmark_repair_chunk()`` with
      ``next_chunk`` set to the next ``lookahead_span`` characters.
    - Pass the values from ``commonmark_scan_repair_region()`` with the
      same ``pending`` state and ``bullet_start``.
    - ``sentinel`` is not used and may be ``None``. It is accepted so that
      existing calls keep working.
    - ``closer_index`` and ``closer_covered_end`` (from
      ``commonmark_scan_closer_runs()``) are optional but save a rescan.

    Example: after scanning ``"**hello world**"``, a ``cut`` of ``7``
    returns ``("**hello**", {"**": 1})``.
    """

    def _fallback():
        """Repair directly when the shared scan cannot be reused."""
        abs_cut = offset + cut
        lookahead_end = abs_cut + lookahead_span
        lookahead = body[abs_cut:lookahead_end]
        boundary_next_ch = body[lookahead_end : lookahead_end + 1] or None
        return commonmark_repair_chunk(
            body[offset:abs_cut],
            pending,
            next_chunk=lookahead or None,
            next_chunk_boundary_ch=boundary_next_ch,
            bullet_start=bullet_start,
        )

    if cut <= 0:
        # Even empty input can update carried state, so use the normal repair.
        return _fallback()

    if cut > covered_end:
        # The shared scan stopped before this cut, usually at a link opening.
        return _fallback()

    # Recorded sections cover the reusable text in order with no gaps.
    ends = [atom[1] for atom in scan_atoms]
    split = bisect_left(ends, cut)

    tail_text = None
    if ends[split] == cut:
        # This recorded section ends at the cut, so include it in full.
        included = scan_atoms[: split + 1]
    else:
        # The cut lands inside this recorded section.
        atom_start, _atom_end, kind, payload = scan_atoms[split]
        if kind != "plain":
            # Escapes, code spans, links, and markup runs must remain whole.
            # Repair directly rather than guessing how part of one behaves.
            return _fallback()
        # A run of ordinary characters carries no escaping ambiguity, so
        # any prefix of it is trivially valid on its own.
        included = scan_atoms[:split]
        tail_text = payload[: cut - atom_start]

    # Rebuild the prefix from recorded sections. Use a private state copy so
    # each query replays carried-marker changes independently.
    out = []
    delimiters = []
    block_start = 0
    working_pending = dict(pending)
    for _start, _end, kind, payload in included:
        if kind == "resume":
            # Replace working state with the snapshot saved for this section.
            out.append(payload["text"])
            working_pending = dict(payload["pending"])
        elif kind == "delimiter":
            # Copy mutable markup data so independent queries cannot change it.
            delimiters.append(
                {
                    "char": payload["char"],
                    "numdelims": payload["numdelims"],
                    "origdelims": payload["origdelims"],
                    "can_open": payload["can_open"],
                    "can_close": payload["can_close"],
                    "events": [],
                    "position": len(out),
                }
            )
            out.append("")
            for marker in payload["consumed_markers"]:
                working_pending[marker] = working_pending.get(marker, 0) - 1
        elif kind == "block":
            # Runs before a new block are not carried onwards
            out.append(payload)
            block_start = len(delimiters)
        elif kind == "consumed":
            # This run produced no text, but its state change still applies.
            for marker in payload["consumed_markers"]:
                working_pending[marker] = working_pending.get(marker, 0) - 1
        else:
            out.append(payload)

    if tail_text is not None:
        out.append(tail_text)

    abs_cut = offset + cut
    lookahead_end = abs_cut + lookahead_span
    last_char = body[abs_cut - 1] if cut else None

    # Express this prefix's lookahead range relative to the shared scan.
    rel_start = cut
    # There is nothing to look at past the end of the message.
    rel_end = min(cut + lookahead_span, len(body) - offset)

    closer_widths = None
    if closer_index is not None and rel_end <= closer_covered_end:
        straddling = any(
            index.straddles(rel_start) or index.straddles(rel_end)
            for index in closer_index.values()
        )
        if not straddling:
            # A boundary inside a marker run requires the direct scan below.
            closer_widths = {}
            for ch, index in closer_index.items():
                width = index.widest_in_window(rel_start, rel_end)
                if width:
                    closer_widths[ch] = width

    if closer_widths is not None:
        return _commonmark_resolve_emphasis(
            out,
            delimiters,
            text_len=cut,
            last_char=last_char,
            pending=working_pending,
            next_chunk=None,
            next_chunk_boundary_ch=None,
            closer_widths=closer_widths,
            block_start=block_start,
        )

    # Only the rest of this paragraph can close emphasis
    lookahead_end = _commonmark_paragraph_end(
        body, abs_cut, offset, min(lookahead_end, len(body))
    )
    lookahead = body[abs_cut:lookahead_end]
    boundary_next_ch = body[lookahead_end : lookahead_end + 1] or None

    return _commonmark_resolve_emphasis(
        out,
        delimiters,
        text_len=cut,
        last_char=last_char,
        pending=working_pending,
        next_chunk=(lookahead or None),
        next_chunk_boundary_ch=boundary_next_ch,
        next_bullet_start=commonmark_bullet_start(
            body, abs_cut, offset, bullet_start
        ),
        block_start=block_start,
    )
