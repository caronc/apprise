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

# Find the blocks CommonMark is made of, such as quotes, lists, code fences,
# raw HTML and headings.

from bisect import bisect_right
import re

from ...common import NotifyFormat
from ...utils.format import smart_split
from .inline import (
    commonmark_find_backtick_run,
    commonmark_index_backtick_runs,
)

# CommonMark expands tabs to the next four-column stop in block indentation.
_TAB_SIZE = 4

# Preserve list and blockquote markers from Apprise's HTML converter.
# Quote spacing applies only when followed by ">".
_QUOTE_UNIT = r"(?: {0,3}>[ \t]?)"

# Match a list marker and its leading indentation; padding is measured later.
_LIST_MARKER_CHAR_RE = re.compile(r"^ {0,3}(?:[-*+]|[0-9]{1,9}[.)])")

# Match a fence of at least three backticks or tildes and its info string.
# Backtick fence info cannot contain another backtick.
_FENCE_SHAPE_RE = re.compile(r"^(?:(`{3,})[^\n`]*|(~{3,})[^\n]*)$")

# Match a heading with up to three leading spaces and one to six "#".
# A heading marker must be followed by whitespace or the end of the line.
_ATX_HEADING_START_RE = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")

# Match a blockquote using the shared quote-prefix pattern.
_QUOTE_START_RE = re.compile(r"^" + _QUOTE_UNIT)

# A thematic break: three or more of the same character among -, _, *,
# optionally separated by spaces or tabs, with 0-3 leading spaces.
_THEMATIC_BREAK_RE = re.compile(
    r"^ {0,3}(?:-[ \t]*){3,}$"
    r"|^ {0,3}(?:_[ \t]*){3,}$"
    r"|^ {0,3}(?:\*[ \t]*){3,}$"
)

# A setext underline turns the open paragraph above it into a heading.
_SETEXT_UNDERLINE_RE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")

# These HTML block tags interrupt a CommonMark paragraph.
_HTML_BLOCK_TAGS = (
    "address|article|aside|base|basefont|blockquote|body|caption|"
    "center|col|colgroup|dd|details|dialog|dir|div|dl|dt|fieldset|"
    "figcaption|figure|footer|form|frame|frameset|h[1-6]|head|header|"
    "hr|html|iframe|legend|li|link|main|menu|menuitem|nav|noframes|"
    "ol|optgroup|option|p|param|pre|script|section|source|style|"
    "summary|table|tbody|td|textarea|tfoot|th|thead|title|tr|track|ul"
)

# Raw HTML blocks close at a matching raw-tag end rather than a blank line.
_HTML_RAW_TAGS = frozenset(("script", "pre", "style", "textarea"))

# Any complete raw-tag closer ends the block, even if its name differs from
# the opener. Partial closing tags do not count.
_HTML_RAW_TAG_CLOSE_RE = re.compile(
    r"</(?:" + "|".join(_HTML_RAW_TAGS) + r")>", re.IGNORECASE
)

# Named groups identify each HTML block's closing rule.
_HTML_BLOCK_START_RE = re.compile(
    r"^ {0,3}(?:"
    r"(?P<comment><!--)"
    r"|(?P<pi><\?)"
    r"|(?P<decl><![A-Za-z])"
    r"|(?P<cdata><!\[CDATA\[)"
    r"|</?(?P<tag>" + _HTML_BLOCK_TAGS + r")(?:[ \t>]|/>|$)"
    r")",
    re.IGNORECASE,
)

# Match a named HTML attribute with an optional value.
# Requiring a name after whitespace keeps malformed input quick to reject.
_HTML_ATTR = (
    r"[ \t]+[A-Za-z_:][A-Za-z0-9_.:-]*"
    r"(?:[ \t]*=[ \t]*(?:\"[^\"]*\"|'[^']*'|[^\s\"'=<>`]+))?"
)

# Match other complete HTML tags that appear alone on a line.
# These tags cannot interrupt an open paragraph.
_HTML_CUSTOM_TAG_RE = re.compile(
    r"^ {0,3}(?:"
    r"<[A-Za-z][A-Za-z0-9-]*(?:" + _HTML_ATTR + r")*[ \t]*/?"
    r"|</[A-Za-z][A-Za-z0-9-]*[ \t]*"
    r")>[ \t]*$"
)


def _match_html_block_start(line):
    """Match the start of a CommonMark HTML block (types 1-6) at ``line``.

    Tag names are case-insensitive, while CDATA requires the exact
    ``"<![CDATA["`` opener.
    """
    m = _HTML_BLOCK_START_RE.match(line)
    if m and m.group("cdata") and m.group("cdata") != "<![CDATA[":
        return None
    return m


# Match a heading after its list or quote prefix has been removed.
# Optional closing hashes are handled separately.
_ATX_HEADING_SHAPE_RE = re.compile(r"#{1,6}(?:[ \t]+(?P<content>.*))?[ \t]*$")

# Match closing hashes at the end of a heading.
# They must follow whitespace or be the only text in the heading.
# Start at the first space so long runs are scanned only once.
_ATX_CLOSING_SEQUENCE_RE = re.compile(r"(?:^|(?<![ \t])[ \t]+)#+[ \t]*$")


def _commonmark_code_spans(text):
    """Find complete backtick spans so other rewrites can skip code.

    Runs pair only within one paragraph because CommonMark resolves block
    boundaries before inline code. This prevents runs on opposite sides of a
    heading or blank line from hiding that block.
    """
    spans = []
    for start, end in _commonmark_paragraphs(text):
        spans.extend(_commonmark_code_spans_in_range(text, start, end))

    return spans


def _commonmark_paragraphs(text, skip_blocks=True):
    """Yield where each paragraph of ``text`` starts and ends.

    Lines that start a block, such as a heading or list item, are left out
    unless ``skip_blocks`` is False.
    """
    pos = 0
    n = len(text)
    while pos < n:
        line, line_end = _next_line(text, pos, n)
        if not line.strip() or (skip_blocks and _looks_like_new_block(line)):
            pos = line_end + 1
            continue

        # Continue through the current paragraph only.
        para_end = line_end
        scan_pos = line_end + 1

        # A heading is one line, so the text below it is not part of it
        is_heading = _ATX_HEADING_START_RE.match(line)
        while scan_pos < n and not is_heading:
            next_line, next_line_end = _next_line(text, scan_pos, n)
            if not next_line.strip() or _looks_like_new_block(next_line):
                break
            para_end = next_line_end
            scan_pos = next_line_end + 1

        yield pos, para_end
        pos = scan_pos


def _commonmark_code_spans_in_range(text, start, end):
    """Find backtick spans within ``text[start:end]``, offset to ``text``."""
    spans = []
    scoped = text[start:end]
    backtick_runs = commonmark_index_backtick_runs(scoped)
    i = 0
    m = len(scoped)
    while i < m:
        if scoped[i] == "\\" and i + 1 < m:
            i += 2
            continue
        if scoped[i] == "`":
            j = i
            while j < m and scoped[j] == "`":
                j += 1
            run = j - i
            close = commonmark_find_backtick_run(backtick_runs, j, run)
            if close is not None:
                spans.append((start + i, start + close + run))
                i = close + run
                continue
            i = j
            continue
        i += 1
    return spans


def _leading_width(line, start_col=0):
    """Measure leading spaces and tabs in rendered columns."""
    col = start_col
    for ch in line:
        if ch == " ":
            col += 1
        elif ch == "\t":
            col += _TAB_SIZE - (col % _TAB_SIZE)
        else:
            break
    return col - start_col


def _text_width(text, start_col=0):
    """Measure all of ``text`` in rendered columns, expanding tabs.

    This general helper is used wherever character and rendered widths differ.
    """
    col = start_col
    for ch in text:
        if ch == "\t":
            col += _TAB_SIZE - (col % _TAB_SIZE)
        else:
            col += 1
    return col - start_col


def _chars_for_width(line, width, start_col=0):
    """Return the leading character count needed to reach ``width`` columns.

    Character and column counts differ when indentation contains tabs.
    """
    col = start_col
    for i, ch in enumerate(line):
        if col - start_col >= width:
            return i
        if ch == " ":
            col += 1
        elif ch == "\t":
            col += _TAB_SIZE - (col % _TAB_SIZE)
        else:
            # Callers already validate the requested indentation width, so
            # reaching ordinary text is only a defensive fallback.
            return i
    return len(line)


def _strip_cr(line):
    """Remove the carriage return left when splitting CRLF input."""
    return line[:-1] if line.endswith("\r") else line


def _next_line(text, pos, end):
    """Return ``(line, line_end)`` for the line starting at ``pos``.

    A trailing carriage return is removed so CRLF and LF input behave alike.
    """
    line_end = text.find("\n", pos, end)
    line_end = line_end if line_end != -1 else end
    return _strip_cr(text[pos:line_end]), line_end


def _match_quote_prefix(line, quote_depth, pos=0, col=0):
    """Consume exactly ``quote_depth`` blockquote markers from ``line``.

    Return the ending character and column offsets, or ``None`` when markers
    are missing. A tab after ``>`` uses one marker-padding column; its
    remaining width belongs to nested content.
    """
    n = len(line)
    for _ in range(quote_depth):
        leading = 0
        while pos < n and leading < 3 and line[pos] == " ":
            pos += 1
            col += 1
            leading += 1
        if pos >= n or line[pos] != ">":
            return None
        pos += 1
        col += 1
        if pos < n and line[pos] in " \t":
            pos += 1
            col += 1
    return pos, col


def _scan_quote_depth(line, pos=0, col=0):
    """Greedily count leading blockquote markers at ``line[pos:]``.

    This direct scan has no nesting limit, and its work grows only with the
    markers present. It returns ``(depth, ending position, ending column)``.
    """
    depth = 0
    n = len(line)
    while True:
        p, c = pos, col
        leading = 0
        while p < n and leading < 3 and line[p] == " ":
            p += 1
            c += 1
            leading += 1
        if p >= n or line[p] != ">":
            break
        p += 1
        c += 1
        if p < n and line[p] in " \t":
            p += 1
            c += 1
        pos, col = p, c
        depth += 1
    return depth, pos, col


def _match_list_marker(line, pos=0, col=0):
    """Match a list marker at ``line[pos:]``, up to 3 leading columns.

    The marker must end the line or precede whitespace; ``"-x"`` is plain
    text. One to four padding columns belong to the marker, while extra
    indentation belongs to its content. Returns the content position/column.
    """
    m = _LIST_MARKER_CHAR_RE.match(line[pos:])
    if not m:
        return None
    marker_end = pos + m.end()
    marker_col = col + _text_width(m.group(0), col)

    rest = line[marker_end:]
    if not rest:
        # End of line right after the marker: a valid, blank list item.
        return marker_end, marker_col + 1
    if rest[0] not in " \t":
        # Not followed by whitespace or the end of the line -- this is
        # not a marker at all (e.g. "-x" is ordinary text).
        return None

    pad_width = _leading_width(rest, marker_col)
    after_pad = rest[_chars_for_width(rest, pad_width, marker_col) :]
    if not after_pad or pad_width > 4:
        # Count one marker-padding column, but leave the full whitespace
        # available as content indentation. Tabs cannot be partly consumed.
        return marker_end, marker_col + 1
    content_pos = marker_end + _chars_for_width(rest, pad_width, marker_col)
    return content_pos, marker_col + pad_width


def _scan_opening_prefix(line):
    """Deterministically parse one line's leading list/quote containers.

    The direct scan avoids regex backtracking and supports any quote depth.
    List-then-quote is checked before quote-then-list. The result contains the
    quote depth, quote column, list width, and ending position and column.
    """
    list_m = _match_list_marker(line)
    if list_m:
        content_pos, content_col = list_m
        marker_width = content_col
        quote_depth, end_pos, end_col = _scan_quote_depth(
            line, content_pos, content_col
        )
        return quote_depth, end_col, marker_width, end_pos, end_col

    quote_depth, q_end_pos, q_end_col = _scan_quote_depth(line)
    list_m = _match_list_marker(line, q_end_pos, q_end_col)
    if list_m:
        content_pos, content_col = list_m
        marker_width = content_col - q_end_col
        return quote_depth, q_end_col, marker_width, content_pos, content_col
    return quote_depth, q_end_col, 0, q_end_pos, q_end_col


def _match_container(line, quote_depth, list_width):
    """Match a line against its expected quote depth and list indentation.

    Both list-then-quote and quote-then-list forms are accepted. The return
    value is the consumed character count, or ``None`` when the line exits.
    """
    if not quote_depth:
        if _leading_width(line) >= list_width:
            return _chars_for_width(line, list_width)
        return None

    # List-then-quote.
    if _leading_width(line) >= list_width:
        rest_start = _chars_for_width(line, list_width)
        result = _match_quote_prefix(line, quote_depth, rest_start, list_width)
        if result is not None:
            return result[0]

    # Quote-then-list.
    result = _match_quote_prefix(line, quote_depth)
    if result is not None:
        end_pos, end_col = result
        rest = line[end_pos:]
        if _leading_width(rest, end_col) >= list_width:
            return end_pos + _chars_for_width(rest, list_width, end_col)

    return None


def _find_fence_end(
    text, search_from, quote_depth, list_width, fence_char, fence_len
):
    """Find where a fence closes, in a single forward pass.

    A valid closer stays in the same quote/list and adds no more than three
    columns. Otherwise, an unfinished nested fence ends with its container.
    """
    n = len(text)
    has_container = bool(quote_depth or list_width)
    pos = search_from
    while pos < n:
        line, line_end = _next_line(text, pos, n)

        if not line.strip():
            # Blank lines may remain in loose lists. A blockquote continues
            # only when the blank line carries every required ``>`` marker.
            if quote_depth and _match_quote_prefix(line, quote_depth) is None:
                return pos
            pos = line_end + 1
            continue

        consumed = (
            0
            if not has_container
            else _match_container(line, quote_depth, list_width)
        )
        if has_container and consumed is None:
            # The container ended before a closer, so stop the fence here.
            return pos

        # ``consumed`` is now an offset because a failed match returned above.
        rest = line[consumed:]
        extra = _leading_width(rest, consumed)
        if extra <= 3:
            candidate = rest[_chars_for_width(rest, extra, consumed) :]
            stripped = candidate.rstrip(" \t")
            if (
                len(stripped) >= fence_len
                and stripped[:fence_len] == fence_char * fence_len
                and set(stripped) == {fence_char}
            ):
                # line_end == n (no trailing newline) would
                # otherwise push this one past the end of the text.
                return min(line_end + 1, n)

        pos = line_end + 1

    return n


def _match_fence_open(rest, start_col=0):
    """Check whether ``rest`` opens a valid fence.

    Return the fence character and length when indentation and its info string
    are valid. Over-indented text and backticks in a backtick info string are
    not fence openers.
    """
    slack = _leading_width(rest, start_col)
    if slack > 3:
        return None
    candidate = rest[_chars_for_width(rest, slack, start_col) :]
    m = _FENCE_SHAPE_RE.match(candidate)
    if not m:
        return None
    fence_run = m.group(1) or m.group(2)
    return fence_run[0], len(fence_run)


def _looks_like_new_block(line, require_nonempty_list_item=False):
    """Return whether a line starts a block instead of paragraph text.

    Set ``require_nonempty_list_item`` when an empty list marker must remain
    part of the open paragraph instead of interrupting it.
    """
    list_m = _match_list_marker(line)
    has_list_marker = bool(list_m) and (
        not require_nonempty_list_item or line[list_m[0] :].strip()
    )
    return bool(
        has_list_marker
        or _match_fence_open(line)
        or _ATX_HEADING_START_RE.match(line)
        or _QUOTE_START_RE.match(line)
        or _THEMATIC_BREAK_RE.match(line)
        or _match_html_block_start(line)
    )


class _ContainerScanner:
    """Track nested list widths while scanning each message line once.

    Paragraph state preserves valid lazy continuations, and fenced code is
    skipped with the same closer rules used by the main span scanner.
    """

    def __init__(self, text):
        self._text = text
        self._pos = 0
        self._stack = []
        self._paragraph_open = False

    def width_at(self, offset):
        """Return the active list width at a non-decreasing line offset.

        Each call resumes the previous scan, keeping total work linear.
        """
        text = self._text
        pos = self._pos
        stack = self._stack
        paragraph_open = self._paragraph_open
        n = len(text)

        while pos < offset:
            line, line_end = _next_line(text, pos, n)

            if not line.strip():
                # Blank lines end lazy continuation but may remain in a list.
                paragraph_open = False
                pos = line_end + 1
                continue

            leading = _leading_width(line)
            # Keep the list levels supported by this line's indentation.
            satisfied = bisect_right(stack, leading)

            if (
                satisfied < len(stack)
                and paragraph_open
                and not _looks_like_new_block(
                    line, require_nonempty_list_item=True
                )
            ):
                # Under-indented text lazily continues the list paragraph
                # unless it starts another block.
                pos = line_end + 1
                continue

            if satisfied < len(stack):
                del stack[satisfied:]

            matched_width = stack[-1] if stack else 0
            rest = line[_chars_for_width(line, matched_width) :]

            marker_m = _match_list_marker(rest, 0, matched_width)
            if marker_m:
                # Record the indentation needed by this list's content.
                content_pos, content_col = marker_m
                stack.append(content_col)
                # A marker can open a heading or another non-paragraph
                # block; an empty item (nothing after the marker) opens
                # no paragraph at all.
                item_content = rest[content_pos:]
                paragraph_open = bool(
                    item_content
                ) and not _looks_like_new_block(item_content)
                pos = line_end + 1
                continue

            fence_open = _match_fence_open(rest, matched_width)
            if fence_open:
                # Skip fenced content using the main scanner's boundary rule.
                fence_char, fence_len = fence_open
                pos = _find_fence_end(
                    text, line_end + 1, 0, matched_width, fence_char, fence_len
                )
                paragraph_open = False
                continue

            if paragraph_open and _SETEXT_UNDERLINE_RE.match(rest):
                # The underline turns the open paragraph into a heading.
                paragraph_open = False
            elif paragraph_open:
                # Empty list markers remain part of the open paragraph.
                paragraph_open = not _looks_like_new_block(
                    rest, require_nonempty_list_item=True
                )
            else:
                # Only ordinary, non-empty text opens a paragraph here.
                paragraph_open = bool(rest) and not _looks_like_new_block(rest)
            pos = line_end + 1

        # The queried fence may close list levels that its indentation cannot
        # continue. Commit that state for the next lookup.
        line, _ = _next_line(text, offset, n)
        leading = _leading_width(line)
        satisfied = bisect_right(stack, leading)
        if satisfied < len(stack):
            del stack[satisfied:]

        self._pos = pos
        self._stack = stack
        self._paragraph_open = paragraph_open
        return stack[-1] if stack else 0


def _container_drop_pos(text, search_from, quote_depth, list_width):
    """Return where a required quote/list container first stops holding.

    Blockquotes require their markers on blank lines; lists tolerate blank
    lines. Other lines must retain the full container. ``None`` means the
    container reaches the end or no container applies.
    """
    if not (quote_depth or list_width):
        return None
    n = len(text)
    pos = search_from
    while pos < n:
        line, line_end = _next_line(text, pos, n)
        if not line.strip():
            if quote_depth and _match_quote_prefix(line, quote_depth) is None:
                return pos
            pos = line_end + 1
            continue
        if _match_container(line, quote_depth, list_width) is None:
            return pos
        pos = line_end + 1
    return None


def _blank_line_end(text, search_from, quote_depth, list_width):
    """Return where a "closes at the next blank line" HTML block ends.

    Types 6 and 7 stop at the next blank line, including a line containing
    only its quote/list prefix. They also stop when their container ends.
    """
    n = len(text)
    has_container = bool(quote_depth or list_width)
    pos = search_from
    while pos < n:
        line, line_end = _next_line(text, pos, n)

        if not line.strip():
            # A genuinely blank line always ends the block outright.
            return pos

        if not has_container:
            pos = line_end + 1
            continue

        consumed = _match_container(line, quote_depth, list_width)
        if consumed is None:
            return pos
        if not line[consumed:].strip():
            # Blank once the required container prefix is removed.
            return pos
        pos = line_end + 1

    return n


def _commonmark_html_block_end(
    text, abs_rest_start, line_end, m, quote_depth, list_width
):
    """Return an HTML block's end offset given its opening match.

    ``abs_rest_start`` locates the opener after any container prefix.
    Fixed terminators are searched only inside that container. Type 6 ends at
    the next blank line, and every type ends when its container ends.
    """
    n = len(text)
    search_from = abs_rest_start + m.end()
    has_raw_tag = m.group("tag") and m.group("tag").lower() in _HTML_RAW_TAGS

    if not (
        m.group("comment")
        or m.group("pi")
        or m.group("decl")
        or m.group("cdata")
        or has_raw_tag
    ):
        # Type 6: no fixed terminator -- ends at the next blank line. No
        # need to compute the container boundary separately here, since
        # that check is already folded into _blank_line_end() itself.
        return _blank_line_end(text, line_end + 1, quote_depth, list_width)

    # Every other type has its own fixed terminator, searched only up to
    # where an enclosing quote or list container (if any) stops holding.
    container_end = _container_drop_pos(
        text, line_end + 1, quote_depth, list_width
    )
    limit = container_end if container_end is not None else n

    if m.group("comment"):
        terminator = text.find("-->", search_from, limit)
    elif m.group("pi"):
        terminator = text.find("?>", search_from, limit)
    elif m.group("decl"):
        terminator = text.find(">", search_from, limit)
    elif m.group("cdata"):
        terminator = text.find("]]>", search_from, limit)
    else:
        # Per spec, any of the four raw tags' exact closing form ends
        # the block -- not only the one that opened it -- while a
        # partial form such as "</script nope" still does not.
        close_m = _HTML_RAW_TAG_CLOSE_RE.search(text, search_from, limit)
        terminator = close_m.start() if close_m else -1

    if terminator == -1:
        # The terminator never appears -- the block runs to the container
        # boundary (or the end of the text, when there is no container).
        return limit
    # Extend through the end of the line containing the terminator.
    _, term_line_end = _next_line(text, terminator, n)
    return min(term_line_end + 1, limit) if term_line_end < n else limit


def _resolve_prefix_widths(
    text,
    start,
    quote_depth,
    quote_end_col,
    marker_width,
    slack_width,
    container_scanner,
):
    """Resolve one line's combined quote/list/slack column widths.

    Marker-less lines consult the shared scanner for active list indentation.
    ``extra`` is indentation beyond recognized containers and must not exceed
    three columns for headings or fences. The scanner is returned for reuse.
    """
    if marker_width:
        list_width = marker_width
        extra = slack_width
    elif quote_depth or not slack_width:
        list_width = 0
        extra = slack_width
    else:
        if container_scanner is None:
            container_scanner = _ContainerScanner(text)
        active_width = container_scanner.width_at(start)
        # A fence or heading may sit up to three columns past the
        # list's own required column without leaving the list.
        if active_width <= slack_width <= active_width + 3:
            list_width = active_width
            extra = slack_width - active_width
        else:
            list_width = 0
            extra = slack_width

    return quote_depth, list_width, extra, container_scanner


def _commonmark_leaf_block_spans(text):
    """Find fenced code and HTML block ranges in a single forward pass.

    The first leaf block found owns its contents, so fence-like HTML text and
    HTML-like fenced text remain literal. Type-7 HTML starts only outside an
    active paragraph. Results are ``(start, end, "fence"|"html")`` tuples.
    """
    spans = []
    pos = 0
    n = len(text)
    # Create the scanner only when the first ambiguous line needs it.
    container_scanner = None
    paragraph_open = False

    while pos < n:
        line, line_end = _next_line(text, pos, n)

        if not line.strip():
            paragraph_open = False
            pos = line_end + 1
            continue

        (
            quote_depth,
            quote_end_col,
            marker_width,
            prefix_end_pos,
            prefix_end_col,
        ) = _scan_opening_prefix(line)
        slack_width = _leading_width(line[prefix_end_pos:], prefix_end_col)

        (
            quote_depth,
            list_width,
            extra_slack,
            container_scanner,
        ) = _resolve_prefix_widths(
            text,
            pos,
            quote_depth,
            quote_end_col,
            marker_width,
            slack_width,
            container_scanner,
        )

        # More than three remaining columns are indented code. If a paragraph
        # is already open, the same line lazily continues that paragraph.
        if extra_slack > 3:
            pos = line_end + 1
            continue

        slack_end_pos = prefix_end_pos + _chars_for_width(
            line[prefix_end_pos:], slack_width, prefix_end_col
        )
        rest = line[slack_end_pos:]
        rest_col = prefix_end_col + slack_width

        fence_open = _match_fence_open(rest, rest_col)
        if fence_open:
            fence_char, fence_len = fence_open
            start = pos
            # Find the closer or the boundary of an unfinished nested fence.
            end = _find_fence_end(
                text,
                line_end + 1,
                quote_depth,
                list_width,
                fence_char,
                fence_len,
            )
            spans.append((start, end, "fence"))
            paragraph_open = False
            pos = end
            continue

        html_m = _match_html_block_start(rest)
        if html_m:
            start = pos
            end = _commonmark_html_block_end(
                text,
                pos + slack_end_pos,
                line_end,
                html_m,
                quote_depth,
                list_width,
            )
            spans.append((start, end, "html"))
            paragraph_open = False
            pos = end
            continue

        if not paragraph_open and _HTML_CUSTOM_TAG_RE.match(rest):
            # Type 7 closes at the next blank line, the same as type 6 --
            # and cannot outlive its own quote/list container either.
            start = pos
            end = _blank_line_end(text, line_end + 1, quote_depth, list_width)
            spans.append((start, end, "html"))
            paragraph_open = False
            pos = end
            continue

        if paragraph_open and _SETEXT_UNDERLINE_RE.match(rest):
            # The underline turns the open paragraph into a heading.
            paragraph_open = False
        elif paragraph_open:
            # The list marker was removed from ``rest``; a non-empty marker
            # or another block start interrupts the open paragraph.
            has_nonempty_marker = bool(marker_width) and bool(rest.strip())
            paragraph_open = not (
                has_nonempty_marker or _looks_like_new_block(rest)
            )
        else:
            # Ordinary non-empty text starts a paragraph. A bare list or
            # quote marker does not.
            paragraph_open = bool(rest) and not _looks_like_new_block(rest)
        pos = line_end + 1

    return spans


def _commonmark_fenced_code_spans(text):
    """Find backtick and tilde fenced code blocks as ``(start, end)`` offsets.

    A thin filter over ``_commonmark_leaf_block_spans()`` -- see that
    function for why fences and HTML blocks must be resolved together in
    one pass rather than independently.
    """
    return [
        (start, end)
        for start, end, kind in _commonmark_leaf_block_spans(text)
        if kind == "fence"
    ]


def _commonmark_html_block_spans(text):
    """Find CommonMark HTML block ranges as ``(start, end)`` offsets.

    This filters types 1-7 from the shared fence and HTML scan.
    """
    return [
        (start, end)
        for start, end, kind in _commonmark_leaf_block_spans(text)
        if kind == "html"
    ]


def commonmark_headings_to_bold(body):
    """Turn ``# Heading`` lines into bold text.

    - For services that have bold but no headings.
    - Code blocks, code spans, and HTML are left alone.
    - List and quote prefixes such as ``> `` are kept.

    Example: ``"# Alert"`` becomes ``"**Alert**"``.
    """
    # Find fenced code and HTML blocks together to avoid a duplicate scan.
    protected = sorted(
        _commonmark_code_spans(body)
        + [
            (start, end)
            for start, end, _ in _commonmark_leaf_block_spans(body)
        ]
    )
    # Both inputs are ordered, so one forward cursor avoids rescanning.
    span_idx = 0
    # Create the scanner only when the first ambiguous heading needs it.
    container_scanner = None

    out = []
    pos = 0
    n = len(body)
    while pos < n:
        line_end = body.find("\n", pos)
        line_end = line_end if line_end != -1 else n
        raw_line = body[pos:line_end]
        line = _strip_cr(raw_line)

        # Skip past any protected region that ends at or before this line.
        while span_idx < len(protected) and protected[span_idx][1] <= pos:
            span_idx += 1
        in_protected = (
            span_idx < len(protected) and protected[span_idx][0] <= pos
        )

        replacement = None
        if not in_protected:
            (
                quote_depth,
                quote_end_col,
                marker_width,
                prefix_end_pos,
                prefix_end_col,
            ) = _scan_opening_prefix(line)
            slack_width = _leading_width(line[prefix_end_pos:], prefix_end_col)
            (
                _,
                _,
                extra_slack,
                container_scanner,
            ) = _resolve_prefix_widths(
                body,
                pos,
                quote_depth,
                quote_end_col,
                marker_width,
                slack_width,
                container_scanner,
            )
            # More than three columns after a list or quote is indented
            # code, not a heading.
            if extra_slack <= 3:
                slack_end_pos = prefix_end_pos + _chars_for_width(
                    line[prefix_end_pos:], slack_width, prefix_end_col
                )
                heading_m = _ATX_HEADING_SHAPE_RE.match(line[slack_end_pos:])
                if heading_m:
                    heading = heading_m.group("content") or ""
                    # Strip a trailing closing sequence like " ##" before
                    # trimming ordinary whitespace, so "## Alert ##"
                    # becomes "Alert", not "Alert ##".
                    heading = _ATX_CLOSING_SEQUENCE_RE.sub("", heading).strip()

                    # An odd number of trailing backslashes would escape the
                    # closing "**", so add one more to keep it literal.
                    if (len(heading) - len(heading.rstrip("\\"))) % 2:
                        heading += "\\"

                    prefix = line[:slack_end_pos]
                    replacement = (
                        f"{prefix}**{heading}**" if heading else prefix
                    )

        # A trailing "\r" (if any) is not restored on a converted heading,
        # matching CommonMark's own line-ending-agnostic ATX heading rule.
        out.append(replacement if replacement is not None else raw_line)
        if line_end < n:
            out.append("\n")
        pos = line_end + 1

    return "".join(out)


def _section_text_end(text: str, start: int, tail: int) -> int:
    """Return the end of intro or section text starting near ``start``.

    Text ends at trailing whitespace or before the next heading line.
    """
    # Check each "#" before the trailing whitespace
    hash_idx = text.find("#", start, tail)
    while hash_idx != -1:
        # Walk back over the whitespace just before this "#"
        ws_idx = hash_idx
        while ws_idx > start and text[ws_idx - 1].isspace():
            ws_idx -= 1

        # The text ends at the first line break in that whitespace
        for idx in range(ws_idx, hash_idx):
            if text[idx] in "\r\n":
                return idx

        # This "#" is not at the start of a line; try the next one
        hash_idx = text.find("#", hash_idx + 1, tail)

    # Otherwise the text runs up to the trailing whitespace
    return max(start, tail)


def commonmark_sections(
    markdown: str, name_maxlen: int, value_maxlen: int
) -> tuple[str, list[tuple[str, str]]]:
    r"""Split Markdown into intro text and ``(heading, text)`` sections.

    - Used for services that show messages as titled fields.
    - Headings are cut to ``name_maxlen``.
    - Section text longer than ``value_maxlen`` continues in extra
      sections with the same heading.
    - A heading with no text under it gets ``""``.

    Example: ``"Intro\n# A\nsome text\n# B"`` returns
    ``("Intro", [("A", "some text"), ("B", "")])``.
    """
    # Text before the first heading becomes the description
    description = ""

    # Skip the leading whitespace
    n = len(markdown)
    idx = 0
    while idx < n and markdown[idx].isspace():
        idx += 1

    if idx < n and markdown[idx] != "#":
        # The description runs until the first heading line
        tail = len(markdown.rstrip())
        end = _section_text_end(markdown, idx + 1, tail)
        description = markdown[idx:end].strip()

    if description:
        # Strip description from our string since it has been handled
        # now.
        markdown = markdown.replace(description, "", 1)

    # Where the trailing whitespace begins
    n = len(markdown)
    tail = len(markdown.rstrip())

    # Find each heading and the text written below it.
    sections: list[tuple[str, str]] = []
    pos = 0
    while True:
        # Every "#" may open a heading
        hash_idx = markdown.find("#", pos)
        if hash_idx == -1:
            break

        # The heading runs to the end of its line
        line_end = markdown.find("\n", hash_idx)
        if line_end == -1:
            line_end = n

        # Skip the "#", space, tab and vertical tab characters after it
        idx = hash_idx + 1
        while idx < line_end and markdown[idx] in "# \t\v":
            idx += 1

        if idx == line_end:
            if idx == hash_idx + 1:
                # A lone "#" at the end of a line is not a heading
                pos = hash_idx + 1
                continue

            # Keep at least the last character as the heading name
            idx -= 1

        # Section names have a length limit of their own
        name = markdown[idx:line_end].strip("#`* \r\n\t\v")[:name_maxlen]

        # Skip the line break and any whitespace after the heading
        idx = min(line_end + 1, n)
        while idx < n and markdown[idx].isspace():
            idx += 1

        # Section text needs two or more characters and no leading "#"
        text = ""
        pos = idx
        if idx + 1 < n and markdown[idx] != "#":
            pos = _section_text_end(markdown, idx + 2, tail)
            text = markdown[idx:pos].strip()

        if not text:
            # A heading with nothing written below it
            sections.append((name, ""))
            continue

        # Continue long sections in sections with the same name.
        sections.extend(
            (name, part)
            for part in smart_split(text, value_maxlen, NotifyFormat.TEXT)
        )

    return description, sections
