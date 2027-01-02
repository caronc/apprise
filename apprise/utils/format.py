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

from __future__ import annotations

from collections import deque
from collections.abc import Iterator
from html.entities import html5
import re
from typing import Callable, Optional

from apprise.common import NotifyFormat

# Characters we can apply a new line to if found
PUNCTUATION_CHARS = ".!?:;"
PUNCT_SPLIT_PATTERN = re.compile(
    f"[{re.escape(PUNCTUATION_CHARS)}][ \t\r\n\x0b\x0c]+"
)

# The longest an HTML entity can be, "&" and ";" included.  The longest
# named one is &CounterClockwiseContourIntegral;
HTML_ENTITY_MAXLEN = 1 + max(len(name) for name in html5)

# Characters that end a tag or open a quoted attribute value
HTML_TAG_STOP_RE = re.compile("[>\"']")

# What matters while looking for Markdown links: escaped characters,
# backticks that may start code, and the brackets of a label with the "!"
# of an image
MARKDOWN_LABEL_RE = re.compile(r"\\.|`+|!?\[|\]", re.DOTALL)

# The start of a link address, which may be written as <address>
MARKDOWN_ADDRESS_START_RE = re.compile(r"\s*(<(?:\\.|[^<>\\\n])*>)?")

# What matters inside a link address: escaped characters, parentheses and
# the space that ends it
MARKDOWN_ADDRESS_RE = re.compile(r"\\\S|[()\s]")

# The end of a link: an optional title, then the closing parenthesis
MARKDOWN_ADDRESS_END_RE = re.compile(
    r"(?:\s+(?:\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'"
    r"|\((?:\\.|[^()\\])*\)))?\s*\)",
    re.DOTALL,
)

# A blank line, which ends a paragraph
MARKDOWN_BLANK_LINE_RE = re.compile(r"(?:\r\n|\r(?!\n)|\n)[ \t]*[\r\n]")

# How deeply labels, and the parentheses in an address, may nest.  This keeps
# a message full of brackets from being slow to split.
MARKDOWN_MAX_DEPTH = 32

# A line break in HTML
HTML_BREAK_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)

# The spaces and tabs of plain text that was converted to HTML
HTML_SPACE_RE = re.compile("&(?:nbsp|emsp);")

# Everything that shows as blank at the start of an HTML message
# Tags may be written in any letter case, but entities may not
HTML_BLANK_RE = re.compile(r"(?:\s|&(?:nbsp|emsp);|(?i:<br\s*/?>))*")


def html_tag_end(text: str, start: int, end: Optional[int] = None) -> int:
    """Return where the tag opened at ``start`` ends, or -1 if unclosed.

    A ``>`` inside a quoted attribute value does not end the tag.
    """
    # Scan no further than the requested end
    end = len(text) if end is None else end
    idx = start + 1
    while True:
        # Jump to the next closing ">" or opening quote
        match = HTML_TAG_STOP_RE.search(text, idx, end)
        if not match:
            return -1

        idx = match.start()
        if text[idx] == ">":
            # The tag ends here
            return idx

        # Skip past the matching quote so a ">" inside it is ignored
        idx = text.find(text[idx], idx + 1, end)
        if idx == -1:
            # The quoted value never closes, so neither does the tag
            return -1

        idx += 1


def html_adjust(
    text: str,
    window_start: int,
    split_at: int,
) -> int:
    """Move a split before any HTML entity it would divide.

    For example, a split inside ``&nbsp;`` moves back to ``&`` so the next
    chunk receives the complete entity.
    """
    if split_at <= window_start or split_at > len(text):
        return split_at

    search_start = max(window_start, split_at - HTML_ENTITY_MAXLEN)
    search_end = split_at

    amp_index = text.rfind("&", search_start, search_end)
    if amp_index == -1:
        return split_at

    forward_end = min(len(text), split_at + HTML_ENTITY_MAXLEN)
    semi_index = text.find(";", amp_index, forward_end)

    if (
        semi_index != -1
        and amp_index > window_start
        and amp_index < split_at <= semi_index
    ):
        return amp_index

    return split_at


def html_tag_adjust(
    text: str,
    window_start: int,
    split_at: int,
    window_end: Optional[int] = None,
) -> int:
    """Move a split out of an HTML tag.

    A tag may contain spaces, so a soft split can land inside it:
      - Move before ``<`` so the tag goes to the next chunk.
      - If the tag opens the chunk, move after ``>`` when it still fits.

    Returns the adjusted split, or the original one when neither fits.
    """
    if split_at <= window_start or split_at > len(text):
        return split_at

    # Walk the tags before the split to find one the split lands inside.
    # Scanning forward keeps a "<" or ">" inside quotes from misleading us.
    lt_index = text.find("<", window_start, split_at)
    while lt_index != -1:
        # Find where this tag ends, honouring quoted attribute values
        gt_index = html_tag_end(text, lt_index, window_end)
        if gt_index == -1 or gt_index >= split_at:
            # The split is inside this tag
            break

        # This tag ended before the split; check the next one
        lt_index = text.find("<", gt_index + 1, split_at)

    if lt_index == -1:
        # No tag opener; nothing to protect
        return split_at

    if lt_index > window_start:
        # The split is inside the tag; keep the tag whole
        return lt_index

    # The tag opens the chunk, so try to end the chunk right after it
    return gt_index + 1 if gt_index != -1 else split_at


def markdown_address_end(text: str, start: int, end: int) -> int:
    """Return where the link address opened at ``start`` closes, or -1.

    ``start`` is the opening parenthesis and must come before ``end``. A
    blank line ends the paragraph, so a link never holds one.
    """
    # Step over the opening parenthesis and an <address> if there is one
    opening = MARKDOWN_ADDRESS_START_RE.match(text, start + 1, end)
    idx = opening.end()
    if not opening[1]:
        if text.startswith("<", idx, end):
            # An <address> that was never finished is not a link
            return -1

        # Parentheses may be part of the address, so count the open ones
        depth = 0
        for match in MARKDOWN_ADDRESS_RE.finditer(text, idx, end):
            if match[0] == "(":
                depth += 1
                if depth > MARKDOWN_MAX_DEPTH:
                    # Too deep to be a real address
                    return -1

            elif match[0] == ")":
                if not depth:
                    # This closes the link
                    idx = match.start()
                    break

                depth -= 1

            elif match[0].isspace():
                # The address ends here; only a title may follow
                idx = match.start()
                break

        else:
            # The address never ends
            return -1

        if depth:
            # A parenthesis was left open
            return -1

    # Step over the title to reach the closing parenthesis
    closing = MARKDOWN_ADDRESS_END_RE.match(text, idx, end)
    if not closing or MARKDOWN_BLANK_LINE_RE.search(
        text, start, closing.end()
    ):
        return -1

    return closing.end() - 1


def markdown_link_adjust(
    text: str,
    window_start: int,
    split_at: int,
    end: int,
    new_split: Callable[[int, int], int],
) -> int:
    """Return a split that keeps the link at ``split_at`` whole, or -1.

    ``new_split`` is given the start and end of a link. It returns where to
    split instead, or -1 when that link can not be kept whole.
    """
    if text.find("](", window_start, end) == -1:
        # There are no links, so there is nothing to work out
        return -1

    ticks: dict = {}
    paragraphs: Iterator[tuple[int, int]] = iter(())
    if text.find("`", window_start, end) != -1:
        # Imported here because the conversion code also uses this file
        from ..conversion.commonmark.blocks import _commonmark_paragraphs
        from ..conversion.commonmark.inline import (
            commonmark_find_backtick_run,
            commonmark_index_backtick_runs,
        )

        # Brackets inside `code` are plain text.  Code never goes past the
        # end of its paragraph.
        window = text[window_start:end]
        ticks = commonmark_index_backtick_runs(window)
        paragraphs = _commonmark_paragraphs(window, skip_blocks=False)

    # Where the paragraph being read ends
    paragraph_end = window_start

    # Where each label that is still open starts.  The oldest is forgotten
    # when there are too many.
    labels: deque[int] = deque(maxlen=MARKDOWN_MAX_DEPTH)
    found = -1
    idx = window_start
    while True:
        match = MARKDOWN_LABEL_RE.search(text, idx, end)
        if not match or (match.start() >= split_at and not labels):
            # Nothing is left that the split could cut.
            return found

        idx = match.end()
        if match[0][0] == "`":
            # Move on to the paragraph these backticks are in.  There always
            # is one, as only blank lines are left out.
            while paragraph_end <= match.start():
                paragraph_end = window_start + next(paragraphs)[1]

            # Step over the code, or only the backticks if it never ends.
            # Those in an address were passed already, so they are not used.
            width = len(match[0])
            close = commonmark_find_backtick_run(
                ticks, idx - window_start, width
            )
            if close is not None and window_start + close < paragraph_end:
                idx = window_start + close + width

        elif match[0] in ("[", "!["):
            # Keep an image's "!" together with its label.
            labels.append(match.start())

        elif match[0] == "]" and labels:
            start = labels.pop()
            if not text.startswith("(", idx, end):
                # Only text in brackets; a link has its address right here
                continue

            link_end = markdown_address_end(text, idx, end)
            if link_end == -1:
                continue

            idx = link_end + 1

            # A split at the closing parenthesis leaves it in the next chunk.
            # A blank line in the label means that this is not a link.
            if (
                start < split_at <= link_end
                and not MARKDOWN_BLANK_LINE_RE.search(text, start, link_end)
            ):
                # An image may sit inside a link, so the outer one is used
                # when both can be kept whole.
                adjusted = new_split(start, link_end)
                if adjusted != -1:
                    found = adjusted


def markdown_adjust(
    text: str,
    window_start: int,
    split_at: int,
    limit: Optional[int] = None,
    in_bytes: bool = False,
    next_limit: Optional[int] = None,
) -> int:
    """Move a split when it cuts a Markdown or Chat link.

    Protected forms are ``[label](url)``, ``![alt](url)``, and
    ``<url|label>``. The scan looks at the current chunk and at most one
    more past the split, keeping adjustment work linear.

    - ``limit`` is the room in this chunk, and ``next_limit`` in the next
      one if it differs. A link too long for them is cut either way.
    - Without a ``limit``, the distance to the split is used and the length
      of the link is not checked.

    Returns the original split or the construct's opening position. A
    construct that opens the chunk ends it instead.
    """
    if split_at <= window_start or split_at > len(text):
        return split_at

    # Search the entire current chunk for a construct opener.
    search_start = window_start

    # Cap the forward scan to one window to avoid quadratic work.  A link
    # that ends any later is too long for one chunk anyway.
    next_limit = next_limit or limit
    forward_end = min(
        len(text),
        split_at + (next_limit or split_at - window_start + 1),
    )

    # Find the first character of this chunk that is not blank.
    chunk = text[window_start:split_at]
    visible = split_at - len(chunk.lstrip())

    def fits(start: int, end: int, room: int) -> bool:
        """Return True if ``start`` up to and including ``end`` fits."""
        # Bytes are only counted when there are few enough characters
        return end - start < room and (
            not in_bytes or text_size(text[start : end + 1], True) <= room
        )

    def new_split(start: int, end: int) -> int:
        """Return where to split to keep this construct whole, or -1."""
        if limit is None:
            # The length does not matter
            return start

        if start <= visible:
            # Nothing but blanks come before it.  Moving the split there
            # would send an empty message, so end the chunk after it.
            return end + 1 if fits(window_start, end, limit) else -1

        # Move the split back to before the opening "[", "!" or "<".
        return start if fits(start, end, next_limit) else -1

    # Find a CommonMark link or image that the split would cut.
    adjusted = markdown_link_adjust(
        text, search_start, split_at, forward_end, new_split
    )
    if adjusted != -1:
        return adjusted

    # Find a possible Slack or Chat ``<URL|label>`` opener.
    angle_start_idx = text.rfind("<", search_start, split_at)
    if angle_start_idx != -1:
        # Find where it ends, even when the split falls inside the URL.
        angle_end_idx = text.find(">", angle_start_idx, forward_end)
        if (
            split_at <= angle_end_idx
            and text.find("|", angle_start_idx, angle_end_idx) != -1
        ):
            # Move splits inside the complete construct before ``<``.
            adjusted = new_split(angle_start_idx, angle_end_idx)

    return split_at if adjusted == -1 else adjusted


def text_size(text: str, in_bytes: bool = False) -> int:
    """Return the length of ``text`` in characters or in UTF-8 bytes."""
    if not in_bytes or text.isascii():
        # Every ASCII character is exactly one byte
        return len(text)

    # Count half of a broken emoji too instead of raising an error
    return len(text.encode("utf-8", "surrogatepass"))


def text_chunk_end(
    text: str,
    start: int,
    limit: int,
    in_bytes: bool = False,
) -> int:
    """Return where the text that begins at ``start`` reaches ``limit``.

    ``in_bytes`` counts UTF-8 bytes instead of characters. A character is
    never cut in half, and at least one is always taken.
    """
    # A character is at least one byte, so look no further than the limit
    window = text[start : start + limit]
    if not in_bytes or window.isascii():
        return start + len(window)

    raw = window.encode("utf-8", "surrogatepass")
    if len(raw) <= limit:
        # The text ends before the limit is reached
        return start + len(window)

    # Step back to the first byte of the character that no longer fits
    end = limit
    while raw[end] & 0xC0 == 0x80:
        end -= 1

    # Always move forward, even if one character is larger than the limit
    return start + max(1, len(raw[:end].decode("utf-8", "surrogatepass")))


def smart_split(
    text: str,
    limit: int,
    body_format: NotifyFormat,
    in_bytes: bool = False,
    first_limit: Optional[int] = None,
) -> list[str]:
    """Split text within ``limit``, preferring natural boundaries.

    ``limit`` counts characters, or UTF-8 bytes if ``in_bytes`` is set.
    ``first_limit`` replaces it for the first chunk, which may have less
    room when it shares its message with a title.

    Priority             Boundary
    -------------------  ---------------------------------------
    1                    Newline (or <br/> in HTML)
    2                    Space or tab (or &nbsp;/&emsp; in HTML)
    3                    Punctuation followed by whitespace
    4                    Hard character limit

    HTML avoids splitting entities. Markdown additionally protects common
    link constructs when they can fit within a chunk.
    """

    if not text or limit <= 0:
        return [""]

    is_html = body_format is NotifyFormat.HTML

    result: list[str] = []
    start = 0
    length = len(text)

    # The room in the current chunk, which always takes one character or more
    room = limit if first_limit is None else max(1, first_limit)

    while start < length:  # pragma: no branch
        # Find the most text this chunk can hold
        window_end = text_chunk_end(text, start, room, in_bytes)
        if window_end >= length:
            result.append(text[start:])
            break

        # Each chunk is trimmed before it is sent, so a boundary inside the
        # whitespace that opens this window would produce an empty message.
        # Only look for boundaries after the first visible character.
        visible = start
        if is_html:
            # Blanks may also be written as tags and entities
            visible = HTML_BLANK_RE.match(text, start, window_end).end()

        else:
            while visible < window_end and text[visible].isspace():
                visible += 1

        #
        # Priority 1: Search for newline
        #
        last_nl_idx = max(
            text.rfind("\n", visible, window_end),
            text.rfind("\r", visible, window_end),
        )
        split_nl = last_nl_idx + 1 if last_nl_idx != -1 else -1
        if is_html:
            # A line break is written as a tag
            for match in HTML_BREAK_RE.finditer(text, visible, window_end):
                split_nl = max(split_nl, match.end())

        #
        # Priority 2: Search for ending Space and/or Tab
        #
        last_space_tab_idx = max(
            text.rfind(" ", visible, window_end),
            text.rfind("\t", visible, window_end),
        )
        split_space_tab = (
            last_space_tab_idx + 1 if last_space_tab_idx != -1 else -1
        )
        if is_html:
            # Text converted to HTML has its spaces written as entities
            for match in HTML_SPACE_RE.finditer(text, visible, window_end):
                split_space_tab = max(split_space_tab, match.end())

        #
        # Priority 3: Last punctuation + whitespace
        #
        split_punct = -1
        for match in PUNCT_SPLIT_PATTERN.finditer(text, visible, window_end):
            split_punct = match.end()

        # Determine the best soft split point
        if split_nl != -1:
            split_at = split_nl

        elif split_space_tab != -1:
            split_at = split_space_tab

        elif split_punct != -1:
            split_at = split_punct

        else:
            #
            # Priority 4: Hard split (old way of doing things)
            #
            split_at = window_end

        #
        # Conditional Content-specific adjustments
        #
        orig_split = split_at
        if is_html:
            split_at = html_adjust(text, start, split_at)

            # Never cut a tag such as <a href="..."> in two
            split_at = html_tag_adjust(text, start, split_at, window_end)

        elif body_format is NotifyFormat.MARKDOWN:
            # Markdown may also contain HTML entities.
            split_at = html_adjust(text, start, split_at)
            split_at = markdown_adjust(
                text, start, split_at, room, in_bytes, limit
            )

            # Never separate an escaping backslash from the character it
            # escapes. An odd run of backslashes right before the split
            # means the last one still needs its partner, so keep them
            # together in the next chunk.
            chunk = text[start:split_at]
            if (len(chunk) - len(chunk.rstrip("\\"))) % 2:
                split_at -= 1

        if split_at <= start:
            split_at = orig_split

        result.append(text[start:split_at])
        start = split_at
        room = limit

    return result
