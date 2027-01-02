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

# Generic HTML parsers for plain text, CommonMark, and reduced tag sets.
# Service-specific markup belongs in plugins.

from collections import Counter
import contextlib
from html import escape
from html.parser import HTMLParser
import re
from typing import Any, Optional

from .commonmark import (
    commonmark_find_backtick_run,
    commonmark_index_backtick_runs,
)

# Cap list indentation so deeply nested input stays linear.
LIST_DEPTH_MAX = 4

# Apply the same depth cap to blockquote prefixes.
BLOCKQUOTE_DEPTH_MAX = 4

# Bound the context-stack depth so adversarially nested HTML cannot
# exhaust memory.  Frames beyond this limit are silently dropped.
MAX_FRAME_DEPTH = 200

# Collapse source line breaks and nearby whitespace as HTML does. Starting
# at the first space keeps long runs efficient.
HTML_NEWLINE_RE = re.compile(r"(?:(?<![ \t])[ \t]+)?[\r\n]+[ \t]*")

# Browsers show each of these on lines of its own, the same as a <div>.
DIV_LIKE_TAGS = (
    "address",
    "article",
    "aside",
    "center",
    "dd",
    "details",
    "dl",
    "dt",
    "fieldset",
    "figcaption",
    "figure",
    "footer",
    "header",
    "legend",
    "main",
    "nav",
    "section",
    "summary",
)


class _Marker(str):
    """Identify converter-generated structure."""


class _ListMarker(_Marker):
    """Identify a generated list marker."""


class _QuoteMarker(_Marker):
    """Identify a generated quote prefix."""


class _ListIndent(_Marker):
    """Identify list continuation indentation."""


class _ParaBreak:
    """Represent a paragraph boundary and its prefix."""

    __slots__ = ("in_quote", "prefix", "strong")

    def __init__(self, prefix="", in_quote=False, strong=True):
        """Initialize a paragraph boundary."""

        # Store the continuation prefix
        self.prefix = prefix

        # Track whether the boundary remains inside a quote
        self.in_quote = in_quote

        # A weak boundary restates the prefix without a blank line
        self.strong = strong


def default_frame():
    """Build the default settings for a new or empty frame stack."""
    return {
        # No HTML tag owns the root frame.
        "tag": None,
        # Store normal text unless an inner tag changes this setting.
        "do_store": True,
        # Normal text can combine carriage returns.
        "preserve_cr": False,
        # The root is outside ordered and unordered lists.
        "list_type": None,
        "depth": 0,
        "counter": None,
        # List text is stored unless a nested frame disables it.
        "list_do_store": True,
        # Quotes and list indentation both begin at the outer level.
        "quote_depth": 0,
        "list_indent": "",
        "list_indent_base": "",
        # Each open emphasis delimiter and the text block it opened in.
        "emphasis": {},
    }


class HTMLConverter(HTMLParser):
    """An HTML to plain text converter tuned for email messages."""

    # The following tags must start on a new line
    BLOCK_TAGS = (
        "p",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "div",
        "td",
        "th",
        "pre",
        "label",
        "li",
        *DIV_LIKE_TAGS,
    )

    # the folowing tags ignore any internal text
    IGNORE_TAGS = (
        "form",
        "textarea",
        "select",
        "ul",
        "ol",
        "style",
        "title",
        "head",
        "script",
    )

    # These tags are dropped. They hold no text and have no closing tag, so
    # they must not change whether the text that follows is kept.
    VOID_TAGS = (
        "input",
        "link",
        "meta",
    )

    # Condense Whitespace
    WS_TRIM = re.compile(r"[\s]+", re.DOTALL | re.MULTILINE)

    # Sentinel value for block tag boundaries, which may be consolidated into a
    # single line break.
    BLOCK_END = {}

    def __init__(self, **kwargs):
        """Initialize the HTML converter."""

        # Initialize the standard-library HTML parser.
        super().__init__(**kwargs)

        # Should we store the text content or not?
        self._do_store = True

        # Count the open <pre> elements so text inside keeps its line breaks.
        self._pre_depth = 0

        # Initialize internal result list
        self._result = []

        # Initialize public result field (not populated until close() is
        # called)
        self.converted = ""

    def close(self):
        """Finalize the converted content."""

        # Flush trailing text that resembles an unfinished entity, such as
        # the end of "q&a".
        HTMLParser.close(self)

        # Combine buffered fragments into one string.
        string = "".join(self._finalize(self._result))

        # Publish the normalized result.
        self.converted = string.strip()

    def _finalize(self, result):
        """Join text fragments and collapse repeated block endings.

        For example, ``[{be}, " Hello ", {be}, {be}, " World!"]`` becomes
        ``"\nHello\nWorld!"``.
        """

        # None means the last visited item was a block end.
        accum = None

        for item in result:
            if item == self.BLOCK_END:
                # Multiple consecutive block ends; do nothing.
                if accum is None:
                    continue

                # First block end; yield the current string, plus a newline.
                yield accum.strip() + "\n"
                accum = None

            # Multiple consecutive strings; combine them.
            elif accum is not None:
                accum += item

            # First consecutive string; store it.
            else:
                accum = item

        # Yield the last string if we have not already done so.
        if accum is not None:
            yield accum.strip()

    def handle_data(self, data, *args, **kwargs):
        """Store our data if it is not on the ignore list."""

        # Ignore data while an ignored container is active.
        if self._do_store:
            # Collapse whitespace before buffering visible text.  Text
            # inside <pre> keeps its line breaks and indentation, and only
            # its line break style is normalized.
            content = (
                data.replace("\r\n", "\n").replace("\r", "\n")
                if self._pre_depth
                else self.WS_TRIM.sub(" ", data)
            )

            # A bullet or quote mark already supplies its own spacing.
            if content == " " and self.is_marker_last():
                return

            # Preserve the normalized fragment for final assembly.
            self._result.append(content)

    def is_marker_last(self) -> bool:
        """Return whether a bullet or quote mark is waiting for its text."""

        return bool(self._result) and isinstance(self._result[-1], _Marker)

    def handle_starttag(self, tag, attrs):
        """Process our starting HTML Tag."""

        # A void tag leaves the current container as it was.
        if tag in self.VOID_TAGS:
            return

        # Toggle storage according to the newly opened container.
        self._do_store = tag not in self.IGNORE_TAGS

        # Track entry into preformatted text.
        if tag == "pre":
            self._pre_depth += 1

        # Start block elements on a fresh output line.  The first one in a
        # list item or quote stays beside its bullet or quote mark, unless it
        # is a nested item or code, which keep their own layout.
        if tag in self.BLOCK_TAGS and (
            tag in ("li", "pre") or not self.is_marker_last()
        ):
            self._result.append(self.BLOCK_END)

        # Prefix each list item with a plain-text bullet.
        if tag == "li":
            self._result.append(_ListMarker("- "))

        # Preserve explicit HTML line breaks.
        elif tag == "br":
            self._result.append("\n")

        # Render horizontal rules on their own line.
        elif tag == "hr":
            # Remove spacing that would precede the rule.
            if self._result and isinstance(self._result[-1], str):
                self._result[-1] = self._result[-1].rstrip(" ")

            self._result.append("\n---\n")

        # Mark the start of quoted plain text.
        elif tag == "blockquote":
            self._result.append(_QuoteMarker(" >"))

    def handle_endtag(self, tag):
        """Edge case handling of open/close tags."""

        # Written as "<input />", a void tag is also reported as closed.
        if tag in self.VOID_TAGS:
            return

        # Resume storage after leaving an ignored container.
        self._do_store = True

        # Track the exit from preformatted text.
        if tag == "pre" and self._pre_depth:
            self._pre_depth -= 1

        # Close block elements with a line boundary.
        if tag in self.BLOCK_TAGS:
            self._result.append(self.BLOCK_END)


class HTMLMarkdownConverter(HTMLConverter):
    """Convert HTML to notification-friendly CommonMark.

    Plugins may adapt this output to their own Markdown dialects.
    """

    # Define tags that create Markdown block boundaries.
    BLOCK_TAGS = frozenset(
        {
            "p",
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "div",
            "td",
            "th",
            "pre",
            "samp",
            "label",
            "li",
            *DIV_LIKE_TAGS,
        }
    )

    # Paragraph-like blocks need blank-line separation in CommonMark.
    _PARA_LIKE_TAGS = frozenset(
        {"p", "div", "td", "th", "label", *DIV_LIKE_TAGS}
    )

    # Reuse a plain paragraph boundary outside blockquotes.
    PARA_BREAK = _ParaBreak()

    # Opens a link or heading.  The same characters in a message are
    # escaped, so these only ever come from the converter.
    LINE_OPENERS = ("[", "# ", "## ", "### ", "#### ", "##### ", "###### ")

    # Escape characters that could become inline Markdown.
    MARKDOWN_ESCAPE = re.compile(
        r"([\\`*_~#\[\]()!<>])", re.DOTALL | re.MULTILINE
    )

    # Block syntax only needs escaping at the start of a line.
    _ORDERED_MARKER_RE = re.compile(r"^\d+\.(?=[ \t]|$)")

    # Match bullet markers at the start of a line.
    _BULLET_MARKER_RE = re.compile(r"^[-+](?=[ \t]|$)")

    # Match thematic breaks and setext heading underlines.
    # Uses separate alternates (no backreference) to avoid ReDoS on
    # inputs like "- - - - - - - - ... -x".
    _THEMATIC_BREAK_RE = re.compile(r"^(?:-[ \t]*){3,}$|^(?:=[ \t]*){3,}$")

    # Collapse ASCII whitespace when flattening table cells.
    _CELL_WHITESPACE_RUN = re.compile(r"[ \t\r\f\v]+")

    # Escape angle-bracket link destinations.
    HREF_ESCAPE = re.compile(r"([\\<>])")

    # Remove ASCII controls, Unicode format/zero-width characters, and
    # BiDi override/embedding controls that browsers silently discard during
    # URL parsing.  These characters can be prepended to a dangerous scheme
    # (e.g. U+200B before "javascript:") or used to visually reverse a URL
    # (e.g. U+202E before "javascript:") so they appear safe on screen while
    # containing an exploitable scheme once the override is decoded.
    _HREF_CONTROL_CHARS = re.compile(
        "[\x00-\x1f\x7f\u00ad\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]"
    )

    # Detect URI schemes before sanitizing links.
    _HREF_SCHEME = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*):")

    # Block executable and local URI schemes while allowing app links.
    # "blob" is included because blob: URLs can carry arbitrary payloads.
    _UNSAFE_HREF_SCHEMES = frozenset(
        {"javascript", "vbscript", "data", "file", "blob"}
    )

    # Trim ASCII whitespace without removing deliberate non-breaking spaces.
    _ASCII_WHITESPACE = " \t\n\r\x0b\x0c"

    def __init__(self, **kwargs):
        """Initialize the HTML-to-Markdown converter."""

        # Initialize the base converter
        super().__init__(**kwargs)

        # Cache indentation by list depth.
        self._indent_cache = [""]

        # Cache prefixes by blockquote depth.
        self._quote_prefix_cache = [""]

        # Track open tags for constant-time unmatched-close checks.
        self._tag_open_counts = {}

        # Track whether the current frame emitted real content.
        self._content_seq = 0

        # Count the text blocks started so far.  Bold and italic end with
        # their block, so this shows whether they still apply.
        self.block_seq = 0

        # The block that holds the latest text.
        self.text_block_seq = 0

        # Context stack.  The sentinel root frame at index 0 is never
        # popped and represents top-level content outside every tag.
        # Each frame is a dict with these keys:
        #   tag         -- str|None  tag that opened this frame
        #   do_store    -- bool      store text nodes encountered here?
        #   preserve_cr -- bool      keep whitespace literally (pre/code)?
        #   list_type   -- str|None  'ul', 'ol', or None
        #   depth       -- int       list nesting depth (1 = outermost),
        #                            clamped to LIST_DEPTH_MAX
        #   counter     -- int|None  next item number for 'ol' lists
        #   list_do_store -- bool    do_store of the list's own parent
        #                            (the nearest non-ul/ol/li ancestor),
        #                            saved here when the ul/ol is pushed
        #                            so <li> can read it directly instead
        #                            of walking back up the stack
        #   quote_depth -- int       blockquote nesting depth (1 = outermost),
        #                            clamped to BLOCKQUOTE_DEPTH_MAX; 0
        #                            means "not inside a blockquote"
        #   list_indent -- str       spaces a continuation line needs to
        #                            stay part of the current <li> --
        #                            "" outside any list. Combined with
        #                            quote_depth's "> " (in whichever
        #                            order they were actually nested)
        #                            by _write_boundary() for any line
        #                            that needs to restate it.
        #   list_indent_base -- str  list_indent from *outside* the
        #                            entire list-nesting chain (e.g.
        #                            from an enclosing <blockquote>) --
        #                            captured once where that chain
        #                            starts (depth 0 -> 1) and inherited
        #                            unchanged by every level nested
        #                            inside it after that. <li> adds
        #                            only its own marker's width on top
        #                            of *this*, not the immediately
        #                            enclosing list's full list_indent,
        #                            since that would double-count: a
        #                            nested marker's own leading spaces
        #                            (from _indent(depth)) already cover
        #                            every outer list level's width.
        #   emphasis    -- dict      each open "**" or "*" and the
        #                            block_seq it opened at
        #   emphasis_parent -- dict  frame around a redundant emphasis tag,
        #                            whose delimiter it shares; set only on
        #                            frames pushed by such a tag
        #   href        -- str|None  href of an enclosing <a> tag; set
        #                            only on frames pushed by <a>
        #   buffer      -- list[str] raw text accumulated inside a
        #                            code/pre/samp frame; only present
        #                            on frames pushed by those tags --
        #                            the matching close tag needs the
        #                            full text up front to size a
        #                            delimiter that cannot collide with
        #                            backticks already in the content
        # The root frame gives every child a complete set of settings.
        self._stack = [default_frame()]

    def _make_frame(self, tag, **overrides):
        """Create a frame from the current context."""

        # Use defaults only if a caller cleared the normal root frame.
        parent = self._stack[-1] if self._stack else default_frame()
        # Build the new frame by inheriting all context keys from the parent.
        # Callers pass **overrides to replace only the keys they need changed.
        frame = {
            "tag": tag,
            "do_store": parent["do_store"],
            "preserve_cr": parent["preserve_cr"],
            "list_type": parent["list_type"],
            "depth": parent["depth"],
            "counter": parent["counter"],
            "list_do_store": parent["list_do_store"],
            "quote_depth": parent["quote_depth"],
            "list_indent": parent["list_indent"],
            "list_indent_base": parent["list_indent_base"],
            "emphasis": parent["emphasis"],
        }

        # Apply caller-supplied overrides on top of the inherited defaults.
        frame.update(overrides)
        return frame

    def _indent(self, depth):
        """Return cached indentation for a list depth."""

        # Depth 1 is the outermost level and needs no indentation,
        # so shift by one: depth 1 -> index 0 (empty string).
        idx = max(depth - 1, 0)

        # Work against the shared per-instance indentation cache.
        cache = self._indent_cache

        # Extend the cache on demand -- each level adds two spaces.
        while len(cache) <= idx:
            cache.append(cache[-1] + "  ")

        return cache[idx]

    def _quote_prefix(self, depth):
        """Return the prefix for a quote depth."""

        # Clamp negative depths to zero (should not occur in practice).
        idx = max(depth, 0)

        # Work against the shared per-instance quote-prefix cache.
        cache = self._quote_prefix_cache

        # Extend the cache on demand -- each nesting level prepends "> ".
        while len(cache) <= idx:
            cache.append(_QuoteMarker(cache[-1] + "> "))

        return cache[idx]

    def _continuation_prefix(self, ctx):
        """Return the prefix that any continuation line must carry."""

        # Start with whatever list indentation this context inherited.
        prefix = ctx["list_indent"]

        # If we are inside a blockquote, append its ">" leader as well.
        if ctx["quote_depth"]:
            prefix += self._quote_prefix(ctx["quote_depth"])

        return prefix

    def _write_boundary(self, ctx, strong=False):
        """Append a line break or a nesting-aware paragraph break."""

        # Emphasis opened before this point does not reach the next block.
        self.block_seq += 1

        # Compute the prefix that any following line must carry.
        prefix = self._continuation_prefix(ctx)

        if not strong:
            # Weak boundary -- a single line break in the output.
            self._result.append(self.BLOCK_END)

            # Restate any active quote or list prefix so the next
            # content line opens inside the correct nesting context.
            # _finalize() drops it if that context closes first.
            if prefix:
                self._result.append(
                    _ParaBreak(
                        prefix,
                        in_quote=bool(ctx["quote_depth"]),
                        strong=False,
                    )
                )

            # The ordinary boundary is complete; nothing more to do.
            return

        # Strong boundary -- blank-line paragraph separation.
        if prefix:
            # Carry nesting context into the paragraph break so _finalize()
            # can restate it on the first line of the next paragraph.
            self._result.append(
                _ParaBreak(prefix, in_quote=bool(ctx["quote_depth"]))
            )

        else:
            # No active nesting -- use the cached bare paragraph break.
            self._result.append(self.PARA_BREAK)

    def _open_line_boundary(self, ctx, strong=False):
        """Start a block unless a structural marker owns the line."""

        if self._has_line_prefix():
            # A structural marker is already on the line -- suppress the
            # boundary so the block content follows it directly.
            return

        self._write_boundary(ctx, strong=strong)

    def _has_line_prefix(self):
        """Return whether a marker or restated prefix awaits its content."""

        last = self._result[-1] if self._result else None
        return isinstance(last, _Marker) or (
            isinstance(last, _ParaBreak) and not last.strong
        )

    def is_span_empty(self, ctx: dict[str, Any]) -> bool:
        """Return whether a link, heading or bold text has no text yet."""

        # A line break here would separate the Markdown from its text.
        return bool(self._result) and (
            self._result[-1] in self.LINE_OPENERS
            or (
                bool(ctx.get("emphasis_delim"))
                and self._content_seq == ctx["content_seq_at_open"]
            )
        )

    def is_strong_break(self, tag: str) -> bool:
        """Return whether ``tag`` is set apart by a blank line."""

        # A blank line would end an open link, so it gets a line break.
        return tag in self._PARA_LIKE_TAGS and not self._tag_open_counts.get(
            "a"
        )

    def take_trailing_breaks(self) -> list[Any]:
        """Remove and return the line breaks at the end of the output."""

        # Find where the text ends
        end = len(self._result)
        while end and (
            self._result[end - 1] == self.BLOCK_END
            or isinstance(self._result[end - 1], _ParaBreak)
        ):
            end -= 1

        # A code block, table or divider keeps its last line to itself.
        if end and self._result[end - 1].startswith(("```", "| ", "---")):
            return []

        # Hand back the breaks so they can follow the closing Markdown
        breaks = self._result[end:]
        del self._result[end:]
        return breaks

    def _emit(self, text: str, closing: bool = False) -> None:
        """Append content and advance the empty-span sequence counter."""

        self._result.append(text)

        # Each emission is a unique sequence point; comparing the counter
        # value at open-time vs. close-time reveals whether the frame was
        # empty without scanning the result buffer.
        self._content_seq += 1

        # Remember which block this text is in.  Markdown that closes a link
        # or emphasis belongs to the block of the text before it.
        if not closing:
            self.text_block_seq = self.block_seq

    def _push_frame(self, frame):
        """Push a frame, returning whether the depth limit accepted it.

        ``True`` means the frame and tag counter were stored. ``False`` means
        the depth cap rejected it. Delimiter-producing callers must emit only
        after a successful push or their Markdown would remain unmatched.
        """

        # Reject excessive nesting without emitting unmatched delimiters.
        if len(self._stack) >= MAX_FRAME_DEPTH:
            return False

        # Add the frame to the context stack.
        self._stack.append(frame)

        # Maintain a per-tag count of currently open frames so that
        # _pop_to() can reject unmatched closing tags in O(1).
        tag = frame["tag"]
        self._tag_open_counts[tag] = self._tag_open_counts.get(tag, 0) + 1

        return True

    def _pop_to(self, tag):
        """Pop through the nearest match and report whether one existed."""

        # Reject unmatched closing tags without scanning the stack
        if not self._tag_open_counts.get(tag):
            return False

        # Search backward for the nearest matching frame
        for i in range(len(self._stack) - 1, 0, -1):
            if self._stack[i]["tag"] == tag:
                # Keep tag counts synchronized with removed frames.
                for frame in self._stack[i:]:
                    self._tag_open_counts[frame["tag"]] -= 1

                del self._stack[i:]
                return True

        return False

    def _close_emphasis_frame(self, frame):
        """Close an emphasis frame, dropping it if it collected no content."""

        # Compare the global emission counter now vs. when the frame opened;
        # any difference means at least one _emit() was called inside the span.
        has_content = self._content_seq != frame.get(
            "content_seq_at_open", self._content_seq
        )

        if not has_content:
            # The span opened but collected nothing -- erase from the opening
            # delimiter onward so we do not emit an empty ** or * pair.
            del self._result[frame["emphasis_result_start"] :]
            return

        # Line breaks at the end belong after the closing delimiter, unless
        # the text spans several blocks and the emphasis has already ended.
        delim = frame["emphasis_delim"]
        breaks = (
            self.take_trailing_breaks()
            if frame["emphasis"][delim] == self.text_block_seq
            else []
        )

        # CommonMark requires that the closing delimiter not be preceded by
        # whitespace.  Relocate any trailing whitespace to after the delimiter.
        trailing = ""
        while self._result and type(self._result[-1]) is str:
            last = self._result[-1]
            rstripped = last.rstrip(self._ASCII_WHITESPACE)

            # This fragment has no trailing whitespace -- stop scanning.
            if rstripped == last:
                break

            # Accumulate trailing whitespace in front-to-back order.
            trailing = last[len(rstripped) :] + trailing

            if rstripped:
                # Replace the fragment with its trimmed version and stop.
                self._result[-1] = rstripped
                break

            # The entire fragment was whitespace -- remove it and keep going.
            self._result.pop()

        # Emit the closing delimiter (e.g. "**" or "*").
        self._emit(delim, closing=True)

        # Re-append any whitespace that was after the span content so it
        # falls outside the closed delimiter.
        if trailing:
            self._result.append(trailing)

        # Start the next block on its own line.
        self._result.extend(breaks)

    @staticmethod
    def _escape_cell_pipes(text):
        """Escape cell delimiters outside CommonMark code spans."""

        # Accumulate escaped fragments without rebuilding the output string.
        out = []

        # Initialize the single-pass scanner.
        i = 0
        n = len(text)

        # Index code delimiters before inspecting table separators.
        backtick_runs = commonmark_index_backtick_runs(text)

        while i < n:
            ch = text[i]

            # Keep escape pairs intact so a backslash-escaped "|" does not
            # trigger an extra escape on the next pass.
            if ch == "\\" and i + 1 < n:
                out.append(text[i : i + 2])
                i += 2
                continue

            if ch == "`":
                j = i
                # Measure the backtick run length.
                while j < n and text[j] == "`":
                    j += 1
                run = j - i

                # Find the matching closing run of the same length.
                close = commonmark_find_backtick_run(backtick_runs, j, run)
                if close is not None:
                    # Inside a code span, "|" is a literal character --
                    # copy the entire span verbatim without escaping.
                    out.append(text[i : close + run])
                    i = close + run
                    continue

                # No matching close -- not a code span; preserve the
                # raw backticks and let the outer Markdown renderer see them.
                out.append(text[i:j])
                i = j
                continue

            if ch == "|":
                # Outside code spans, "|" is a Markdown table delimiter --
                # escape it so it does not break the table structure.
                out.append("\\|")
                i += 1
                continue

            # All other characters are safe to pass through unchanged.
            out.append(ch)
            i += 1

        # Publish the escaped cell content.
        return "".join(out)

    def _close_cell_frame(self, frame):
        """Capture a completed table cell and store its text."""

        # Splice out all result tokens written since this cell was opened.
        start = frame["cell_result_start"]
        chunk = self._result[start:]
        del self._result[start:]

        if not frame["do_store"]:
            # This cell belongs to a suppressed or nested table -- discard it
            # so we do not emit empty cells or corrupt the outer table.
            return

        # Finalize the buffered tokens into a plain string and strip edges.
        text = "".join(self._finalize(chunk)).strip(self._ASCII_WHITESPACE)

        # CommonMark table cells must live on a single source line.
        # Collapse embedded newlines to spaces and then normalize runs.
        if "\n" in text:
            text = " ".join(text.split("\n"))
            text = self._CELL_WHITESPACE_RUN.sub(" ", text).strip(
                self._ASCII_WHITESPACE
            )

        # Escape cell delimiters except where code spans make them literal.
        if "|" in text:
            text = self._escape_cell_pipes(text)

        # Add the completed value to its enclosing row.
        self._stack[-1]["cells"].append(text)

    def _close_pre_frame(self, ctx, tag):
        """Render a completed code/pre/samp frame's buffered content."""

        # Join the buffered literal content
        content = "".join(ctx.get("buffer", ()))

        # Size the delimiter beyond any embedded backtick run
        run = self._longest_backtick_run(content)

        if tag == "code":
            # Inline code uses a delimiter wider than its content.
            # CommonMark requires padding around edge backticks.
            delim = "`" * (run + 1)
            pad = (
                " "
                if not content or content[0] == "`" or content[-1] == "`"
                else ""
            )

            self._emit(delim + pad + content + pad + delim)
            return

        # Fenced block -- widen the fence past the longest run of
        # backticks already present in the content
        fence = "`" * max(3, run + 1)

        # Restate list and quote prefixes on every fenced-block line.
        prefix = self._continuation_prefix(ctx)

        # Prefix every fenced line inside a list or quote
        if prefix:
            marker = (
                _QuoteMarker(prefix)
                if ctx["quote_depth"]
                else _ListIndent(prefix)
            )
            content = ("\n" + prefix).join(content.split("\n"))

        # Emit the opening fence and terminate its line.
        self._emit(fence)
        self._result.append(self.BLOCK_END)

        # Restate nesting before the code content
        if prefix:
            self._result.append(marker)

        # Emit the literal code body and terminate its final line.
        self._emit(content)
        self._result.append(self.BLOCK_END)

        # Restate nesting before the closing fence
        if prefix:
            self._result.append(marker)

        # Emit the closing fence and restore a block boundary.
        self._emit(fence)
        self._result.append(self.BLOCK_END)

    def _close_row_frame(self, frame):
        """Render a completed table row as a Markdown pipe-table line."""

        # Retrieve the cells collected while the row was open.
        cells = frame["cells"]

        if not cells:
            # An entirely empty row (no cells at all) is not useful -- drop it.
            return

        # Retrieve the enclosing table frame, if one exists.
        table = frame.get("table_frame")

        # The first row of a table is treated as the header row; CommonMark
        # requires a separator line of dashes ("---") immediately after it.
        is_header = table is None or table["table_rows"] == 0

        if table is not None:
            # Count this row so that subsequent rows know they are not headers.
            table["table_rows"] += 1

        # Use the restored parent context for row boundaries and prefixes.
        ctx = self._stack[-1]
        # Ensure the row starts on its own line within any active nesting.
        self._open_line_boundary(ctx, strong=False)
        # Emit the pipe-delimited cell values.
        self._emit("| " + " | ".join(cells) + " |")

        if is_header:
            # Emit the mandatory separator line beneath the header row.
            # Restate list or quote prefixes so it stays inside any nesting.
            self._write_boundary(ctx, strong=False)
            self._emit("| " + " | ".join(["---"] * len(cells)) + " |")

        if table is None:
            # A standalone row has no enclosing table to supply the trailing
            # paragraph boundary, so we must emit it here.
            self._write_boundary(ctx, strong=True)

    def _close_table_frame(self, table_frame=None):
        """Emit the paragraph boundary that follows a completed table."""

        parent = self._stack[-1]

        # Empty visible tables already received their only needed boundary.
        # Suppressed nested tables still need spacing inside their cell.
        if (
            table_frame is not None
            and not table_frame.get("table_rows")
            and table_frame.get("table_do_store")
        ):
            return

        if parent["do_store"]:
            # Separate the table from any following content with a blank line.
            self._write_boundary(parent, strong=True)

    def _close_stale_cell(self):
        """Close a stale cell hidden beneath malformed inline frames."""

        # Walk backward until a cell or its structural boundary is found.
        for i in range(len(self._stack) - 1, 0, -1):
            frame = self._stack[i]
            tag = frame["tag"]
            # A row or table boundary means no stale cell exists here.
            if tag in ("tr", "table"):
                return
            if tag in ("td", "th"):
                # Silently drop any interleaved inline frames above the cell.
                while len(self._stack) > i + 1:
                    # Remove the nearest orphaned inline frame.
                    orphan = self._stack[-1]

                    # Keep its open-tag counter synchronized.
                    self._tag_open_counts[orphan["tag"]] = max(
                        0,
                        self._tag_open_counts.get(orphan["tag"], 0) - 1,
                    )
                    self._stack.pop()
                # Finalize the cell before its sibling begins.
                self._pop_to(tag)
                self._close_cell_frame(frame)
                return

    def _close_stale_row(self):
        """Finalize an unterminated row before its table advances."""

        # A stale row always has a stale cell inside it -- close that first.
        self._close_stale_cell()

        # Inspect the frame exposed after closing any stale cell.
        top = self._stack[-1]

        # If the top of the stack is now a row frame, close it too.
        if top["tag"] == "tr":
            self._pop_to("tr")
            self._close_row_frame(top)

    def close(self):
        """Recover any frames left open at end-of-document, then finalize."""

        # Flush trailing text before closing frames so it stays inside them.
        HTMLParser.close(self)

        # HTML does not require all tags to be closed, so we walk the stack
        # top-down and synthesize the missing close events for each open frame.
        # Only frames that emit Markdown structure need explicit finalization;
        # list and blockquote frames just restore context silently via _pop_to.
        while len(self._stack) > 1:
            top = self._stack[-1]
            tag = top["tag"]

            # Remove the frame from the stack (and update open-tag counts).
            self._pop_to(tag)

            if top.get("emphasis_delim"):
                # Emphasis frame -- emit or drop the closing delimiter.
                self._close_emphasis_frame(top)

            elif tag in ("td", "th"):
                # Cell frame -- finalize and store its content.
                self._close_cell_frame(top)

            elif tag == "tr":
                # Row frame -- emit the pipe-table line.
                self._close_row_frame(top)

            elif tag == "table":
                # Table frame -- emit the trailing paragraph boundary.
                self._close_table_frame(top)

            elif tag in ("code", "pre", "samp") and top["do_store"]:
                # Preformatted frame -- emit the fenced code block.
                self._close_pre_frame(top, tag)

        # Hand off to the base converter to assemble the final output string.
        super().close()

    @staticmethod
    def _longest_backtick_run(text):
        """Return the longest consecutive backtick run."""

        # Track both the active run and the maximum observed width.
        longest = current = 0

        # Scan the content one character at a time
        for ch in text:
            if ch == "`":
                current += 1
                longest = max(longest, current)

            # Reset the active run on non-backtick content
            else:
                current = 0

        # Use the maximum to size a collision-free delimiter.
        return longest

    def _finalize(self, result):
        """Combine tokens into normalized Markdown lines."""

        # Track whether a line is waiting after a boundary.
        accum = None

        # Whether accum, so far, is composed only of marker fragments
        accum_is_marker = False

        # True when a marker absorbed a boundary without content.
        marker_boundary_passed = False

        # True when a complete line is waiting to be flushed.
        terminated = False

        # Set when a plain (no prefix at all) _ParaBreak has been seen since
        # accum was last extended with real content
        para_break_seen = False

        # Active list or quote prefix for the next paragraph line.
        para_break_prefix = None

        # Whether the active paragraph prefix belongs to a quote.
        para_break_in_quote = False

        # Whether a blank line belongs before the active prefix.
        para_break_strong = False

        # Set when a boundary arrives *after* the line was already terminated
        # -- i.e. anything beyond the single boundary that did the terminating.
        boundary_after_terminate = False

        for item in result:
            # Boundaries update state but do not immediately emit text.
            # Collect boundary state before flushing the current line
            if item == self.BLOCK_END or isinstance(item, _ParaBreak):
                if isinstance(item, _ParaBreak):
                    para_break_strong = para_break_strong or item.strong

                    # The latest break carries the current nesting context.
                    if item.prefix:
                        para_break_prefix = item.prefix
                        para_break_in_quote = item.in_quote

                    else:
                        para_break_seen = True
                        para_break_prefix = None
                        para_break_in_quote = False

                # Absorb boundaries until real content arrives.
                if accum is None:
                    continue

                # Keep an unused structural marker pending
                if accum_is_marker:
                    marker_boundary_passed = True
                    continue

                # Remember boundaries beyond the one ending this line. A
                # restated prefix belongs to the line that follows it.
                boundary_after_terminate = terminated and (
                    item == self.BLOCK_END or item.strong
                )

                terminated = True
                continue

            # Flush the previous line before adding new content.
            if terminated:
                if para_break_prefix is not None:
                    # A weak boundary only moves to the next line
                    if not para_break_strong:
                        sep = "\n"

                    # Keep blank lines inside an active quote
                    elif para_break_in_quote:
                        blank = para_break_prefix.rstrip(
                            self._ASCII_WHITESPACE
                        )
                        sep = "\n" + blank + "\n"

                    # Lists use an ordinary blank paragraph line
                    else:
                        sep = "\n\n"

                elif para_break_seen:
                    sep = "\n\n"

                # Fall back to a single line break
                else:
                    sep = "\n"

                # Emit the completed line with its chosen separator.
                yield accum.rstrip(self._ASCII_WHITESPACE) + sep

                # Seed the next line with any active list or quote prefix.
                if para_break_prefix is not None:
                    accum = (
                        _QuoteMarker(para_break_prefix)
                        if para_break_in_quote
                        else _ListIndent(para_break_prefix)
                    )
                    accum_is_marker = True
                    marker_boundary_passed = boundary_after_terminate

                else:
                    accum = None
                    accum_is_marker = False
                    marker_boundary_passed = False

                # Reset state gathered for the completed line
                terminated = False
                para_break_seen = False
                para_break_prefix = None
                para_break_in_quote = False
                para_break_strong = False
                boundary_after_terminate = False

            if accum is not None:
                # Determine whether this token is generated structure.
                item_is_marker = isinstance(item, _Marker)
                if (
                    marker_boundary_passed
                    and accum_is_marker
                    and item_is_marker
                ):
                    # A new marker after the old one sat through a boundary
                    # unused -- start over with this one
                    accum = item
                    accum_is_marker = True

                else:
                    # Append ordinary content to the pending line.
                    accum += item
                    accum_is_marker = accum_is_marker and item_is_marker

                marker_boundary_passed = False

            else:
                # Seed a new line with this token
                accum = item
                accum_is_marker = isinstance(item, _Marker)
                para_break_seen = False
                para_break_prefix = None
                para_break_in_quote = False
                para_break_strong = False

        # Flush the final content line without adding another newline.
        if accum is not None and not accum_is_marker:
            yield accum.rstrip(self._ASCII_WHITESPACE)

    def _escape_line_start(self, content):
        """Escape text that could become block syntax."""

        # Look for an ordered-list marker
        ordered = self._ORDERED_MARKER_RE.match(content)
        if ordered:
            # Escape just the '.', not the digits themselves
            dot = ordered.end() - 1
            return content[:dot] + "\\" + content[dot:]

        # Escape an unordered-list marker
        if self._BULLET_MARKER_RE.match(content):
            return "\\" + content

        # Ignore surrounding whitespace while checking the full line
        trimmed = content.strip(self._ASCII_WHITESPACE)

        # Escape thematic breaks and setext underlines
        if trimmed and self._THEMATIC_BREAK_RE.match(trimmed):
            idx = content.index(trimmed[0])
            return content[:idx] + "\\" + content[idx:]

        # Leave ordinary line starts unchanged.
        return content

    def handle_data(self, data, *args, **kwargs):
        """Store escaped text for the current context."""

        # Read all text-handling flags from the active frame.
        ctx = self._stack[-1]

        # Ignore text inside suppressed containers.
        if not ctx["do_store"]:
            return

        # Preserve literal whitespace inside code blocks
        if ctx["preserve_cr"]:
            # Buffer raw text so the closing delimiter can be sized safely.
            ctx["buffer"].append(data)
            return

        # Preserve deliberate non-breaking spaces even at block boundaries.
        if not data.strip() and "\xa0" in data:
            self._emit("\xa0")
            return

        # Collapse ordinary whitespace outside preformatted content.
        content = self.WS_TRIM.sub(" ", data)

        # Drop indentation-only text around block boundaries.
        if not content.strip() and (
            not self._result
            or self._result[-1] == self.BLOCK_END
            or self._result[-1] in self.LINE_OPENERS
            or isinstance(self._result[-1], (_Marker, _ParaBreak))
        ):
            return

        # A second space after a list marker would move the item's text over,
        # and a nested list would no longer line up beneath it.
        if self._result and isinstance(self._result[-1], _ListMarker):
            content = content.lstrip(self._ASCII_WHITESPACE)

        # Detect text that begins a fresh Markdown source line.
        is_line_start = (
            not self._result
            or self._result[-1] == self.BLOCK_END
            or isinstance(self._result[-1], (_Marker, _ParaBreak))
            or (
                type(self._result[-1]) is str
                and self._result[-1].endswith("\n")
            )
        )

        # Escape Markdown punctuation in ordinary text.
        content = self.MARKDOWN_ESCAPE.sub(r"\\\1", content)

        if is_line_start:
            # Prevent plain text from becoming a Markdown block
            content = self._escape_line_start(content)

        # A redundant tag shares the delimiter of the frame around it.
        ctx = ctx.get("emphasis_parent", ctx)

        # Keep leading whitespace outside an emphasis delimiter.
        if ctx.get("emphasis_delim") and not ctx["emphasis_started"]:
            stripped = content.lstrip(self._ASCII_WHITESPACE)

            # Move leading whitespace before the opening delimiter
            if stripped != content:
                leading = content[: len(content) - len(stripped)]
                delim = self._result.pop()
                self._result.append(leading)
                self._result.append(delim)
                content = stripped

            if not content:
                # The close handler removes an empty span.
                return

            # Mark the emphasis span as started
            ctx["emphasis_started"] = True

        # Append the final escaped fragment to the output stream.
        self._emit(content)

    def handle_starttag(self, tag, attrs):
        """Handle an opening HTML tag."""

        # Capture the parent context before opening another frame.
        ctx = self._stack[-1]

        # Treat nested tags inside preformatted content as literal text.
        if ctx["preserve_cr"]:
            return

        # Track list type, depth, and numbering.

        if tag in ("ul", "ol"):
            # CommonMark ordered lists default to one.
            counter = 1

            if tag == "ol":
                # Read an optional starting number from ordered lists.
                start_attr = next((v for k, v in attrs if k == "start"), None)
                if start_attr is not None:
                    with contextlib.suppress(TypeError, ValueError):
                        # Markdown list markers cannot represent negative
                        # values.
                        counter = max(0, int(start_attr))

            # Prepare the list-specific state inherited by its items.
            overrides = {
                "do_store": False,
                "list_type": tag,
                "depth": min(ctx["depth"] + 1, LIST_DEPTH_MAX),
                "counter": (counter if tag == "ol" else None),
            }

            # Only refresh list_do_store when this is the outermost list (its
            # parent isn't itself a ul/ol).
            if ctx["tag"] not in ("ul", "ol"):
                overrides["list_do_store"] = ctx["do_store"]

            # Capture indentation once at the start of a nested list chain.
            if ctx["depth"] == 0:
                overrides["list_indent_base"] = ctx["list_indent"]

            # A direct child list continues its parent item without a break.
            if ctx["do_store"] and ctx["tag"] != "li":
                self._open_line_boundary(ctx, strong=True)

            # Open the list frame and suppress whitespace-only text nodes.
            self._push_frame(self._make_frame(tag, **overrides))
            return

        # Emit a list marker and enable item content.

        if tag == "li":
            # An item value resets numbering for it and following siblings.
            if ctx["list_type"] == "ol" and ctx["counter"] is not None:
                # Read an optional per-item numbering override.
                value_attr = next((v for k, v in attrs if k == "value"), None)
                if value_attr is not None:
                    with contextlib.suppress(TypeError, ValueError):
                        # Match the non-negative <ol start> constraint.
                        ctx["counter"] = max(0, int(value_attr))

            # Indent scales with nesting depth (depth 1 = no indent), capped at
            # LIST_DEPTH_MAX
            indent = self._indent(ctx["depth"])

            if ctx["list_type"] == "ol" and ctx["counter"] is not None:
                # Render the current ordered-list number.
                marker_text = "{}{}. ".format(indent, ctx["counter"])

            else:
                # Render a bullet for unordered or malformed list items.
                marker_text = "{}- ".format(indent)

            # Tag the marker as converter-generated structure
            marker = _ListMarker(marker_text)

            # Re-enable storage, unless something outside the list itself (e.g.
            # <head>) is suppressing content
            do_store = ctx["list_do_store"]

            # Snapshot content state for constant-time empty-item detection.
            # Gate marker emission on the return value: at MAX_FRAME_DEPTH
            # the frame is discarded and we must not append the marker,
            # otherwise there is nothing to pop it on </li>.
            if not self._push_frame(
                self._make_frame(
                    tag,
                    do_store=do_store,
                    content_seq_at_open=self._content_seq,
                    # Where the item begins, used when removing an empty one.
                    item_result_start=len(self._result),
                    list_indent=(
                        ctx["list_indent_base"] + " " * len(marker_text)
                    ),
                )
            ):
                return

            if do_store:
                # Reuse a pending quote or list marker on this line.
                if not self._has_line_prefix():
                    self._result.append(self.BLOCK_END)

                    # Emphasis opened before the item does not reach into it.
                    self.block_seq += 1

                    # Restate an enclosing quote prefix
                    if ctx["quote_depth"]:
                        self._result.append(
                            self._quote_prefix(ctx["quote_depth"])
                        )

                self._result.append(marker)
            return

        # Extend a pending quote/list marker, or begin a fresh quoted line.

        if tag == "blockquote":
            # Clamp quote depth to keep generated prefixes bounded
            depth = min(ctx["quote_depth"] + 1, BLOCKQUOTE_DEPTH_MAX)

            # Open a frame carrying the increased quote depth.
            # Gate marker emission on the return value: at MAX_FRAME_DEPTH
            # the frame is discarded and we must not append a _QuoteMarker,
            # otherwise there is nothing to pop it on </blockquote>.
            new_frame = self._make_frame(tag, quote_depth=depth)
            if not self._push_frame(new_frame):
                return

            if ctx["do_store"]:
                last = self._result[-1] if self._result else None

                # Extend an existing quote prefix
                if isinstance(last, _QuoteMarker) or (
                    isinstance(last, _ParaBreak) and last.in_quote
                ):
                    if depth > ctx["quote_depth"]:
                        self._result.append(_QuoteMarker("> "))

                elif self._has_line_prefix():
                    self._result.append(self._quote_prefix(depth))

                # Separate a quote from preceding text.
                elif isinstance(last, str):
                    self._write_boundary(ctx, strong=True)

                    if depth > ctx["quote_depth"]:
                        self._result.append(_QuoteMarker("> "))

                # Emit the prefix directly at the start of a context.
                else:
                    self._result.append(
                        _QuoteMarker(
                            ctx["list_indent"] + self._quote_prefix(depth)
                        )
                    )
            return

        # Table section tags are transparent.

        if tag == "table":
            # Markdown cannot represent a table nested inside a cell.
            nested_in_cell = bool(
                self._tag_open_counts.get("td")
                or self._tag_open_counts.get("th")
            )

            # Separate a representable table from preceding content.
            if ctx["do_store"] and not nested_in_cell:
                self._open_line_boundary(ctx, strong=True)

            self._push_frame(
                self._make_frame(
                    tag,
                    do_store=False,
                    # Nested table cells remain suppressed.
                    table_do_store=(
                        False if nested_in_cell else ctx["do_store"]
                    ),
                    table_rows=0,
                )
            )
            return

        if tag == "tr":
            # Finalize a malformed, unterminated previous row first.
            self._close_stale_row()

            # Capture the table or container that owns the new row.
            row_ctx = self._stack[-1]

            # Remember whether this row belongs to a real table frame.
            is_table = row_ctx["tag"] == "table"

            self._push_frame(
                self._make_frame(
                    tag,
                    do_store=False,
                    cells=[],
                    # A stray row becomes a standalone one-row table.
                    table_frame=(row_ctx if is_table else None),
                    table_do_store=(
                        row_ctx["table_do_store"]
                        if is_table
                        else row_ctx["do_store"]
                    ),
                )
            )
            return

        if tag in ("td", "th"):
            # Finalize an unterminated previous cell first.
            self._close_stale_cell()

            # Capture the row expected to own the new cell.
            cell_ctx = self._stack[-1]

            if cell_ctx["tag"] == "tr":
                # Record where this cell's buffered output begins.
                self._push_frame(
                    self._make_frame(
                        tag,
                        do_store=cell_ctx["table_do_store"],
                        cell_result_start=len(self._result),
                        # Emphasis around the table does not reach the cell.
                        emphasis={},
                    )
                )
                return
            # No enclosing <tr> -- this isn't really a table cell (e.g. a stray
            # <td> with no surrounding table structure at all).

        # Buffer preformatted content until its closing tag.

        if tag in ("code", "pre", "samp"):
            # Preserve raw whitespace until the matching closing tag.
            self._push_frame(
                self._make_frame(tag, preserve_cr=True, buffer=[])
            )

        # Resume text capture inside the document body.

        elif tag == "body":
            # The document body always resumes visible text capture.
            self._push_frame(self._make_frame(tag, do_store=True))

        # Suppress content inside ignored containers.

        elif tag in self.IGNORE_TAGS:
            # Ignored containers inherit context but disable text storage.
            self._push_frame(self._make_frame(tag, do_store=False))

        # Do not emit Markdown markers for suppressed content.

        if not ctx["do_store"]:
            return

        # Start block-level content on the correct boundary.
        if tag in self.BLOCK_TAGS and not (
            tag in self._PARA_LIKE_TAGS and self.is_span_empty(ctx)
        ):
            self._open_line_boundary(ctx, strong=self.is_strong_break(tag))

        # Emit Markdown syntax for the current tag.

        if tag == "br":
            # CommonMark needs two trailing spaces for a visible hard break.
            self._emit("  \n" + self._continuation_prefix(ctx))

        elif tag == "hr":
            # A void <hr> supplies its own boundaries; the leading blank line
            # prevents it from becoming a setext heading.
            self._open_line_boundary(ctx, strong=True)
            self._emit("---")
            self._result.append(self.BLOCK_END)

        elif tag == "h1":
            # Render a level-one ATX heading marker.
            self._emit("# ")

        elif tag == "h2":
            # Render a level-two ATX heading marker.
            self._emit("## ")

        elif tag == "h3":
            # Render a level-three ATX heading marker.
            self._emit("### ")

        elif tag == "h4":
            # Render a level-four ATX heading marker.
            self._emit("#### ")

        elif tag == "h5":
            # Render a level-five ATX heading marker.
            self._emit("##### ")

        elif tag == "h6":
            # Render a level-six ATX heading marker.
            self._emit("###### ")

        # Open an emphasis frame for bold or italic content
        elif tag in ("strong", "b", "em", "i"):
            # A frame validates closing tags and relocates edge whitespace.
            delim = "**" if tag in ("strong", "b") else "*"

            if ctx["emphasis"].get(delim) == self.block_seq:
                # The text is already bold or italic.  Another delimiter would
                # end that span instead of nesting inside of it.
                self._push_frame(
                    self._make_frame(
                        tag,
                        emphasis_parent=ctx.get("emphasis_parent", ctx),
                    )
                )
                return

            # Emit a delimiter only when its frame passed the depth limit.
            if self._push_frame(
                self._make_frame(
                    tag,
                    emphasis_delim=delim,
                    emphasis_started=False,
                    content_seq_at_open=self._content_seq,
                    # Exact delimiter index used when removing an empty span.
                    emphasis_result_start=len(self._result),
                    emphasis={**ctx["emphasis"], delim: self.block_seq},
                )
            ):
                # Buffer the opening delimiter for the matching close tag.
                self._result.append(delim)

        # Open a Markdown link when an href is available
        elif tag == "a":
            # Keep the target on a frame so nested label markup is included.
            href = next(
                (v for k, v in attrs if k == "href"),
                None,
            )

            # Sanitize the destination before emitting Markdown
            if href is not None:
                # Remove controls that browsers ignore during URL parsing.
                href = self._HREF_CONTROL_CHARS.sub("", href)

                # Strip all leading/trailing whitespace, including Unicode
                # space characters that would otherwise bypass scheme checks.
                href = href.strip()

                # Extract an explicit URI scheme when one is present.
                scheme = self._HREF_SCHEME.match(href)

                # Neutralize schemes that can execute or expose local content
                if (
                    scheme
                    and scheme.group(1).lower() in self._UNSAFE_HREF_SCHEMES
                ):
                    # Preserve link shape while neutralizing unsafe targets.
                    href = "#"

            if href is not None:
                # Angle destinations safely contain parentheses.
                safe_href = self.HREF_ESCAPE.sub(r"\\\1", href)
                target = "<{}>".format(safe_href)

                # Store the target only when its frame passes the depth limit.
                if self._push_frame(self._make_frame(tag, href=target)):
                    # Frame accepted: begin the CommonMark link label.
                    self._emit("[")

    def handle_endtag(self, tag):
        """Handle a closing HTML tag."""

        # Capture context before any pop so do_store and any buffered code/pre
        # content can still be read for this closing tag
        ctx = self._stack[-1]

        if tag == "a":
            # Find the href stored in the nearest <a> frame
            href = None

            # Search backward for the matching anchor
            for frame in reversed(self._stack):
                if frame["tag"] == "a":
                    href = frame.get("href")
                    break

            self._pop_to(tag)

            # Bare or suppressed anchors do not create link frames.
            if href is not None:
                # Line breaks at the end belong after the link.
                breaks = self.take_trailing_breaks()

                # Complete the Markdown link
                self._emit("](" + href + ")", closing=True)
                self._result.extend(breaks)

            return

        # Track list type, depth, and numbering.

        if tag in ("ul", "ol"):
            # Ignore a list closer that has no corresponding open frame.
            if not self._pop_to(tag):
                return

            # Continue rendering in the restored parent context.
            parent = self._stack[-1]

            if parent["do_store"]:
                self._write_boundary(parent, strong=parent["tag"] != "li")
            return

        # Emit a list marker and enable item content.

        if tag == "li":
            # A stray closing tag with no open <li> anywhere on the stack is
            # a no-op -- nothing below should run against an unrelated frame.
            if not self._tag_open_counts.get(tag):
                return

            # Locate the actual li frame -- the top frame may be an unclosed
            # child (e.g. <em> inside <li>text<em>bold</li>).
            li_frame = next(
                (f for f in reversed(self._stack) if f["tag"] == "li"),
                ctx,
            )

            # Empty items are dropped and do not advance ordered-list
            # numbering.
            has_content = li_frame[
                "do_store"
            ] and self._content_seq != li_frame.get(
                "content_seq_at_open", self._content_seq
            )

            # Block boundary closes the item content -- only if the item
            # actually emitted a marker and text to go with it.
            if has_content:
                self._result.append(self.BLOCK_END)

            elif li_frame["do_store"]:
                # Remove the unused marker so it cannot join the next text.
                del self._result[li_frame["item_result_start"] :]

            # Pop the li frame (and any unclosed children above it).
            self._pop_to(tag)

            # The enclosing list is exposed after the item frame is removed.
            parent = self._stack[-1]

            # Increment numbering only for items that emitted content
            if parent["list_type"] == "ol" and has_content:
                parent["counter"] += 1

            return

        # Track blockquote depth and emit its prefix.
        if tag == "blockquote":
            # Restore the quote's parent context -- a stray closing tag with
            # no open <blockquote> anywhere on the stack is a no-op.
            if not self._pop_to(tag):
                return
            # Continue rendering in the restored outer context.
            parent = self._stack[-1]

            if parent["do_store"]:
                self._write_boundary(parent, strong=True)
            return

        # Close only matching table frames; ignore stray closing tags.

        if tag in ("td", "th"):
            # Ignore stray cell closers instead of emitting a block boundary.
            if ctx["tag"] == tag:
                # Remove the frame before storing its value on the row.
                self._pop_to(tag)
                self._close_cell_frame(ctx)
            return

        elif tag == "tr":
            # Recover any cell left open by malformed HTML
            self._close_stale_cell()
            row_ctx = self._stack[-1]

            if row_ctx["tag"] == "tr":
                # Remove the row before rendering it in the parent context.
                self._pop_to(tag)
                self._close_row_frame(row_ctx)
            return

        elif tag == "table":
            # Recover any row left open by malformed HTML
            self._close_stale_row()
            table_ctx = self._stack[-1]

            if table_ctx["tag"] == "table":
                # Remove the table before emitting its trailing boundary.
                self._pop_to(tag)
                self._close_table_frame(table_ctx)
            return

        # Buffer preformatted content until its closing tag.

        if tag in ("code", "pre", "samp"):
            # Render only the matching preformatted frame
            if ctx["do_store"] and ctx["tag"] == tag:
                self._close_pre_frame(ctx, tag)

            # Restore the context that preceded the preformatted element.
            self._pop_to(tag)
            return

        # Do not emit Markdown markers for suppressed content.

        if not ctx["do_store"] or ctx["preserve_cr"]:
            if tag == "body" or tag in self.IGNORE_TAGS:
                self._pop_to(tag)
            return

        # Paragraph-like tags strongly separate following bare text.
        if tag in self.BLOCK_TAGS:
            self._write_boundary(ctx, strong=self.is_strong_break(tag))

        if tag in ("strong", "b", "em", "i"):
            # Only a matching emphasis frame emits a closing delimiter.
            if ctx["tag"] == tag:
                self._pop_to(tag)
                if ctx.get("emphasis_delim"):
                    self._close_emphasis_frame(ctx)
            return

        # Pop frames created by container tags.

        if tag == "body" or tag in self.IGNORE_TAGS:
            # Restore storage flags inherited from the enclosing frame.
            self._pop_to(tag)


class HTMLTagReducer(HTMLParser):
    """Rewrite HTML so it only uses a small set of tags.

    This holds the parts every reducer shares. A subclass sets the class
    attributes below and handles its own extra tags in ``_start()``,
    ``_end()`` and ``_text()``, passing anything else back up here.

    - Tags in ``INLINE_MAP`` are written as the tag they map to.
    - Headings become bold text on their own line.
    - List items become "- " (or "1. ") lines and table rows become
      lines with cells split by " | ".
    - Images are replaced by their alt text.
    - Anything inside a ``SKIP_TAGS`` tag is hidden.
    - Any other tag is dropped and only its text is kept.
    - Every opened tag is closed, so the result is always balanced.
    """

    # Source tag -> the tag written in its place
    INLINE_MAP: dict[str, str] = {}

    # Tags written as bold text on a line of their own
    HEADINGS: tuple[str, ...] = ("h1", "h2", "h3", "h4", "h5", "h6")

    # Tags whose content is never shown
    SKIP_TAGS: tuple[str, ...] = ("script", "style")

    # Page and block tags; whitespace written right after one only lays
    # out the HTML source, so its line breaks are not kept
    LAYOUT_TAGS: tuple[str, ...] = (
        "html",
        "head",
        "body",
        "meta",
        "link",
        "base",
        "title",
        "p",
        "div",
        "br",
        "hr",
        "blockquote",
        "pre",
        "ul",
        "ol",
        "li",
        "table",
        "thead",
        "tbody",
        "tfoot",
        "tr",
        "td",
        "th",
    )

    # What a line break looks like in the output
    LINE_BREAK = "\n"

    # Characters swapped in text before it is escaped (str.translate)
    TEXT_MAP: dict[int, str] = {}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)

    def reset(self) -> None:
        """Clear the parser and every piece of reducer state."""
        # HTMLParser calls this from __init__, and reduce() calls it again
        # so an instance can be reused.
        super().reset()

        # The rewritten message, one piece at a time
        self.out: list[str] = []

        # Open output tags as (source tag, written tag) pairs
        self.open_tags: list[tuple[str, str]] = []

        # Open counts allow quick membership checks.
        self.open_count: Counter[str] = Counter()

        # One entry per open list; a number for numbered lists, else None
        self.lists: list[Optional[int]] = []

        # Depth of tags whose content is hidden
        self.skip = 0

        # Number of cells written on the current table row
        self.cells = 0

        # True when the last tag seen was a layout, heading or hidden tag
        self.after_layout = False

    def _line(self) -> None:
        """Start a new line unless we are already on an empty one."""
        if self.out and self.out[-1] != self.LINE_BREAK:
            self.out.append(self.LINE_BREAK)

    def _open(self, source: str, tag: str, attrs: str = "") -> None:
        """Write a supported tag and remember it so it gets closed."""
        self.out.append(f"<{tag}{attrs}>")
        self.open_tags.append((source, tag))
        self.open_count[source] += 1

    def _close(self, source: str) -> None:
        """Close ``source`` and anything opened after it."""
        # Ignore a closing tag that was never opened
        if not self.open_count[source]:
            return

        while True:
            opened, tag = self.open_tags.pop()
            self.open_count[opened] -= 1
            self.out.append(f"</{tag}>")
            if opened == source:
                break

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, Optional[str]]]
    ) -> None:
        """Hide skipped tags; hand every other tag to ``_start()``."""
        # Remember whether whitespace that follows only lays out the source
        self.after_layout = (
            tag in self.LAYOUT_TAGS
            or tag in self.HEADINGS
            or tag in self.SKIP_TAGS
        )

        if tag in self.SKIP_TAGS:
            # Hide everything until this tag closes
            self.skip += 1
            return

        self._start(tag, dict(attrs))

    def _start(self, tag: str, values: dict[str, Optional[str]]) -> None:
        """Write the markup for an opening tag.

        - ``values`` holds the tag's attributes by name.
        """
        if tag in self.INLINE_MAP:
            self._open(tag, self.INLINE_MAP[tag])

        elif tag in self.HEADINGS:
            # Headings are bold text on their own line
            self._line()
            self._open(tag, "b")

        elif tag in ("ul", "ol"):
            # Lists always begin on a new line
            self._line()
            self.lists.append(1 if tag == "ol" else None)

        elif tag == "li":
            # Each list item is its own line with a bullet or number
            self._line()
            number = self.lists[-1] if self.lists else None

            # Indent by nesting depth, capped so very deep nesting can
            # not make the output grow out of control
            depth = min(len(self.lists), LIST_DEPTH_MAX)
            indent = "  " * max(0, depth - 1)
            if number is None:
                self.out.append(f"{indent}- ")

            else:
                self.out.append(f"{indent}{number}. ")
                self.lists[-1] = number + 1

        elif tag == "tr":
            # Each table row is its own line
            self._line()
            self.cells = 0

        elif tag in ("td", "th"):
            # Separate the cells of a row
            if self.cells:
                self.out.append(" | ")

            self.cells += 1

        elif tag == "img" and values.get("alt"):
            # Images cannot be shown; keep their description
            self.out.append(escape(values["alt"], quote=False))

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, Optional[str]]]
    ) -> None:
        """Treat ``<br />`` style tags like their opening tag."""
        if tag in ("br", "hr", "img"):
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        """Show content again after a skipped tag; else call ``_end()``."""
        # Remember whether whitespace that follows only lays out the source
        self.after_layout = (
            tag in self.LAYOUT_TAGS
            or tag in self.HEADINGS
            or tag in self.SKIP_TAGS
        )

        if tag in self.SKIP_TAGS:
            # Show content again once the hidden tag closes
            self.skip = max(0, self.skip - 1)
            return

        self._end(tag)

    def _end(self, tag: str) -> None:
        """Close a tag and end its line when it needs one."""
        # Close any supported tag this one opened
        self._close(tag)

        if tag in ("ul", "ol") and self.lists:
            # Leave this list
            self.lists.pop()

        if tag in self.HEADINGS or tag in ("ul", "ol", "li", "tr"):
            # These end their line
            self._line()

    def handle_data(self, data: str) -> None:
        """Write text unless it sits inside a skipped tag."""
        if not self.skip:
            self._text(data)

    def _text(self, data: str) -> None:
        """Write text, keeping the line breaks written inside it."""
        if self.after_layout and not data.strip():
            # Whitespace after a layout tag only lays out the HTML source;
            # between inline tags (</b>\n<b>) its line breaks are kept
            self._write(HTML_NEWLINE_RE.sub(" ", data))
            return

        pos = 0
        for match in HTML_NEWLINE_RE.finditer(data):
            self._write(data[pos : match.start()])
            pos = match.end()

            # Count the line breaks, with "\r\n" counting once
            breaks = (
                match.group().replace("\r\n", "\n").replace("\r", "\n")
            ).count("\n")
            if not self.out or self.out[-1] == self.LINE_BREAK:
                # A tag already ended this line, or nothing is written yet
                breaks -= 1

            self.out.extend([self.LINE_BREAK] * max(0, breaks))

        self._write(data[pos:])

    def _write(self, data: str) -> None:
        """Write one stretch of text with its special characters escaped."""
        if not self.out or self.out[-1] == self.LINE_BREAK:
            # Do not start a new line with a space
            data = data.lstrip()

        if data:
            self.out.append(escape(data.translate(self.TEXT_MAP), quote=False))

    def reduce(self, html: str) -> str:
        """Return ``html`` rewritten with only the supported tags."""
        # Start clean so nothing from an earlier call leaks in
        self.reset()
        self.feed(html)
        self.close()

        # Drop line breaks and spaces left at the very end
        while self.out and (
            self.out[-1] == self.LINE_BREAK or not self.out[-1].strip()
        ):
            self.out.pop()

        # Close any tag still open so the message stays balanced
        while self.open_tags:
            self.out.append(f"</{self.open_tags.pop()[1]}>")

        return "".join(self.out)
