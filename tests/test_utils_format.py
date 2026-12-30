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

from html import unescape
from time import process_time

import pytest

from apprise import Apprise, NotifyBase, NotifyFormat
from apprise.utils.format import (
    html_adjust,
    html_tag_adjust,
    markdown_adjust,
    smart_split,
)


def test_smart_split_prefers_newlines_over_spaces_and_punctuation():
    """
    Newlines should win even if there are spaces and punctuation before the
    limit.
    """
    text = "line1\nline2 line3. line4"
    # Long enough to include the newline and some of the next line
    limit = 12

    chunks = smart_split(text, limit, body_format=NotifyFormat.TEXT)

    # First chunk should end immediately after the newline
    assert chunks[0] == "line1\n"
    # Nothing lost
    assert "".join(chunks) == text


def test_smart_split_leading_whitespace():
    """A boundary in the whitespace that opens a window is skipped."""
    # The first window ends between the CR and LF of a line break, so the
    # second window opens with the LF
    text = "a" * 9 + "\r\n" + "b" * 15
    chunks = smart_split(text, 10, body_format=NotifyFormat.TEXT)
    assert chunks == ["a" * 9 + "\r", "\n" + "b" * 9, "b" * 6]
    assert "".join(chunks) == text

    # A word that fills the window exactly, followed by a space
    text = "a" * 10 + " " + "b" * 15
    chunks = smart_split(text, 10, body_format=NotifyFormat.TEXT)
    assert chunks == ["a" * 10, " " + "b" * 9, "b" * 6]
    assert "".join(chunks) == text


def test_smart_split_prefers_spaces_over_hard_split():
    """
    When there are no newlines, split on the last space/tab before falling back
    to a hard character-limit split.
    """
    text = "word1 word2 word3"
    # Force a split between word2 and word3
    limit = 12  # "word1 word2 " is 12 characters

    chunks = smart_split(text, limit, body_format=NotifyFormat.TEXT)

    assert chunks == ["word1 word2 ", "word3"]
    assert "".join(chunks) == text


def test_smart_split_can_split_after_punctuation_plus_whitespace():
    """
    Exercise the punctuation+whitespace pattern. In practice this collapses
    to the same split point as the last space, but we verify the behaviour.
    """
    text = "Hello world. Again"
    # Force the split around ". "

    # "Hello world. " is 13 characters
    limit = 13

    chunks = smart_split(text, limit, body_format=NotifyFormat.TEXT)

    # First chunk should end at the space after the period
    assert chunks[0] == "Hello world. "
    assert chunks[1] == "Again"
    assert "".join(chunks) == text


def test_smart_split_avoids_splitting_inside_html_entity() -> None:
    """
    In HTML mode we must not end a chunk in the middle of '&...;'.

    We do NOT assert exact chunk values. Instead we assert:
    - TEXT mode can split inside the entity.
    - HTML mode never has a chunk that contains '&' without a matching ';'
      after it in the same chunk.
    """
    text = "1234&nbsp;5678"
    limit = 8  # without adjustment, we would cut inside '&nbsp;'

    # Plain text mode: allowed to split anywhere
    chunks_text = smart_split(text, limit, body_format=NotifyFormat.TEXT)
    assert "".join(chunks_text) == text

    # Sanity: in TEXT mode we *do* split inside the entity
    assert any(
        "&" in chunk and ";" not in chunk[chunk.find("&") :]
        for chunk in chunks_text
    )

    # HTML mode: entity-aware
    chunks_html = smart_split(text, limit, body_format=NotifyFormat.HTML)
    assert "".join(chunks_html) == text

    # If a chunk contains '&', it must also contain the terminating ';'
    # for that entity within the same chunk.
    for chunk in chunks_html:
        idx = chunk.find("&")
        if idx == -1:
            continue
        semi = chunk.find(";", idx + 1)
        assert semi != -1, f"Chunk ends inside HTML entity: {chunk!r}"


def test_smart_split_html_uses_converted_spaces_and_breaks() -> None:
    """Text converted to HTML is split between words and lines.

    The conversion writes spaces, tabs and new lines as ``&nbsp;``,
    ``&emsp;`` and ``<br/>``, so none of them are left to split at.
    """
    chunks = smart_split(
        "disk&nbsp;is&emsp;almost&nbsp;full",
        24,
        body_format=NotifyFormat.HTML,
    )
    assert chunks == ["disk&nbsp;is&emsp;", "almost&nbsp;full"]

    # The last one that fits is used
    chunks = smart_split(
        "disk&nbsp;is almost&nbsp;full", 24, body_format=NotifyFormat.HTML
    )
    assert chunks == ["disk&nbsp;is ", "almost&nbsp;full"]

    # A line break is preferred over a space
    for br in ("<br/>", "<br>", "<BR />"):
        chunks = smart_split(
            f"line&nbsp;1{br}line&nbsp;2",
            24,
            body_format=NotifyFormat.HTML,
        )
        assert chunks == [f"line&nbsp;1{br}", "line&nbsp;2"]

    # Never produce a chunk made of leading blanks only
    chunks = smart_split(
        "<br/>&nbsp;abcdefghijklmnopqrst", 20, body_format=NotifyFormat.HTML
    )
    assert chunks == ["<br/>&nbsp;abcdefghi", "jklmnopqrst"]

    # They have no special meaning outside of HTML
    chunks = smart_split("disk&nbsp;is", 11, body_format=NotifyFormat.TEXT)
    assert chunks == ["disk&nbsp;i", "s"]


def test_smart_split_html_blanks_in_attribute() -> None:
    """A tag stays whole when a quoted value holds a break or a space."""
    tag = '<i title="one<br/>two&nbsp;three">'
    chunks = smart_split(
        f"some text {tag}end</i>", 41, body_format=NotifyFormat.HTML
    )
    assert chunks == ["some text ", f"{tag}end</i>"]


def test_split_text_sent_as_html() -> None:
    """Plain text sent to an HTML service keeps its words whole."""
    sent = []

    class HtmlNotification(NotifyBase):
        title_maxlen = 0
        body_maxlen = 60
        request_rate_per_sec = 0
        notify_format = NotifyFormat.HTML

        def url(self, *args, **kwargs):
            return "html://"

        def send(self, body, title="", **kwargs):
            sent.append(body)
            return True

    body = "Backup of photos failed: disk <sda1> is full\nCheck the server"
    aobj = Apprise()
    aobj.add(HtmlNotification(overflow="split"))
    assert aobj.notify(body=body, body_format=NotifyFormat.TEXT)

    assert len(sent) > 1
    assert all(len(chunk) <= 60 for chunk in sent)

    # No word is shared between two messages
    words = [
        word
        for chunk in sent
        for word in unescape(chunk.replace("<br/>", " ")).split()
    ]
    assert words == body.split()


def test_smart_split_avoids_splitting_inside_markdown_link() -> None:
    """
    In MARKDOWN mode, do not split inside [text](url).

    We only require that the full [link](...) lies in a single chunk and that
    any '[' appearing in a chunk has a matching ')' in that same chunk.
    """
    link = "[link](https://example.com)"
    text = "AAAA" + link
    limit = len(link)

    chunks = smart_split(text, limit, body_format=NotifyFormat.MARKDOWN)
    assert "".join(chunks) == text

    # Entire link must be contained in one chunk
    assert any(link in chunk for chunk in chunks)

    # If a chunk has '[', it must also contain its closing ')'
    for chunk in chunks:
        idx = chunk.find("[")
        if idx == -1:
            continue
        semi = chunk.find(")", idx + 1)
        assert semi != -1, f"Markdown link was split inside chunk: {chunk!r}"


def test_smart_split_avoids_splitting_inside_markdown_image() -> None:
    """
    In MARKDOWN mode, do not split inside the [alt](url) of an image.

    The implementation currently splits "AAAA![alt](...)" as:
      - "AAAA!"
      - "[alt](...)"
    which is acceptable, as the [alt](url) part is kept intact.
    """
    image = "![alt](https://example.com/image.png)"
    text = "AAAA" + image
    limit = len(image)

    chunks = smart_split(text, limit, body_format=NotifyFormat.MARKDOWN)
    assert "".join(chunks) == text

    inner = "[alt](https://example.com/image.png)"

    # The [alt](...) portion must appear fully within a single chunk
    assert any(inner in chunk for chunk in chunks)

    # As with links, any '[' in a chunk must have its matching ')' within
    # the same chunk so we never split inside the [alt](url) part.
    for chunk in chunks:
        idx = chunk.find("[")
        if idx == -1:
            continue
        semi = chunk.find(")", idx + 1)
        assert semi != -1, f"Markdown image was split inside chunk: {chunk!r}"


def test_smart_split_empty_and_none_input() -> None:
    """
    Empty / None input should be returned as a single-element list unchanged.
    """
    assert smart_split("", 10, body_format=NotifyFormat.TEXT) == [""]
    assert smart_split("", 0, body_format=NotifyFormat.TEXT) == [""]
    assert smart_split("content", 0, body_format=NotifyFormat.TEXT) == [""]
    # None short-circuits before len() is called
    assert smart_split(None, 10, body_format=NotifyFormat.TEXT) == [""]


def test_smart_split_html_entity_exact_boundary() -> None:
    """
    Splitting exactly at an HTML entity boundary should not shift the split
    point (no need to "fix up" a perfectly aligned boundary).
    """
    text = "AAAA&nbsp;BBBB"
    limit = len("AAAA&nbsp;")  # split exactly after the entity

    chunks = smart_split(text, limit, body_format=NotifyFormat.HTML)

    # We expect the entity to remain whole in the first chunk
    assert chunks == ["AAAA&nbsp;", "BBBB"]
    assert "".join(chunks) == text


def test_smart_split_before_markdown_link_closer() -> None:
    """Keep the closing parenthesis with its link in the next chunk."""
    prefix = "See:"
    link = "[docs](https://example.com)"
    text = prefix + link
    limit = len(text) - 1

    chunks = smart_split(text, limit, body_format=NotifyFormat.MARKDOWN)

    assert chunks == [prefix, link]


@pytest.mark.parametrize(
    "link",
    [
        # Brackets inside the label
        "[a[b]c](https://example.com/x_(v))",
        r"[a\[b](https://example.com/x_(v))",
        "[a`[`b](https://example.com/x_(v))",
        "[`` [ ` ``](https://example.com/x)",
        # An image used as the label
        "[![i](https://example.com/i.png)](https://example.com/x)",
        # Spaces in the label, before the title and around the address
        "[a b](https://example.com/ACME_(tool))",
        "![a b](https://example.com/x.png (My title))",
        "[a b]( https://example.com/x )",
        # A "<" further into the address is allowed
        "[a](https://example.com/x<y)",
    ],
)
def test_smart_split_keeps_whole_link(link) -> None:
    """A link that fits in one message is never cut."""
    text = "Build:" + link
    for limit in range(len(link), len(text)):
        chunks = smart_split(text, limit, body_format=NotifyFormat.MARKDOWN)
        assert chunks == ["Build:", link]


@pytest.mark.parametrize(
    "text",
    [
        # The address has a space, an open parenthesis or no end
        "Hi:[x](some text here)",
        "Hi:[x](a(b )",
        "Hi:[x](abcdefghijkl",
        "Hi:[x](a 'title' b)",
        # The <address> is never finished
        "Hi:[x](<unfinished)",
    ],
)
def test_smart_split_ignores_broken_link(text) -> None:
    """Text that only looks like a link is split like any other text."""
    # There is room for all of it after "Hi:", so only its syntax matters
    limit = len(text) - len("Hi:")
    chunks = smart_split(text, limit, body_format=NotifyFormat.MARKDOWN)
    assert chunks[0] != "Hi:"
    assert "".join(chunks) == text


@pytest.mark.parametrize(("depth", "kept"), [(32, True), (33, False)])
def test_smart_split_address_depth(depth, kept) -> None:
    """An address may nest 32 parentheses, and no more."""
    link = "[x](" + "(" * depth + ")" * depth + ")"
    chunks = smart_split(
        "Hi:" + link, len(link), body_format=NotifyFormat.MARKDOWN
    )
    assert (chunks == ["Hi:", link]) is kept


@pytest.mark.parametrize(
    "link", ["[a b](u_(v))", "![a b](u_(v))", "<http://u|a b>"]
)
def test_smart_split_link_opens_message(link) -> None:
    """A link that opens a message and fits is not cut at its space."""
    chunks = smart_split(
        link + "more", len(link), body_format=NotifyFormat.MARKDOWN
    )
    assert chunks == [link, "more"]


def test_smart_split_link_after_blanks() -> None:
    """A link that follows only blanks does not leave an empty message."""
    text = "  [a b](u)more"
    chunks = smart_split(text, 10, body_format=NotifyFormat.MARKDOWN)
    assert chunks == ["  [a b](u)", "more"]

    # Without room for the blanks and the link, there is still some text
    chunks = smart_split(text, 9, body_format=NotifyFormat.MARKDOWN)
    assert all(chunk.strip() for chunk in chunks)
    assert "".join(chunks) == text


@pytest.mark.parametrize("first", ["[a](<u`>)", "[a](u`)", '[a](u"`")'])
def test_smart_split_backtick_in_address(first) -> None:
    """A backtick in an address is not paired with one in the next label."""
    link = "[b`[`c](v)"
    text = first + link
    for limit in range(len(link), len(text)):
        chunks = smart_split(text, limit, body_format=NotifyFormat.MARKDOWN)
        assert chunks == [first, link]


@pytest.mark.parametrize(
    "line",
    [
        "`",
        "\t`",
        "\r`",
        "\x0b`\x0c",
        "\x1c`",
        "\u2028`",
        "# `",
        "- `",
        "> `",
        "    `",
    ],
)
@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r", "\n\n", " \n \n"])
def test_smart_split_backtick_on_any_line(newline, line) -> None:
    """A lone backtick is handled on any kind of line, and no text is lost."""
    text = newline.join([line, "[a b](u)", line, "", line, "[c d](v)"])
    for limit in range(1, len(text) + 1):
        chunks = smart_split(text, limit, body_format=NotifyFormat.MARKDOWN)
        assert "".join(chunks) == text
        assert all(0 < len(chunk) <= limit for chunk in chunks)


def test_smart_split_link_ends_with_paragraph() -> None:
    """A blank line ends a link, but a single line break does not."""
    link = '[x](u\n"T")'
    chunks = smart_split(
        link + "more", len(link), body_format=NotifyFormat.MARKDOWN
    )
    assert chunks == [link, "more"]

    for blank in ("\n\n", "\n \n", "\r\n\r\n"):
        text = f'[x](u{blank}"T")more'
        chunks = smart_split(
            text, len(text) - 4, body_format=NotifyFormat.MARKDOWN
        )
        assert chunks == [f"[x](u{blank}", '"T")more']

        # The same goes for a blank line in the label
        text = f"Hi:[a{blank}b](url)"
        chunks = smart_split(
            text, len(text) - 3, body_format=NotifyFormat.MARKDOWN
        )
        assert chunks == [f"Hi:[a{blank}", "b](url)"]

    # Windows line endings do not make a line break look like a blank line
    link = '[x](u\r\n"T")'
    chunks = smart_split(
        link + "more", len(link), body_format=NotifyFormat.MARKDOWN
    )
    assert chunks == [link, "more"]


def test_smart_split_autolink_before_chat_link() -> None:
    """A closed autolink is not joined to the Chat link after it."""
    text = "<https://a>\n<https://b|B>more"
    chunks = smart_split(text, 25, body_format=NotifyFormat.MARKDOWN)
    assert chunks == ["<https://a>\n", "<https://b|B>more"]


def test_smart_split_code_below_heading() -> None:
    """A backtick in a heading is not paired with one in the text below."""
    link = "[a b](u_(v))"
    text = f"# it`s:{link}\nit`s"
    chunks = smart_split(text, 14, body_format=NotifyFormat.MARKDOWN)
    assert chunks == ["# it`s:", link + "\n", "it`s"]


@pytest.mark.parametrize("in_bytes", [True, False])
@pytest.mark.parametrize("first_limit", [-3, 0, 1])
def test_smart_split_tiny_first_limit(first_limit, in_bytes) -> None:
    """The first chunk holds one character when it has almost no room."""
    chunks = smart_split(
        "\u00e9abc", 5, NotifyFormat.MARKDOWN, in_bytes, first_limit
    )
    assert chunks == ["\u00e9", "abc"]


def test_smart_split_link_fits_in_bytes() -> None:
    """A link is measured in bytes when the limit is in bytes."""
    link = "[\u00e9 \u00e9](u)"
    text = "Hi:" + link + "more"

    # The link is 8 characters, which take 10 bytes
    chunks = smart_split(text, 10, NotifyFormat.MARKDOWN, in_bytes=True)
    assert chunks == ["Hi:", link, "more"]

    # It is cut at its space when it is too long for one message
    chunks = smart_split(text, 9, NotifyFormat.MARKDOWN, in_bytes=True)
    assert chunks[0] == "Hi:[\u00e9 "


@pytest.mark.parametrize("prefix", ["- ", "# ", "> ", "1. "])
def test_smart_split_code_label_in_block(prefix) -> None:
    """Code in a list, heading or quote may hold a bracket."""
    link = "[a `[` b](https://example.com/x_(v))"
    chunks = smart_split(
        prefix + link, len(link), body_format=NotifyFormat.MARKDOWN
    )
    assert chunks == [prefix, link]


@pytest.mark.parametrize(
    ("text", "first"),
    [
        # The "!" is escaped, so it is not part of the link
        (r"Hi:\![label](https://e.com)", r"Hi:\!"),
        # The backslash is escaped, so this is an image
        (r"Hi:\\![label](https://e.com)", r"Hi:\\"),
    ],
)
def test_smart_split_escaped_bang(text, first) -> None:
    """An escaped ``!`` stays with the text before the link."""
    chunks = smart_split(text, 24, body_format=NotifyFormat.MARKDOWN)
    assert chunks == [first, text[len(first) :]]


@pytest.mark.parametrize("opener", ["[", "!["])
def test_smart_split_nested_links(opener) -> None:
    """Links inside links do not add many short messages."""
    body = opener * 4000 + "x" + "](u)" * 4000
    limit = 1000
    chunks = smart_split(body, limit, body_format=NotifyFormat.MARKDOWN)
    assert "".join(chunks) == body

    # Keeping a link whole can add a message, but never one per link
    assert len(chunks) <= 2 * (len(body) // limit + 1)


def test_markdown_adjust_address_out_of_reach() -> None:
    """An address that starts where the search ends is not looked at."""
    text = "ab[cd](https://example.com)"
    assert markdown_adjust(text, window_start=0, split_at=4, limit=2) == 4


def test_smart_split_image_in_long_link() -> None:
    """An image is kept whole when the link around it is too long."""
    image = "![i](https://example.com/i.png)"
    text = f"[abc{image}](https://example.com/{'x' * 40})"
    chunks = smart_split(text, 33, body_format=NotifyFormat.MARKDOWN)
    assert chunks[0] == "[abc"
    assert chunks[1].startswith(image)


def test_smart_split_stray_backtick() -> None:
    """Backticks in two paragraphs do not hide the link between them."""
    link = "[a](https://example.com/x_(v))"
    text = f"it`s:{link}\n\nit`s"
    chunks = smart_split(text, 33, body_format=NotifyFormat.MARKDOWN)
    assert chunks == ["it`s:", link + "\n\n", "it`s"]


@pytest.mark.parametrize(
    "unit",
    [
        "[a](",
        "[a](<",
        '[a](x "',
        "[a]('x '",
        "(",
        "\\(",
        "[`",
        "[a](b ",
        "[a](b)",
    ],
)
def test_smart_split_many_links_fast(unit) -> None:
    """Splitting a message full of links or half links stays fast."""
    body = "[a](" + unit * (100_000 // len(unit))
    start = process_time()
    chunks = smart_split(body, 50_000, body_format=NotifyFormat.MARKDOWN)
    elapsed = process_time() - start

    # This takes a small part of a second.  It would take minutes if every
    # link was searched for all the way to the end of the message.
    assert elapsed < 5.0
    assert "".join(chunks) == body


def test_smart_split_ignores_later_link() -> None:
    """Text in brackets is not joined to a link that comes after it."""
    text = "Hi:[x]done(yes)" + "a" * 28 + "[link](https://example.com)"

    # The first piece is filled up instead of stopping before "[x]"
    chunks = smart_split(text, 35, body_format=NotifyFormat.MARKDOWN)
    assert chunks[0] == text[:35]
    assert "".join(chunks) == text


def test_smart_split_keeps_image_bang() -> None:
    """Keep an image's leading ``!`` in the same chunk as its label."""
    prefix = "See:"
    image = "![logo](https://example.com/a.png)"
    text = prefix + image

    # Split inside the address, and right before the closing parenthesis
    for limit in (len(image), len(text) - 1):
        chunks = smart_split(text, limit, body_format=NotifyFormat.MARKDOWN)
        assert chunks == [prefix, image]


def test_smart_split_markdown_link_exact_boundary() -> None:
    """
    Splitting exactly after a Markdown link should not cause any adjustment.
    """
    link = "[link](https://example.com)"
    tail = " TAIL"
    text = link + tail
    limit = len(link)  # split immediately after ')'

    chunks = smart_split(text, limit, body_format=NotifyFormat.MARKDOWN)

    # First chunk is exactly the link, second is the remainder
    assert chunks[0] == link
    assert "".join(chunks) == text

    # Sanity: the link itself is not split across chunks
    assert any(link in chunk for chunk in chunks)


def test_smart_split_whitespace_priority_with_tabs_and_newlines() -> None:
    """
    Exercise newline vs space/tab priority with a mix of whitespace.
    """
    text = "word1\tword2\nword3"

    # Case 1: window ends just before the newline, so only tab is visible.
    limit_without_newline = text.index("\n")  # position of '\n'
    chunks_no_nl = smart_split(
        text, limit_without_newline, body_format=NotifyFormat.TEXT
    )
    # First chunk should end after the tab, since that is the last space/tab
    assert chunks_no_nl[0] == "word1\t"
    assert "".join(chunks_no_nl) == text

    # Case 2: window includes the newline; newline should win over tab.
    limit_with_newline = text.index("\n") + 1
    chunks_with_nl = smart_split(
        text, limit_with_newline, body_format=NotifyFormat.TEXT
    )
    # First chunk should now end after the newline
    assert chunks_with_nl[0] == "word1\tword2\n"
    assert "".join(chunks_with_nl) == text


def test_smart_split_very_short_limit() -> None:
    """
    Very small limits should still split deterministically without loss.
    """
    text = "ABC"
    chunks = smart_split(text, 1, body_format=NotifyFormat.TEXT)

    # One character per chunk
    assert chunks == ["A", "B", "C"]
    assert "".join(chunks) == text


def test_smart_split_very_long_limit() -> None:
    """
    Very large limits (>= len(text)) should return a single chunk.
    """
    text = "A short message for testing"
    chunks = smart_split(text, 10_000, body_format=NotifyFormat.TEXT)

    assert chunks == [text]
    assert "".join(chunks) == text


def test_html_adjust_guard_paths_and_no_entity() -> None:
    """
    Cover the early-return guard in html_adjust and the path where there is
    no '&' at all in the search window.
    """
    text = "abcdef"

    # split_at <= window_start -> early-return unchanged
    assert html_adjust(text, window_start=2, split_at=2) == 2

    # split_at beyond the end of the text -> early-return unchanged
    assert (
        html_adjust(text, window_start=0, split_at=len(text) + 5)
        == len(text) + 5
    )

    # No '&' in window, nothing to adjust
    assert html_adjust(text, window_start=0, split_at=3) == 3


def test_html_adjust_inside_and_at_boundary_of_entity() -> None:
    """
    Exercise the path where html_adjust moves the split back to '&' when the
    split falls inside an entity, and the path where the split is exactly at
    the entity boundary and should not move.
    """
    text = "1234&nbsp;5678"
    # indexes: 0..3 '1234', 4 '&', 5 'n', 6 'b', 7 's', 8 'p', 9 ';', 10 '5'...

    # Split inside '&nbsp;' (at index 8) -> move back to '&' (index 4)
    assert html_adjust(text, window_start=0, split_at=8) == 4

    # Split exactly after the ';' (index 10) -> already outside entity
    assert html_adjust(text, window_start=0, split_at=10) == 10


def test_markdown_adjust_guard_and_no_construct() -> None:
    """
    Cover the guard in markdown_adjust and the case where there is no
    '[' or '!' in the window.
    """
    text = "plain text"

    # split_at <= window_start -> early-return unchanged
    assert markdown_adjust(text, window_start=4, split_at=4) == 4

    # split_at past the end -> early-return unchanged
    assert (
        markdown_adjust(text, window_start=0, split_at=len(text) + 3)
        == len(text) + 3
    )

    # No markdown constructs -> nothing to adjust
    assert markdown_adjust(text, window_start=0, split_at=5) == 5


def test_markdown_adjust_inside_construct_moves_to_start() -> None:
    """
    Exercise the positive path in markdown_adjust where the split lands
    inside a [text](url) construct and the function moves the split
    back to the start of the construct.

    The forward scan is capped at split_at + (split_at - window_start) + 1
    to prevent O(n^2) work on adversarial input (see
    test_markdown_adjust_dos_cap). This means split_at must be at least half
    the link length so the cap reaches the closing ')'.  Realistic splits from
    smart_split() always satisfy this because the following applies for any
    link that fits in a single chunk:
        split_at - window_start >= limit >= link_length // 2
    """
    link = "[link](https://example.com)"
    # Choose a split point in the latter half of the link so the symmetric
    # forward-scan cap (split_at + window_size) reaches the closing ')'.
    split_at = len(link) // 2  # index 13, inside "ps://example.com"
    adjusted = markdown_adjust(link, window_start=0, split_at=split_at)

    # Should move back to the '[' at index 0
    assert adjusted == 0


def test_markdown_adjust_inside_angle_bracket_construct() -> None:
    """Exercise the <URL|label> angle-bracket path in markdown_adjust.

    When a split point lands ANYWHERE inside a '<url|label>' construct (as
    used by Slack mrkdwn and Google Chat), the function must move it back to
    the opening '<'.  This covers three sub-cases:

      (a) Split in the label portion (after the pipe).
      (b) Split exactly on the pipe character.
      (c) Split in the URL portion (before the pipe) -- previously the pipe
          search stopped at split_at so no pipe was found; the fix extends
          the search to forward_end so this case is now also protected.
    """
    # A Slack/Google Chat anchor -- '<' at 0, '|' at 21, '>' at 31.
    text = "<https://example.com|click here>"
    pipe_pos = text.index("|")  # == 20

    # (a) Split a few characters after the pipe, inside the label portion.
    split_at = pipe_pos + 3
    adjusted = markdown_adjust(text, window_start=0, split_at=split_at)
    # Should move back to the '<' at index 0.
    assert adjusted == 0

    # Split right at the closing '>' -- still inside the construct.
    split_at2 = text.index(">")
    adjusted2 = markdown_adjust(text, window_start=0, split_at=split_at2)
    # Also moves back to '<'.
    assert adjusted2 == 0

    # (b) Split exactly ON the '|' separator.
    split_on_pipe = pipe_pos
    assert markdown_adjust(text, 0, split_on_pipe) == 0

    # (c) Split inside the URL portion (before '|').
    # The pipe search now extends to forward_end, not just to split_at.
    # forward_end = min(32, 17 + 17 + 1) = 32, which covers '>' at 31.
    # Both pipe (20) and '>' (31) are within range; the construct is detected
    # and the split moves to '<' at 0.
    split_in_url = pipe_pos - 3  # index 17, inside "example.com"
    assert markdown_adjust(text, 0, split_in_url) == 0

    # Same scenario with a preamble before '<' so the move is actually
    # useful -- '<' is no longer at window_start so smart_split would
    # keep the adjusted position (not reset it).
    # "<" at 4, "|" at 24, ">" at 35 in the prefixed string.
    prefixed = "pre " + text
    split_in_url2 = 20  # index 20, inside "example.com", before '|' at 24
    # forward_end = min(36, 20+20+1) = 36 > 35 ('>').
    assert markdown_adjust(prefixed, 0, split_in_url2) == 4  # '<' position

    # When split_at is so small that forward_end doesn't reach the pipe,
    # the construct is undetectable and the split falls through unchanged.
    # forward_end = min(32, 5 + 5 + 1) = 11 < pipe_pos(20), so no pipe found.
    # Even if we detected the '<' at 0, moving the split there would equal
    # window_start so smart_split() would reset it anyway -- no net change.
    split_too_small = 5
    assert markdown_adjust(text, 0, split_too_small) == split_too_small

    # '<' and '|' are both found, but split_at is past the closing '>'
    # so the condition angle_start_idx < split_at <= angle_end_idx is
    # False -- the function returns the split point unchanged.
    split_past_end = len(text)
    assert markdown_adjust(text, 0, split_past_end) == split_past_end


def test_markdown_adjust_dos_cap() -> None:
    """markdown_adjust forward scan is capped to O(window_size).

    An adversarial body of repeated unterminated '[' openers must not
    cause O(n^2) work.  We verify the cap by checking that a large body
    produces the same split position as a small one (the cap does not
    change the output for well-formed constructs within the window).
    """
    # 1 MB of repeated '[broken ' with no closing ')'.
    body = "[broken " * 128_000
    limit = 80
    start = process_time()
    chunks = smart_split(body, limit, body_format=NotifyFormat.MARKDOWN)
    elapsed = process_time() - start

    # This takes a small part of a second (the DoS took ~14 s before the
    # cap), so there is plenty of room for a slow computer.
    assert elapsed < 5.0
    # All chunks must be non-empty and re-join to the original.
    assert all(chunks)
    assert "".join(chunks) == body


def test_smart_split_markdown_guard_split_at_start_is_reset() -> None:
    """Cover smart_split guard 'if split_at <= start: split_at = orig_split'.

    We force markdown_adjust to move the split back to the window start
    (link_start_idx == start == 0), then verify smart_split resets to the
    original split so progress is still made and chunks join back to the
    original text.

    The link "[link](url)" is 11 chars.  With limit=7 the first hard split
    lands at index 7 (inside the URL).  The forward-scan cap is
    7 + (7 - 0) + 1 = 15, which is > 10 (position of ")"), so markdown_adjust
    finds the closer and moves split to link_start_idx=0.  Since 0 == start,
    smart_split resets to orig_split=7 and emits the next chunk from there.
    """
    text = "[link](url)"  # 12 chars; ")" at index 11
    limit = 7  # hard split at 7 (inside url); cap = 15 > 11 so ")" is found

    chunks = smart_split(text, limit, body_format=NotifyFormat.MARKDOWN)

    # We should never get stuck; all chunks must be non-empty.
    assert len(chunks) >= 2
    assert all(chunks)

    # Re-joining all chunks must restore the original text.
    assert "".join(chunks) == text


def test_markdown_adjust_image_bang_opener_path() -> None:
    """Cover the '!' opener path in markdown_adjust."""
    # Bang found, but no '[' after it, so the fallback path is taken.
    text = "AAAAAA![b](c)"
    assert markdown_adjust(text, window_start=0, split_at=7) == 6

    # Stray '!' not followed by '[' -- bang found but condition is False;
    # no link construct detected, split point returned unchanged.
    text2 = "hello!world"
    assert markdown_adjust(text2, window_start=0, split_at=6) == 6


def test_smart_split_uses_punctuation_branch_on_rare_whitespace() -> None:
    """
    When punctuation is followed by rare whitespace (vertical tab / form feed)
    and there are no spaces/tabs/newlines, we should use the punctuation
    + whitespace split branch.
    """
    vt = "\x0b"  # vertical tab
    text = f"Hello.{vt}World"
    # Window includes 'Hello.' and the VT
    limit = len("Hello.") + 1

    chunks = smart_split(text, limit, body_format=NotifyFormat.TEXT)

    assert "".join(chunks) == text
    # We expect the first chunk to end after the rare whitespace
    assert chunks[0] == f"Hello.{vt}"
    assert chunks[1] == "World"


def test_smart_split_keeps_markdown_escape() -> None:
    """A hard split never strands an escaping backslash."""

    # The hard split would land between "\" and ">"; it moves back one.
    text = "x" * 19 + "\\>quoted"
    chunks = smart_split(text, 20, body_format=NotifyFormat.MARKDOWN)
    assert chunks == ["x" * 19, "\\>quoted"]

    # An escaped backslash ("\\") is a complete pair, so it may end a chunk.
    text = "x" * 18 + "\\\\" + "y" * 5
    chunks = smart_split(text, 20, body_format=NotifyFormat.MARKDOWN)
    assert chunks == ["x" * 18 + "\\\\", "y" * 5]

    # Three backslashes leave the last one unpaired, so it moves on.
    text = "x" * 17 + "\\\\\\" + ">yy"
    chunks = smart_split(text, 20, body_format=NotifyFormat.MARKDOWN)
    assert chunks == ["x" * 17 + "\\\\", "\\>yy"]

    # When the pair cannot fit at all, splitting still makes progress.
    chunks = smart_split("\\>\\>", 1, body_format=NotifyFormat.MARKDOWN)
    assert "".join(chunks) == "\\>\\>"

    # Plain text has no escapes, so the hard split is left alone.
    text = "x" * 19 + "\\>quoted"
    chunks = smart_split(text, 20, body_format=NotifyFormat.TEXT)
    assert chunks[0] == "x" * 19 + "\\"


def test_smart_split_never_cuts_inside_html_tag() -> None:
    """A split landing inside an HTML tag moves before its "<"."""

    text = "x" * 10 + ' <a href="u" title="t t">link</a>'
    chunks = smart_split(text, 25, body_format=NotifyFormat.HTML)
    assert "".join(chunks) == text
    assert chunks[0] == "x" * 10 + " "
    assert chunks[1].startswith('<a href="u" title="t t">')

    # A closed tag before the split is left alone.
    assert html_tag_adjust("<b>x</b> yy", 0, 9) == 9

    # A tag opening the chunk ends the chunk right after its ">".
    assert html_tag_adjust('<a title="t t">x', 0, 10, 16) == 15

    # When that tag does not fit, the split is left where it was.
    assert html_tag_adjust('<a title="t t">x', 0, 10, 12) == 10
    assert html_tag_adjust('<a title="t t', 0, 10) == 10

    # Guard paths return the split unchanged.
    assert html_tag_adjust("abc", 2, 2) == 2
    assert html_tag_adjust("abc", 0, 10) == 10


def test_smart_split_ignores_quoted_gt_in_html_tag() -> None:
    """A ">" inside a quoted attribute value does not end the tag."""

    for tag in ('<a title="1 > 0">', "<a title='1 > 0'>"):
        text = "hello " + tag + "link</a> world"
        start = text.index(tag)
        end = start + len(tag)
        for limit in range(len(tag), len(text) + 1):
            chunks = smart_split(text, limit, body_format=NotifyFormat.HTML)
            assert "".join(chunks) == text

            # No piece may end inside the tag
            pos = 0
            for chunk in chunks:
                pos += len(chunk)
                assert not start < pos < end

    # A split inside the tag moves before it, even past a quoted ">"
    assert html_tag_adjust('ab <a title="1 > 0">x', 0, 16) == 3

    # A tag opening the chunk ends after its real ">"
    assert html_tag_adjust('<a title="1 > 0">x', 0, 12) == 17

    # An unclosed quote or tag never ends
    assert html_tag_adjust('<a title="1 > 0', 0, 12) == 12
    assert html_tag_adjust("ab <b", 0, 5) == 3


def test_smart_split_unbalanced_html_quotes_are_fast() -> None:
    """Unbalanced attribute quotes keep HTML splitting linear."""

    for body in ('<a title="' * 20000, "<a title='" * 20000):
        start = process_time()
        chunks = smart_split(body, 100, body_format=NotifyFormat.HTML)
        elapsed = process_time() - start
        assert "".join(chunks) == body
        assert elapsed < 5.0


def test_smart_split_keeps_long_html_entity() -> None:
    """smart_split never cuts inside the longest HTML5 named entity."""
    entity = "&CounterClockwiseContourIntegral;"
    text = "x" * 20 + entity + "y" * 20
    for limit in range(len(entity) + 1, len(text)):
        chunks = smart_split(text, limit, NotifyFormat.HTML)
        assert any(entity in chunk for chunk in chunks)
        assert "".join(chunks) == text


def test_smart_split_in_bytes():
    """A limit in bytes never cuts a character in half."""
    # Letters of 1, 2, 3 and 4 bytes
    text = "aя备🎉" * 20
    for limit in range(1, 30):
        chunks = smart_split(text, limit, NotifyFormat.TEXT, in_bytes=True)
        assert "".join(chunks) == text
        # A limit below 4 still has to let one emoji through
        assert all(len(c.encode("utf-8")) <= max(limit, 4) for c in chunks)

    # Natural boundaries are still preferred
    assert smart_split(
        "один два три", 15, NotifyFormat.TEXT, in_bytes=True
    ) == ["один ", "два три"]
    # Plain ASCII is split as before
    assert smart_split("a" * 7, 5, NotifyFormat.TEXT, in_bytes=True) == [
        "a" * 5,
        "aa",
    ]
