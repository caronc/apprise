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

# To use this plugin, you need to first access https://api.telegram.org
# You need to create a bot and acquire it's Token Identifier (bot_token)
#
# Basically you need to create a chat with a user called the 'BotFather'
# and type: /newbot
#
# Then follow through the wizard, it will provide you an api key
# that looks like this:123456789:alphanumeri_characters
#
# For each chat_id a bot joins will have a chat_id associated with it.
# You will need this value as well to send the notification.
#
# Log into the webpage version of the site if you like by accessing:
#    https://web.telegram.org
#
# You can't check out to see if your entry is working using:
#    https://api.telegram.org/botAPI_KEY/getMe
#
#    Pay attention to the word 'bot' that must be present infront of your
#    api key that the BotFather gave you.
#
#  For example, a url might look like this:
#    https://api.telegram.org/bot123456789:alphanumeric_characters/getMe
#
# Development API Reference::
#  - https://core.telegram.org/bots/api
from contextlib import ExitStack
from html import escape
from json import dumps, loads
from json.decoder import JSONDecodeError
import os
import re
from typing import Any, Optional, Union

import requests

from ..apprise_attachment import AppriseAttachment
from ..attachment.base import AttachBase
from ..common import (
    NotifyFormat,
    NotifyImageSize,
    NotifyType,
    PersistentStoreMode,
)
from ..conversion import (
    COMMONMARK_ESCAPABLE,
    HTMLTagReducer,
    commonmark_decode_backslash_escapes,
    commonmark_emphasis_run,
    commonmark_find_backtick_run,
    commonmark_headings_to_bold,
    commonmark_index_backtick_runs,
    commonmark_match_emphasis,
    commonmark_new_scan_budget,
    commonmark_pick_emphasis_sentinel,
    commonmark_scan_angle_dest,
    commonmark_scan_autolink_dest,
    commonmark_scan_paren_dest,
)
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.json import requests_json_payload
from ..utils.parse import parse_bool, parse_list, validate_regex
from ..utils.templates import TemplateType, apply_template
from .base import NotifyBase

TELEGRAM_IMAGE_XY = NotifyImageSize.XY_256

# A Telegram album carries between 2 and 10 photos and/or videos.
# Source: https://core.telegram.org/bots/api#sendmediagroup
TELEGRAM_MEDIA_GROUP_MIN = 2
TELEGRAM_MEDIA_GROUP_MAX = 10

# Telegram's upload limits.  Photos can be up to 10 MB and every other
# file up to 50 MB.
# Source: https://core.telegram.org/bots/api#sending-files
TELEGRAM_PHOTO_MAX_BYTES = 10000000
TELEGRAM_FILE_MAX_BYTES = 50000000

# Chat ID is required
# If the Chat ID is positive, then it's addressed to a single person
# If the Chat ID is negative, then it's targeting a group
# We can support :topic (an integer) if specified as well
IS_CHAT_ID_RE = re.compile(
    r"^((?P<idno>-?[0-9]{1,32})|(@|%40)?(?P<name>[a-z_-][a-z0-9_-]+))"
    r"((:|%3A)(?P<topic>[0-9]+))?$",
    re.IGNORECASE,
)


class TelegramMarkdownVersion:
    """Telegram Markdown Version."""

    # Classic (Original Telegram Markdown)
    ONE = "MARKDOWN"

    # Supports strikethrough and many other items
    TWO = "MarkdownV2"


TELEGRAM_MARKDOWN_VERSION_MAP = {
    # v1
    "v1": TelegramMarkdownVersion.ONE,
    "1": TelegramMarkdownVersion.ONE,
    # v2
    "v2": TelegramMarkdownVersion.TWO,
    "2": TelegramMarkdownVersion.TWO,
    "default": TelegramMarkdownVersion.TWO,
}

TELEGRAM_MARKDOWN_VERSIONS = {
    # Note: This also acts as a reverse lookup mapping
    TelegramMarkdownVersion.ONE: "v1",
    TelegramMarkdownVersion.TWO: "v2",
}


class TelegramContentPlacement:
    """The Telegram Content Placement."""

    # Before Attachments
    BEFORE = "before"
    # After Attachments
    AFTER = "after"


# Identify Placement Categories
TELEGRAM_CONTENT_PLACEMENT = (
    TelegramContentPlacement.BEFORE,
    TelegramContentPlacement.AFTER,
)


# The line break used in Telegram HTML messages; Telegram has no <br> tag
TELEGRAM_HTML_BR = "\r\n"

# Formatting tags Telegram accepts, and the tag written for each one.
# See: https://core.telegram.org/bots/api#formatting-options
TELEGRAM_HTML_INLINE_MAP = {
    "b": "b",
    "strong": "b",
    "i": "i",
    "em": "i",
    "u": "u",
    "ins": "u",
    "s": "s",
    "strike": "s",
    "del": "s",
    "tg-spoiler": "tg-spoiler",
}

# Heading tags; they become bold text on a line of their own
TELEGRAM_HTML_HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6", "title")

# Block tags that start and end their own line (lists are handled by
# HTMLTagReducer)
TELEGRAM_HTML_BLOCKS = ("p", "div", "table", "hr")

# Tags whose content is never shown
TELEGRAM_HTML_SKIP = ("script", "style")

# Common entities often written without their closing semicolon
TELEGRAM_HTML_LOOSE_ENTITY_RE = re.compile(
    r"&(apos|quot|nbsp|emsp)(?!;)", re.I
)

# Telegram does not know &nbsp; or &emsp;, so use plain spaces instead
TELEGRAM_HTML_SPACES = str.maketrans({"\xa0": " ", "\u2003": "   "})


class TelegramHTMLReducer(HTMLTagReducer):
    """Rewrite HTML so it only uses the markup Telegram accepts.

    - b, i, u, s, spoilers, a href, code, pre, blockquote and tg-emoji
      are kept; strong, em, ins, strike and del become b, i, u and s.
    - Headings become bold text on their own line.
    - List items become "- " (or "1. ") lines and table rows become
      lines with cells split by " | ".
    - <br> and block tags become new lines.
    - Formatting is dropped inside code, and quotes are never nested,
      because Telegram rejects both.
    - Any other tag is dropped and only its text is kept.
    - Every opened tag is closed, so the result is always balanced.
    """

    INLINE_MAP = TELEGRAM_HTML_INLINE_MAP
    HEADINGS = TELEGRAM_HTML_HEADINGS
    SKIP_TAGS = TELEGRAM_HTML_SKIP
    LINE_BREAK = TELEGRAM_HTML_BR
    TEXT_MAP = TELEGRAM_HTML_SPACES

    def reset(self) -> None:
        """Clear the reducer state, including the line tracking."""
        super().reset()

        # True once the current line holds text (anything but tags)
        self.has_text = False

        # How many pieces of self.out were already checked for text
        self.checked = 0

    def _is_open(self, tag: str) -> bool:
        """Return True when Telegram tag ``tag`` is currently open."""
        # These Telegram tags keep their source names in the output.
        return bool(self.open_count[tag])

    def _line(self) -> None:
        """Start a new line unless the current one has no text yet."""
        # Check only newly written pieces.
        for piece in self.out[self.checked :]:
            if piece == TELEGRAM_HTML_BR:
                # Already on a fresh line
                self.has_text = False

            elif not piece.startswith("<"):
                # The current line holds text
                self.has_text = True

        self.checked = len(self.out)

        if not self.has_text:
            # Nothing written on this line yet
            return

        # The current line holds text; end it
        self._break()

    def _break(self) -> None:
        """End the current line, dropping spaces left at its end."""
        if (
            self.out
            and not self.out[-1].startswith("<")
            and not (self._is_open("pre") or self._is_open("code"))
        ):
            self.out[-1] = self.out[-1].rstrip()

        self.out.append(TELEGRAM_HTML_BR)

    def _start(self, tag: str, values: dict[str, Optional[str]]) -> None:
        """Map an opening tag to Telegram markup."""
        if tag == "br":
            # Line breaks are always kept
            self._break()
            return

        if self._is_open("code") or (self._is_open("pre") and tag != "code"):
            # Telegram allows no formatting inside code, except the code
            # tag that names the language of a code block
            return

        if tag == "span" and "tg-spoiler" in (values.get("class") or "").split(
            " "
        ):
            # The span form of a spoiler
            self._open(tag, "tg-spoiler")

        elif tag == "a" and values.get("href") and not self._is_open("a"):
            # Links keep only their destination and are never nested
            href = escape(values["href"], quote=True)
            self._open(tag, "a", f' href="{href}"')

        elif tag == "tg-emoji" and values.get("emoji-id"):
            # Custom emoji keep their identifier
            emoji = escape(values["emoji-id"], quote=True)
            self._open(tag, "tg-emoji", f' emoji-id="{emoji}"')

        elif tag in ("pre", "code"):
            # Code keeps only a "language-" class, and only inside pre
            language = values.get("class") or ""
            attr = (
                f' class="{escape(language, quote=True)}"'
                if tag == "code"
                and self._is_open("pre")
                and language.startswith("language-")
                else ""
            )
            if tag == "pre":
                self._line()

            self._open(tag, tag, attr)

        elif tag == "blockquote":
            # Quotes start a new line and cannot be nested
            self._line()
            if not self._is_open("blockquote"):
                self._open(
                    tag,
                    "blockquote",
                    " expandable" if "expandable" in values else "",
                )

        elif tag in TELEGRAM_HTML_BLOCKS:
            # Other blocks (and dividers) begin on a new line too
            self._line()

        else:
            # Bold, italic, underline, strikethrough, spoilers, headings,
            # lists, tables and images
            super()._start(tag, values)

    def _end(self, tag: str) -> None:
        """Close a tag and add any line break it implies."""
        if tag == "br":
            # A closing </br> is treated as a line break too
            self._break()
            return

        super()._end(tag)

        if tag in TELEGRAM_HTML_BLOCKS or tag in ("pre", "blockquote"):
            # These end their line too
            self._line()

    def _text(self, data: str) -> None:
        """Write text with its special characters escaped."""
        if not (self._is_open("pre") or self._is_open("code")):
            # Outside code, HTML source spacing rules apply
            super()._text(data)

        elif data:
            # Code keeps its spaces and line breaks as they are
            self.out.append(
                escape(data.translate(TELEGRAM_HTML_SPACES), quote=False)
            )

    def reduce(self, html: str) -> str:
        """Return ``html`` rewritten for Telegram."""
        # Accept entities that are missing their semicolon
        return super().reduce(
            TELEGRAM_HTML_LOOSE_ENTITY_RE.sub(
                lambda m: f"&{m.group(1).lower()};", html
            )
        )


class TelegramMediaKind:
    """How an attachment is sent when album mode is enabled."""

    # Apprise only groups photos and videos into albums
    PHOTO = "photo"
    VIDEO = "video"

    # Send every other attachment in its own message
    SINGLE = "single"


class TelegramGroupResult:
    """Possible results from an album upload."""

    # Telegram accepted the album
    OK = "ok"

    # Telegram refused the album; the items may still be fine alone
    RETRY = "retry"

    # The album could not be delivered at all
    FAIL = "fail"


class NotifyTelegram(NotifyBase):
    """A wrapper for Telegram Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Telegram"

    # The services URL
    service_url = "https://telegram.org/"

    # The default secure protocol; telegram:// is accepted as an alias
    secure_protocol = ("tgram", "telegram")

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/telegram/"

    # Telegram supports HTML and Markdown. HTML remains the default.
    notify_format = (NotifyFormat.HTML, NotifyFormat.MARKDOWN)

    # Telegram uses the http protocol with JSON requests
    notify_url = "https://api.telegram.org/bot"

    # Support attachments
    attachment_support = True

    # Allows the user to specify the NotifyImageSize object
    image_size = NotifyImageSize.XY_256

    # The maximum allowable characters allowed in the body per message
    body_maxlen = 4096

    # The maximum number of characters a telegram attachment caption can be
    # If an attachment is provided and the body is within the caption limit
    # then it is captioned with the attachment instead.
    telegram_caption_maxlen = 1024

    # Title is to be part of body
    title_maxlen = 0

    # Telegram is limited to sending a maximum of 100 requests per second.
    request_rate_per_sec = 0.001

    # There is no reason we should exceed 35KB when reading in a Rich
    # Message template file.
    max_telegram_template_size = 35000

    # Our default is to no not use persistent storage beyond in-memory
    # reference
    storage_mode = PersistentStoreMode.AUTO

    # Define object templates
    templates = (
        "{schema}://{bot_token}",
        "{schema}://{bot_token}/{targets}",
    )

    # Telegram Attachment Support
    mime_lookup = (
        # This list is intentionally ordered so that it can be scanned
        # from top to bottom.  The last entry is a catch-all
        # Animations are documented to only support gif or H.264/MPEG-4
        # Source: https://core.telegram.org/bots/api#sendanimation
        {
            "regex": re.compile(r"^(image/gif|video/H264)", re.I),
            "function_name": "sendAnimation",
            "key": "animation",
        },
        # This entry is intentially placed below the sendAnimiation allowing
        # it to catch gif files.  This then becomes a catch all to remaining
        # image types.
        # Source: https://core.telegram.org/bots/api#sendphoto
        {
            "regex": re.compile(r"^image/.*", re.I),
            "function_name": "sendPhoto",
            "key": "photo",
        },
        # Video is documented to only support .mp4
        # Source: https://core.telegram.org/bots/api#sendvideo
        {
            "regex": re.compile(r"^video/mp4", re.I),
            "function_name": "sendVideo",
            "key": "video",
        },
        # Voice supports ogg
        # Source: https://core.telegram.org/bots/api#sendvoice
        {
            "regex": re.compile(r"^(application|audio)/ogg", re.I),
            "function_name": "sendVoice",
            "key": "voice",
        },
        # Audio supports mp3 and m4a only
        # Source: https://core.telegram.org/bots/api#sendaudio
        {
            "regex": re.compile(r"^audio/(mpeg|mp4a-latm)", re.I),
            "function_name": "sendAudio",
            "key": "audio",
        },
        # Catch All (all other types)
        # Source: https://core.telegram.org/bots/api#senddocument
        {
            "regex": re.compile(r".*", re.I),
            "function_name": "sendDocument",
            "key": "document",
        },
    )

    # Telegram's HTML support doesn't like having HTML escaped
    # characters passed into it.  to handle this situation, we need to
    # search the body for these sequences and convert them to the
    # output the user expected
    __telegram_escape_html_entries = (
        # Comments
        (re.compile(r"\s*<!.+?-->\s*", (re.I | re.M | re.S)), ""),
        # the following tags are not supported
        (
            re.compile(
                r"\s*<\s*(!?DOCTYPE|p|div|span|body|script|link|"
                r"meta|html|font|head|label|form|input|textarea|select|iframe|"
                r"source|script)([^a-z0-9>][^>]*)?>\s*",
                (re.I | re.M | re.S),
            ),
            "",
        ),
        # All closing tags to be removed are put here
        (
            re.compile(
                r"\s*<\s*/(span|body|script|meta|html|font|head|"
                r"label|form|input|textarea|select|ol|ul|link|"
                r"iframe|source|script)([^a-z0-9>][^>]*)?>\s*",
                (re.I | re.M | re.S),
            ),
            "",
        ),
        # Bold
        (
            re.compile(
                r"<\s*(strong)([^a-z0-9>][^>]*)?>", (re.I | re.M | re.S)
            ),
            "<b>",
        ),
        (
            re.compile(
                r"<\s*/\s*(strong)([^a-z0-9>][^>]*)?>", (re.I | re.M | re.S)
            ),
            "</b>",
        ),
        (
            re.compile(
                r"\s*<\s*(h[1-6]|title)([^a-z0-9>][^>]*)?>\s*",
                (re.I | re.M | re.S),
            ),
            "<b>",
        ),
        (
            re.compile(
                r"\s*<\s*/\s*(h[1-6]|title)([^a-z0-9>][^>]*)?>\s*",
                (re.I | re.M | re.S),
            ),
            "</b>",
        ),
        # Italic
        (
            re.compile(
                r"<\s*(caption|em)([^a-z0-9>][^>]*)?>", (re.I | re.M | re.S)
            ),
            "<i>",
        ),
        (
            re.compile(
                r"<\s*/\s*(caption|em)([^a-z0-9>][^>]*)?>",
                (re.I | re.M | re.S),
            ),
            "</i>",
        ),
        # Bullet Lists
        (
            re.compile(r"<\s*li([^a-z0-9>][^>]*)?>\s*", (re.I | re.M | re.S)),
            " -",
        ),
        # New Lines
        (
            re.compile(
                r"\s*<\s*/?\s*(ol|ul|br|hr)\s*/?>\s*", (re.I | re.M | re.S)
            ),
            "\r\n",
        ),
        (
            re.compile(
                r"\s*<\s*/\s*(br|p|hr|li|div)([^a-z0-9>][^>]*)?>\s*",
                (re.I | re.M | re.S),
            ),
            "\r\n",
        ),
        # HTML Spaces (&nbsp;) and tabs (&emsp;) aren't supported
        # See https://core.telegram.org/bots/api#html-style
        (re.compile(r"\&nbsp;?", re.I), " "),
        # Tabs become 3 spaces
        (re.compile(r"\&emsp;?", re.I), "   "),
        # Some characters get re-escaped by the Telegram upstream
        # service so we need to convert these back,
        (re.compile(r"\&apos;?", re.I), "'"),
        (re.compile(r"\&quot;?", re.I), '"'),
        # New line cleanup
        (re.compile(r"\r*\n[\r\n]+", re.I), "\r\n"),
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "bot_token": {
                "name": _("Bot Token"),
                "type": "string",
                "private": True,
                "required": True,
                # Token required as part of the API request, allow the word
                # 'bot' infront of it
                "regex": (r"^(bot)?(?P<key>[0-9]+:[a-z0-9_-]+)$", "i"),
            },
            "target_user": {
                "name": _("Target Chat ID"),
                "type": "string",
                "map_to": "targets",
                "regex": (r"^((-?[0-9]{1,32})|([a-z_-][a-z0-9_-]+))$", "i"),
            },
            "targets": {
                "name": _("Target Chat IDs"),
                "type": "list:string",
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "image": {
                "name": _("Include Image"),
                "type": "bool",
                "default": False,
                "map_to": "include_image",
            },
            "detect": {
                "name": _("Detect Bot Owner"),
                "type": "bool",
                "default": True,
                "map_to": "detect_owner",
            },
            "silent": {
                "name": _("Silent Notification"),
                "type": "bool",
                "default": False,
            },
            "preview": {
                "name": _("Web Page Preview"),
                "type": "bool",
                "default": False,
            },
            "album": {
                "name": _("Group Photo/Video Attachments"),
                "type": "bool",
                "default": False,
            },
            "topic": {
                "name": _("Topic Thread ID"),
                "type": "int",
            },
            "thread": {
                "alias_of": "topic",
            },
            "mdv": {
                "name": _("Markdown Version"),
                "type": "choice:string",
                "values": ("v1", "v2"),
                "default": "v1",
            },
            "to": {
                "alias_of": "targets",
            },
            "content": {
                "name": _("Content Placement"),
                "type": "choice:string",
                "values": TELEGRAM_CONTENT_PLACEMENT,
                "default": TelegramContentPlacement.BEFORE,
            },
            "template": {
                "name": _("Rich Message Template Path"),
                "type": "string",
                "private": True,
            },
        },
    )

    # Define our template kwargs
    template_kwargs = {
        "tokens": {
            "name": _("Template Tokens"),
            "prefix": ":",
        },
    }

    def __init__(
        self,
        bot_token,
        targets,
        detect_owner=True,
        include_image=False,
        silent=None,
        preview=None,
        album=False,
        topic=None,
        content=None,
        mdv=None,
        template=None,
        tokens=None,
        **kwargs,
    ):
        """Initialize Telegram Object."""
        super().__init__(**kwargs)

        self.bot_token = validate_regex(
            bot_token, *self.template_tokens["bot_token"]["regex"], fmt="{key}"
        )
        if not self.bot_token:
            err = "An invalid Telegram Bot Token was specified."
            self.logger.warning(err)
            raise AppriseImproperlyConfigured(err)

        # Get our Markdown Version
        self.markdown_ver = (
            TELEGRAM_MARKDOWN_VERSION_MAP[
                NotifyTelegram.template_args["mdv"]["default"]
            ]
            if mdv is None
            else next(
                (
                    v
                    for k, v in TELEGRAM_MARKDOWN_VERSION_MAP.items()
                    if str(mdv).lower().startswith(k)
                ),
                TELEGRAM_MARKDOWN_VERSION_MAP[
                    NotifyTelegram.template_args["mdv"]["default"]
                ],
            )
        )

        # Define whether or not we should make audible alarms
        self.silent = (
            self.template_args["silent"]["default"]
            if silent is None
            else bool(silent)
        )

        # Define whether or not we should display a web page preview
        self.preview = (
            self.template_args["preview"]["default"]
            if preview is None
            else bool(preview)
        )

        # Define whether eligible photo/video attachments should be grouped
        self.album = bool(album)

        # Setup our content placement
        self.content = (
            self.template_args["content"]["default"]
            if not isinstance(content, str)
            else content.lower()
        )
        if self.content and self.content not in TELEGRAM_CONTENT_PLACEMENT:
            msg = f"The content placement specified ({content}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        if topic:
            try:
                self.topic = int(topic)

            except (TypeError, ValueError) as exc:
                # Not a valid integer; ignore entry
                err = f"The Telegram Topic ID specified ({topic}) is invalid."
                self.logger.warning(err)
                raise AppriseImproperlyConfigured(err) from exc
        else:
            # No Topic Thread
            self.topic = None

        # if detect_owner is set to True, we will attempt to determine who
        # the bot owner is based on the first person who messaged it.  This
        # is not a fool proof way of doing things as over time Telegram removes
        # the message history for the bot.  So what appears (later on) to be
        # the first message to it, maybe another user who sent it a message
        # much later.  Users who set this flag should update their Apprise
        # URL later to directly include the user that we should message.
        self.detect_owner = detect_owner

        # Parse our list
        self.targets = []
        for target in parse_list(targets):
            results = IS_CHAT_ID_RE.match(target)
            if not results:
                self.logger.warning(
                    f"Dropped invalid Telegram chat/group ({target}) "
                    "specified.",
                )

                # Ensure we don't fall back to owner detection
                self.detect_owner = False
                continue

            if results.group("topic"):
                topic = int(
                    results.group("topic")
                    if results.group("topic")
                    else self.topic
                )
            else:
                # Default (if one set)
                topic = self.topic

            if results.group("name") is not None:
                # Name
                self.targets.append(
                    ("@{}".format(results.group("name")), topic)
                )

            else:  # ID
                self.targets.append((int(results.group("idno")), topic))

        # Track whether or not we want to send an image with our notification
        # or not.
        self.include_image = include_image

        # Our Rich Message template is just an AppriseAttachment object
        self.template = AppriseAttachment(asset=self.asset)
        if template:
            # Add our definition to our template
            self.template.add(template)
            if not len(self.template):
                # We could not add our template; this occurs if the
                # AppriseAttachment object could not load/parse the entry
                # we just provided it.
                msg = "The Telegram Rich Message template could not be loaded."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            # Enforce a maximum file size on our template
            self.template[0].max_file_size = self.max_telegram_template_size

        # Rich Message template token substitutions
        self.tokens = {}
        if isinstance(tokens, dict):
            self.tokens.update(tokens)

        elif tokens:
            msg = (
                "The specified Telegram Rich Message Template Tokens"
                f" ({tokens}) are not identified as a dictionary."
            )
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

    def send_media(
        self,
        target: tuple,
        notify_type: NotifyType,
        payload: Optional[dict] = None,
        attach: Optional[Union[AttachBase, str]] = None,
        document: bool = False,
    ) -> bool:
        """Upload an attachment, or the notify type image, to Telegram."""

        # Prepare our Headers
        if payload is None:
            payload = {}
        headers = {
            "User-Agent": self.app_id,
        }

        # Our function name and payload are determined on the path
        function_name = "SendPhoto"
        key = "photo"
        path = None

        if isinstance(attach, AttachBase):
            if not attach:
                # We could not access the attachment
                self.logger.error(
                    f"Could not access attachment {attach.url(privacy=True)}."
                )
                return False

            self.logger.debug(
                f"Posting Telegram attachment {attach.url(privacy=True)}"
            )

            # Stop before uploading files Telegram will reject.
            size = len(attach)
            if size > TELEGRAM_FILE_MAX_BYTES:
                self.logger.warning(
                    "Telegram attachment %s is larger than the 50 MB"
                    " upload limit.",
                    attach.url(privacy=True),
                )
                return False

            # Store our path to our file
            path = attach.path
            file_name = attach.name
            mimetype = attach.mimetype

            # Process our attachment
            function_name, key = next(
                (x["function_name"], x["key"])
                for x in self.mime_lookup
                if x["regex"].match(mimetype)
            )  # pragma: no cover

            if document or (
                function_name == "sendPhoto"
                and size > TELEGRAM_PHOTO_MAX_BYTES
            ):
                # Documents support larger photos and other file types.
                function_name, key = "sendDocument", "document"

        else:
            attach = self.image_path(notify_type) if attach is None else attach
            if attach is None:
                # Nothing specified to send
                return True

            # Take on specified attachent as path
            path = attach
            file_name = os.path.basename(path)

        url = f"{self.notify_url}{self.bot_token}/{function_name}"

        # Always call throttle before any remote server i/o is made;
        # Telegram throttles to occur before sending the image so that
        # content can arrive together.
        self.throttle()

        # Extract our target
        chat_id, topic = target

        payload["chat_id"] = chat_id
        if topic:
            payload["message_thread_id"] = topic

        try:
            with (
                attach if isinstance(attach, AttachBase) else open(path, "rb")
            ) as f:
                # Configure file payload (for upload)
                files = {key: (file_name, f)}

                self.logger.debug(
                    f"Telegram attachment POST URL: {url} "
                    f"(cert_verify={self.verify_certificate!r})"
                )

                r = requests.post(
                    url,
                    headers=headers,
                    files=files,
                    data=payload,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

                if r.status_code != requests.codes.ok:
                    # We had a problem
                    status_str = NotifyTelegram.http_response_code_lookup(
                        r.status_code
                    )

                    self.logger.warning(
                        "Failed to send Telegram attachment: "
                        "{}{}error={}.".format(
                            status_str,
                            ", " if status_str else "",
                            r.status_code,
                        )
                    )

                    self.logger.debug(
                        "Response Details:\r\n%r", (r.content or b"")[:2000]
                    )

                    return False

                # Content was sent successfully if we got here
                return True

        except requests.RequestException as e:
            self.logger.warning(
                "A connection error occurred posting Telegram attachment."
            )
            self.logger.debug(f"Socket Exception: {e!s}")

        except OSError:
            # IOError is present for backwards compatibility with Python
            # versions older then 3.3.  >= 3.3 throw OSError now.

            # Could not open and/or read the file; this is not a problem since
            # we scan a lot of default paths.
            self.logger.error(f"File can not be opened for read: {path}")

        return False

    def detect_bot_owner(self):
        """Takes a bot and attempts to detect it's chat id from that."""

        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
        }

        url = "{}{}/{}".format(self.notify_url, self.bot_token, "getUpdates")

        self.logger.debug(
            f"Telegram User Detection POST URL: {url} "
            f"(cert_verify={self.verify_certificate!r})"
        )

        # Track our response object
        response = None

        try:
            r = requests.post(
                url,
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            if r.status_code != requests.codes.ok:
                # We had a problem
                status_str = NotifyTelegram.http_response_code_lookup(
                    r.status_code
                )

                # Extract JSON Payload
                content = requests_json_payload(r)
                if not content:
                    self.logger.debug(
                        "No usable JSON in Telegram response; body: %r",
                        (r.content or b"")[:2000],
                    )

                # Try to get the error message if we can:
                error_msg = (
                    content.get("description", "unknown") if content else None
                )

                if error_msg:
                    self.logger.warning(
                        "Failed to detect the Telegram user: "
                        f"({r.status_code}) {error_msg}."
                    )

                else:
                    self.logger.warning(
                        "Failed to detect the Telegram user: "
                        "{}{}error={}.".format(
                            status_str,
                            ", " if status_str else "",
                            r.status_code,
                        )
                    )

                self.logger.debug(f"Response Details:\r\n{r.content}")

                return 0

            # Load our response and attempt to fetch our userid
            response = loads(r.content)

        except (AttributeError, RecursionError, TypeError, ValueError):
            # Our response was not the JSON type we had expected it to be
            # - ValueError = r.content is Unparsable
            # - TypeError = r.content is None
            # - AttributeError = r is None
            # - RecursionError = r.content is nested too deeply
            self.logger.warning(
                "A communication error occurred detecting the Telegram User."
            )
            return 0

        except requests.RequestException as e:
            self.logger.warning(
                "A connection error occurred detecting the Telegram User."
            )
            self.logger.debug(f"Socket Exception: {e!s}")
            return 0

        # A Response might look something like this:
        # {
        #    "ok":true,
        #    "result":[{
        #      "update_id":645421321,
        #      "message":{
        #        "message_id":1,
        #        "from":{
        #          "id":532389719,
        #          "is_bot":false,
        #          "first_name":"Chris",
        #          "language_code":"en-US"
        #        },
        #      "chat":{
        #        "id":532389719,
        #        "first_name":"Chris",
        #        "type":"private"
        #      },
        #      "date":1519694394,
        #      "text":"/start",
        #      "entities":[{"offset":0,"length":6,"type":"bot_command"}]}}]

        if response.get("ok", False):
            for entry in response.get("result", []):
                if "message" in entry and "from" in entry["message"]:
                    id_ = entry["message"]["from"].get("id", 0)
                    user = entry["message"]["from"].get("first_name")
                    self.logger.info(
                        "Detected Telegram user %s (userid=%d)", user, id_
                    )
                    # Return our detected userid
                    self.store.set("bot_owner", id_)
                    return id_

        self.logger.warning(
            "Failed to detect a Telegram user; "
            "try sending your bot a message first."
        )
        return 0

    # Convert CommonMark into independently valid Telegram Markdown chunks.
    # A literal backslash is included because MarkdownV2 would hide it.
    _TELEGRAM_STRICT_CHARS = "\\~#+=|{}.!<>-"

    # Legacy Markdown recognizes escapes only for these characters, and only
    # outside of bold, italic, code and link text.
    # https://core.telegram.org/bots/api#markdown-style
    _TELEGRAM_V1_ESCAPABLE = "`*_["

    # An invisible character that keeps two legacy Markdown characters apart
    # when they would otherwise be read together.
    _TELEGRAM_ZWSP = "\u200b"

    # Escape the full reserved set in literal text not handled as markup.
    _TELEGRAM_RESERVED_FULL = _TELEGRAM_STRICT_CHARS + "_*[]()`"

    def dialect_convert(
        self,
        body: str,
        body_format: Optional[NotifyFormat] = None,
        *args: Any,
        **kwargs: Any,
    ) -> str:
        """Adapt a declared body to Telegram's own markup.

        - HTML is reduced to the tags Telegram accepts.
        - CommonMark becomes the configured Telegram Markdown.
        """
        if body_format == NotifyFormat.HTML:
            # Telegram rejects messages holding tags it does not support
            return TelegramHTMLReducer().reduce(body)

        if body_format != NotifyFormat.MARKDOWN:
            # Nothing else needs a Telegram specific conversion
            return body

        strict = self.markdown_ver == TelegramMarkdownVersion.TWO
        return self._commonmark_to_telegram(body, strict=strict)

    @classmethod
    def _commonmark_to_telegram(cls, body, strict=False):
        """Translate CommonMark to Telegram Markdown v1 or v2.

        CommonMark     Markdown v1     MarkdownV2
        -------------  --------------  --------------------
        # heading      *heading*       *heading* (no heading syntax here)
        **bold**       *bold*          *bold*
        *italic*       _italic_        _italic_
        `code`         `code`          `code`
        [l](<u>)       [l](u)          [l](u)
        ||spoiler||    unchanged       ||spoiler||
        \\*            known escapes   all reserved escapes

        Both versions normalize links. MarkdownV2 also applies its stricter
        reserved-character escaping pass, and keeps a balanced spoiler span.
        """
        # Telegram Markdown represents headings as bold text.
        body = commonmark_headings_to_bold(body)

        # Accumulate output fragments; joined once at the end.
        out = []
        # Record ``*`` and ``_`` markup, then match it after the full scan.
        delimiters = []
        # MarkdownV2 spoiler delimiters (``||``), paired after the scan.
        spoilers = []
        # Track each pending label's output position and emphasis start.
        link_stack = []

        # Initialize the single-pass scanner.
        i = 0
        n = len(body)

        # Pre-compute backtick run positions once; reused for every "`" hit.
        backtick_runs = commonmark_index_backtick_runs(body)
        # Pick a temporary marker that does not occur in the message.
        sentinel = commonmark_pick_emphasis_sentinel(body)

        # Characters that v1 can escape.
        v1_chars = cls._TELEGRAM_V1_ESCAPABLE
        # Code span content (v1 only), written once its surroundings are known.
        code_spans = []
        # Link addresses (v1 only), needed again if a label holds a "]".
        link_urls = []

        def _orphan_bracket(label: tuple[int, int]) -> None:
            # A "[" that opens no link is literal text. v1 escapes it only
            # outside a span, which is known once the scan is done.
            idx, _ = label
            out[idx] = "\\[" if strict else f"{sentinel}[1{sentinel}"

        def _close_link(url: str, reserved: str) -> None:
            """Finish the pending link, escaping ``reserved`` in its URL."""
            # A matching "[" from earlier confirms a real link.
            idx, first_run = link_stack.pop()
            url = commonmark_decode_backslash_escapes(url)
            if strict:
                # Escape Telegram URL delimiters.
                url = "".join("\\" + c if c in reserved else c for c in url)
                out.append("](" + url + ")")

            else:
                # The first ")" always ends a v1 URL, even an escaped one.
                url = url.replace(")", "%29")

                # Mark where the label starts and ends, since v1 has no
                # escapes inside it.
                out[idx] = f"{sentinel}({len(link_urls)}{sentinel}"
                out.append(f"{sentinel}){len(link_urls)}{sentinel}")
                link_urls.append(url)

            # Emphasis cannot cross the edge of a link, so match what is
            # in the label now. v1 cannot show it, so it is hidden later.
            runs = delimiters[first_run:]
            commonmark_match_emphasis(runs)
            for run in runs:
                run.update(can_open=False, can_close=False, in_label=True)

            # A link cannot hold another, so any earlier "[" is text.
            for outer in link_stack:
                _orphan_bracket(outer)
            link_stack.clear()

        # Bound the total work spent scanning labeled-link destinations.
        scan_budget = commonmark_new_scan_budget(body)

        while i < n:
            ch = body[i]

            # Preserve escapes required by v2 or recognized by legacy v1.
            # Any other backslash (such as in a Windows path) is kept as text.
            if (
                ch == "\\"
                and i + 1 < n
                and body[i + 1] in COMMONMARK_ESCAPABLE
            ):
                nxt = body[i + 1]
                if strict:
                    # Preserve the entire two-character escape sequence.
                    out.append(body[i : i + 2])

                elif nxt in "\\]" + v1_chars:
                    # v1 writes these differently inside and outside a span,
                    # which is known once the scan is done.
                    out.append(f"{sentinel}{nxt}1{sentinel}")

                else:
                    # V1 does not escape this char; emit just the literal.
                    out.append(nxt)
                i += 2
                continue

            # Convert matched CommonMark code spans to Telegram backticks.
            if ch == "`":
                j = i
                # Count consecutive backticks to get the run length.
                while j < n and body[j] == "`":
                    j += 1
                run = j - i
                # Find the next unescaped run of the same length.
                close = commonmark_find_backtick_run(backtick_runs, j, run)

                if close is not None:
                    # Extract the code span content between the delimiters.
                    content = body[j:close]

                    # Use fences for multiline or wide CommonMark spans.
                    delim = "```" if run >= 3 or "\n" in content else "`"
                    if strict:
                        # Escape Telegram control characters inside code.
                        content = content.replace("\\", "\\\\")
                        content = content.replace("`", "\\`")
                        out.append(delim + content + delim)

                    else:
                        # v1 has no escapes inside code.
                        out.append(f"{sentinel}c{len(code_spans)}{sentinel}")
                        code_spans.append((delim, content))

                    # Skip past the closing backtick run.
                    i = close + run
                    continue

                if strict:
                    # Escape unmatched backticks in v2.
                    out.append("\\`" * run)
                else:
                    # v1 escapes them only outside a span; the emphasis
                    # spans around them are known once the scan is done.
                    out.append(f"{sentinel}`{run}{sentinel}")
                i = j
                continue

            # Record a possible CommonMark link-label opening.
            if ch == "[":
                # Remember where the label's own emphasis begins.
                link_stack.append((len(out), len(delimiters)))
                out.append(ch)
                i += 1
                continue

            # Normalize angle-bracket destinations produced by conversion.
            # Scan only when a pending label can use the destination.
            if body.startswith("](<", i) and link_stack:
                # Charge this attempt against the shared destination budget.
                close = commonmark_scan_angle_dest(
                    body, i, n, budget=scan_budget
                )

                if close is not None:
                    # Extract the URL content between "(" and ">", then
                    # emit the Telegram-style destination and skip past ">)".
                    _close_link(body[i + 3 : close], reserved="\\)")
                    i = close + 2
                    continue

                # Let the bare-link check handle this failed angle form.

            # Preserve complete links; invalid destinations remain literal.
            if body.startswith("](", i) and link_stack:
                close = commonmark_scan_paren_dest(
                    body, i + 1, n, budget=scan_budget
                )

                if close is not None:
                    # Telegram link destinations escape parentheses and
                    # backslashes only.
                    _close_link(body[i + 2 : close], reserved="\\()")
                    i = close + 1
                    continue

                # Same reasoning as the angle-dest case above.
                _orphan_bracket(link_stack.pop())

            # Drop autolink brackets and escape its URL for the selected mode.
            if ch == "<":
                close, _ = commonmark_scan_autolink_dest(body, i, n)
                if close is not None:
                    # Escape all markup characters in literal autolink text.
                    for c2 in body[i + 1 : close]:
                        if strict and c2 in cls._TELEGRAM_RESERVED_FULL:
                            out.append("\\" + c2)
                        elif not strict and c2 in "]" + v1_chars:
                            out.append(f"{sentinel}{c2}1{sentinel}")
                        else:
                            out.append(c2)
                    i = close + 1
                    continue

            # A "]" that never forms "](" cannot close a link, in either
            # mode. Retire the innermost pending "[" so a later, unrelated
            # "](" cannot incorrectly reuse it as its own opener.
            if ch == "]" and link_stack:
                # Escape the orphaned "[" so it cannot match as markup.
                _orphan_bracket(link_stack.pop())

            # Escape non-link punctuation required by strict MarkdownV2.
            if strict and ch in "]()":
                out.append("\\" + ch)
                i += 1
                continue

            # v1 has no escape for a "]", which matters inside a link label.
            if ch == "]":
                out.append(f"{sentinel}]1{sentinel}")
                i += 1
                continue

            # Record asterisk and underscore runs for later resolution.
            if ch in "*_":
                i = commonmark_emphasis_run(
                    body, i, n, delimiters, out, sentinel
                )
                continue

            # Record a MarkdownV2 spoiler delimiter. Its contents stay in
            # this scan, so emphasis and reserved characters are still
            # converted. A lone "|" falls through and is escaped below.
            if strict and body.startswith("||", i):
                # Like emphasis, an opener must touch the text after it
                # and a closer the text before it.  This keeps a spaced
                # "a || b" (a shell "or") as literal punctuation.
                spoilers.append(
                    (
                        i + 2 < n and not body[i + 2].isspace(),
                        i > 0 and not body[i - 1].isspace(),
                    )
                )
                out.append(f"{sentinel}|{len(spoilers) - 1}{sentinel}")
                i += 2
                continue

            # Escape remaining MarkdownV2-reserved characters.
            if strict and ch in cls._TELEGRAM_STRICT_CHARS:
                out.append("\\" + ch)
                i += 1
                continue

            # Preserve ordinary characters.
            out.append(ch)
            i += 1

        # Escape dangling "[" markers before span cleanup changes indexes.
        for label in link_stack:
            _orphan_bracket(label)

        # Resolve all recorded runs using CommonMark matching rules.
        commonmark_match_emphasis(delimiters)

        # MarkdownV2 keeps nesting; legacy v1 suppresses nested markers while
        # retaining their text. Source-order depth identifies visible spans.
        depth = 0
        # Count the open bold (True) and italic (False) spans. MarkdownV2 can
        # not hold a style inside itself, so only the outermost one is shown.
        nested = {True: 0, False: 0}
        for descriptor in delimiters:
            closes = [e for e in descriptor["events"] if e[0] == "close"]
            # Decide open visibility from outermost to innermost.
            opens = [e for e in descriptor["events"] if e[0] == "open"]
            tagged = []
            in_label = descriptor.get("in_label", False)
            for kind, is_strong in closes:
                visible = (
                    nested[is_strong] == 1
                    if strict
                    else depth == 1 and not in_label
                )
                tagged.append((kind, is_strong, visible))
                nested[is_strong] -= 1
                depth -= 1
            # Unmatched markers of this run sit between its closes and opens.
            descriptor["depth"] = depth
            for kind, is_strong in reversed(opens):
                visible = (
                    nested[is_strong] == 0
                    if strict
                    else depth == 0 and not in_label
                )
                tagged.append((kind, is_strong, visible))
                nested[is_strong] += 1
                depth += 1
            descriptor["events"] = tagged

        # The v1 bold or italic marker open at the current position of the
        # substitution pass, and the address of each link label open there.
        # The address is None for a link inside a span, as v1 shows the whole
        # link as plain text.
        span = ""
        labels = []
        # Repeating a link address stops once it alone fills a message, as
        # the text must then be split into smaller pieces anyway.
        repeat_budget = cls.body_maxlen

        def _v1_literal(char: str, count: int) -> str:
            """Write a markup character so v1 shows it as plain text."""
            nonlocal repeat_budget
            if labels and labels[-1] is not None:
                # A label ends at its first "]", so close the link around it
                # and reopen it. Anything else is taken literally.
                if char == "]" and repeat_budget > 0:
                    repeat_budget -= len(labels[-1]) + 4
                    return f"]({labels[-1]})]{sentinel}["
                return char * count

            if char == "]" or (span and char != span):
                # Text inside a v1 span is taken literally.
                return char * count

            # A span must be closed around its own marker, then reopened.
            return span + ("\\" + char) * count + span

        def _v1_code(delim: str, content: str) -> str:
            """Write a code span, which has no escapes in v1."""
            if span or labels:
                # Nested code is not supported, so its markers are plain text.
                return "".join(
                    _v1_literal(c, 1) for c in delim + content + delim
                )

            if delim == "`":
                # Close the code around each backtick, then reopen it.
                return "\\`".join(
                    f"`{part}`" if part else "" for part in content.split("`")
                )

            if "```" in content or content.endswith("`"):
                # Keep backticks apart so they cannot end the block early.
                content = content.replace("`", "`" + cls._TELEGRAM_ZWSP)

            return delim + content + delim

        # Pair spoiler delimiters from the left. MarkdownV2 does not nest
        # one spoiler inside another, so each opener takes the next closer.
        # A leftover marker is literal punctuation.
        spoilers_matched = set()
        opener = None
        for idx, (can_open, can_close) in enumerate(spoilers):
            if opener is not None and can_close:
                # This marker ends the pending spoiler.
                spoilers_matched.update((opener, idx))
                opener = None

            elif can_open:
                # A newer opener replaces one that never found a closer.
                opener = idx

        def _substitute(match: re.Match) -> str:
            nonlocal span
            kind = match.group(1)
            if kind == "|":
                # A paired "||" is a spoiler marker. An odd leftover is
                # literal punctuation and must be escaped.
                if int(match.group(2)) in spoilers_matched:
                    return "||"
                return "\\|\\|"
            if kind == "c":
                return _v1_code(*code_spans[int(match.group(2))])
            if kind == "(":
                # A v1 link label starts here.
                labels.append(None if span else link_urls[int(match.group(2))])
                return "[" if span else sentinel + "["
            if kind == ")":
                # The label ends, followed by its address.
                target = f"]({link_urls[int(match.group(2))]})"
                if labels.pop() is not None:
                    return target
                return "".join(_v1_literal(c, 1) for c in target)
            if kind == "\\":
                # v1 cannot escape a backslash. Outside a span, mark it so
                # that it is kept apart from any markup that follows it.
                return "\\" + sentinel if not (labels or span) else "\\"
            if kind:
                # A literal v1 marker opens an entity that never ends
                # unless it is escaped.
                return _v1_literal(kind, int(match.group(2)))

            descriptor = delimiters[int(match.group(2))]
            char = descriptor["char"]
            # Tag MarkdownV2 italic markers so two in a row can be found.
            italic = "_" + sentinel if strict else "_"
            close_part = "".join(
                "*" if is_strong else italic
                for kind, is_strong, visible in descriptor["events"]
                if kind == "close" and visible
            )
            open_part = "".join(
                "*" if is_strong else italic
                for kind, is_strong, visible in descriptor["events"]
                if kind == "open" and visible
            )
            # Telegram rejects an unmatched marker as an entity that never
            # ends. MarkdownV2 escapes it everywhere; v1 recognizes the escape
            # only outside a span and reads text inside a span literally.
            if strict:
                leftover = ("\\" + char) * descriptor["numdelims"]
                return close_part + leftover + open_part

            # Leftover markers sit after the closes and before the opens.
            if descriptor["depth"] == 0:
                span = ""
            count = descriptor["numdelims"]
            leftover = _v1_literal(char, count) if count else ""

            # v1 only ever shows the outermost span.
            span = open_part or span
            return close_part + leftover + open_part

        mark = re.escape(sentinel)
        marker_re = re.compile(mark + r"([]`[|*_\\c()]?)(\d+)" + mark)
        text = marker_re.sub(_substitute, "".join(out))
        if strict:
            # Two italic markers in a row are read as an underline, so put an
            # empty bold between them, as Telegram recommends.
            # https://core.telegram.org/bots/api#markdownv2-style
            text = text.replace(f"_{sentinel}_", "_**_")
            return text.replace(sentinel, "")

        # Drop links left without a label, as v1 would show their address.
        text = re.sub(mark + r"\[\]\([^)]*\)", "", text)

        # A v1 backslash would escape markup placed right after it, so put an
        # invisible character between them.
        text = re.sub(
            rf"\\(?:{mark})+(?=[`*_\[])", rf"\\{cls._TELEGRAM_ZWSP}", text
        )
        return text.replace(sentinel, "")

    def _attachment_send_index(self, total: int) -> int:
        """Place the attachment on the last call for content=before.

        This lets split text arrive before an attachment that should visually
        precede its caption; other placements use the first call.
        """
        return (
            total - 1 if self.content == TelegramContentPlacement.BEFORE else 0
        )

    def _build_send_calls(
        self,
        body=None,
        title=None,
        body_format=None,
        body_passthrough=None,
        **kwargs,
    ):
        """Bypass the framework's split/format pipeline for Rich Message
        templates.

        Body and title are template substitution tokens there, not text
        to be amalgamated, format-converted, or length-split the way a
        normal message is. Everything else is left to the framework.
        """

        # Direct plugin calls bypass Apprise's format resolution.
        if body_passthrough is None:
            body_passthrough = body_format is None
            body_format = self.resolve_format(body_format)

        if self.template:
            attach = kwargs.pop("attach", None)
            if attach is not None and not isinstance(
                attach, AppriseAttachment
            ):
                attach = AppriseAttachment(attach, asset=self.asset)

            yield {
                "body": body if body else "",
                "title": title if title else "",
                "body_format": body_format,
                "body_passthrough": body_passthrough,
                "attach": attach,
                **kwargs,
            }
            return

        yield from super()._build_send_calls(
            body=body,
            title=title,
            body_format=body_format,
            body_passthrough=body_passthrough,
            **kwargs,
        )

    def send(
        self,
        body,
        title="",
        notify_type=NotifyType.INFO,
        attach=None,
        body_format=None,
        body_passthrough=None,
        **kwargs,
    ):
        """Perform Telegram Notification."""

        if len(self.targets) == 0 and self.detect_owner:
            id_ = self.store.get("bot_owner") or self.detect_bot_owner()
            if id_:
                # Permanently store our id in our target list for next time
                self.targets.append((str(id_), self.topic))
                self.logger.info(
                    "Update your Telegram Apprise URL to read: "
                    f"{self.url(privacy=True)}"
                )

        if len(self.targets) == 0:
            self.logger.warning("There were not Telegram chat_ids to notify.")
            return False

        if self.template:
            # A Rich Message template bypasses our normal text/markdown/HTML
            # handling entirely -- the template itself defines the content.
            return self._send_rich_message(
                body, title, notify_type=notify_type, attach=attach
            )

        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
        }

        # error tracking (used for function return)
        has_error = False

        url = "{}{}/{}".format(self.notify_url, self.bot_token, "sendMessage")

        payload_ = {
            # Notification Audible Control
            "disable_notification": self.silent,
            # Display Web Page Preview (if possible)
            "disable_web_page_preview": not self.preview,
        }

        # Prepare Message Body
        if body_format == NotifyFormat.MARKDOWN:
            # The framework already converted and resized this Markdown body.
            bodies = [body]
            payload_["parse_mode"] = self.markdown_ver

        else:  # HTML
            # Use Telegram's HTML mode
            payload_["parse_mode"] = "HTML"

            # Declared HTML was already reduced by dialect_convert(); only
            # undeclared HTML still needs the unsupported tags removed.
            if body_passthrough:
                for r, v in self.__telegram_escape_html_entries:
                    body = r.sub(v, body)

            # Prepare our payload based on HTML or TEXT
            bodies = [body]

        # Use the first piece for caption and attachment placement.
        payload_["text"] = bodies[0]
        has_body = bool(bodies[0])

        # Prepare our caption payload
        caption_payload = (
            {
                "caption": payload_["text"],
                "show_caption_above_media": (
                    self.content == TelegramContentPlacement.BEFORE
                ),
                "parse_mode": payload_["parse_mode"],
            }
            if attach
            and has_body
            and len(payload_.get("text", "")) < self.telegram_caption_maxlen
            else {}
        )

        # Handle payloads without a body specified (but an attachment present)
        attach_content = (
            TelegramContentPlacement.AFTER
            if not has_body or caption_payload
            else self.content
        )

        # Create a copy of the chat_ids list
        targets = list(self.targets)
        while len(targets):
            target = targets.pop(0)

            # Skip a chat that already accepted this message on an
            # earlier attempt so a retry does not deliver it twice.
            if self.is_delivered(target):
                continue

            chat_id, topic = target

            # Printable chat_id details
            pchat_id = f"{chat_id}" if not topic else f"{chat_id}:{topic}"

            base_payload = payload_.copy()
            base_payload["chat_id"] = chat_id
            if topic:
                base_payload["message_thread_id"] = topic

            # The image is posted as its own message and belongs to the
            # whole notification, so it goes out once no matter how many
            # pieces the body is split into.
            image_key = ("image", target)
            if self.include_image is True and not self.is_delivered(
                image_key, per_message=True
            ):
                if self.send_media(target, notify_type):
                    self.mark_delivered(image_key, per_message=True)

                else:
                    # We failed to send the image associated with our
                    # notify_type
                    self.logger.warning(
                        "Failed to send Telegram attachment to %s.", pchat_id
                    )

            if (
                attach
                and self.attachment_support
                and attach_content == TelegramContentPlacement.AFTER
            ):
                # Send our attachments now (if specified and if it exists)
                if not self._send_attachments(
                    target,
                    notify_type=notify_type,
                    payload=caption_payload,
                    attach=attach,
                ):
                    has_error = True
                    continue

                if not has_body:
                    # Nothing more to do; move along to the next attachment
                    self.mark_delivered(target)
                    continue

            if caption_payload:
                # nothing further to do; move along to the next attachment
                self.mark_delivered(target)
                continue

            # Send every expanded piece so overflow splitting loses no content.
            target_failed = False
            for piece_no, piece in enumerate(bodies):
                piece_key = ("body", target, piece_no)
                if self.is_delivered(piece_key):
                    continue

                payload = base_payload.copy()
                payload["text"] = piece

                # Always call throttle before any remote server i/o is
                # made; Telegram throttles to occur before sending the
                # image so that content can arrive together.
                self.throttle()

                self.logger.debug(
                    f"Telegram POST URL: {url} "
                    f"(cert_verify={self.verify_certificate!r})"
                )
                self.logger.debug(f"Telegram Payload: {payload!s}")

                try:
                    r = requests.post(
                        url,
                        data=dumps(payload),
                        headers=headers,
                        verify=self.verify_certificate,
                        timeout=self.request_timeout,
                        allow_redirects=self.redirects,
                    )

                    if r.status_code != requests.codes.ok:
                        # We had a problem
                        status_str = NotifyTelegram.http_response_code_lookup(
                            r.status_code
                        )

                        # Extract JSON Payload
                        content = requests_json_payload(r)

                        # Try to get the error message if we can:
                        error_msg = (
                            content.get("description", "unknown")
                            if content
                            else None
                        )

                        self.logger.warning(
                            "Failed to send Telegram notification to "
                            f"{pchat_id}: "
                            f"{error_msg if error_msg else status_str}, "
                            f"error={r.status_code}."
                        )

                        self.logger.debug(f"Response Details:\r\n{r.content}")

                        # Flag our error
                        has_error = True
                        target_failed = True
                        continue

                except requests.RequestException as e:
                    self.logger.warning(
                        "A connection error occurred sending "
                        f"Telegram:{pchat_id} notification."
                    )
                    self.logger.debug(f"Socket Exception: {e!s}")

                    # Flag our error
                    has_error = True
                    target_failed = True
                    continue

                self.logger.info("Sent Telegram notification.")
                self.mark_delivered(piece_key)

            if target_failed:
                continue

            if (
                attach
                and self.attachment_support
                and attach_content == TelegramContentPlacement.BEFORE
                and not self._send_attachments(
                    target=target, notify_type=notify_type, attach=attach
                )
            ):
                # Send our attachments now (if specified and if it exists) as
                # it was identified to send the content before the attachments
                # which is now done.

                has_error = True
                continue

            # This chat is done; a retry can safely skip over it.
            self.mark_delivered(target)

        return not has_error

    def _album_kind(self, attachment: AttachBase) -> str:
        """Choose album or single-message delivery for an attachment."""

        if not isinstance(attachment, AttachBase) or not attachment:
            # Let the regular path report unreadable attachments.
            return TelegramMediaKind.SINGLE

        mimetype = (attachment.mimetype or "").lower()

        # GIF and raw H.264 files use Telegram's animation endpoint,
        # which is not supported in albums
        if (
            mimetype.startswith("image/")
            and mimetype != "image/gif"
            and len(attachment) <= TELEGRAM_PHOTO_MAX_BYTES
        ):
            return TelegramMediaKind.PHOTO

        if mimetype == "video/mp4" and (
            len(attachment) <= TELEGRAM_FILE_MAX_BYTES
        ):
            return TelegramMediaKind.VIDEO

        # Send audio, documents, animations, oversized media, and unknown
        # types separately
        return TelegramMediaKind.SINGLE

    def _send_media_group(
        self,
        target: tuple,
        batch: list,
        kinds: list,
        payload: Optional[dict] = None,
    ) -> str:
        """Upload a batch of attachments as one Telegram album."""

        # Extract our target
        chat_id, topic = target

        # Prepare our payload
        data = {
            "chat_id": chat_id,
            "disable_notification": self.silent,
        }
        if topic:
            data["message_thread_id"] = topic

        url = f"{self.notify_url}{self.bot_token}/sendMediaGroup"

        # Link each album item to its uploaded file.
        media = []
        files = {}

        try:
            # Close every opened file, even when the upload fails
            with ExitStack() as stack:
                for no, (attachment, kind) in enumerate(zip(batch, kinds)):
                    if not attachment:
                        # We could not access the attachment
                        self.logger.error(
                            "Could not access attachment %s.",
                            (
                                attachment.url(privacy=True)
                                if isinstance(attachment, AttachBase)
                                else attachment
                            ),
                        )
                        return TelegramGroupResult.FAIL

                    field_name = f"file{no}"
                    files[field_name] = (
                        attachment.name or f"file{no:03}.dat",
                        stack.enter_context(attachment.open()),
                        attachment.mimetype,
                    )

                    item = {
                        "type": kind,
                        "media": f"attach://{field_name}",
                    }

                    # Telegram requires consistent placement on every item,
                    # including those without a caption.
                    if payload and "show_caption_above_media" in payload:
                        item["show_caption_above_media"] = payload[
                            "show_caption_above_media"
                        ]

                    # Telegram displays the caption on the first item only.
                    if not no:
                        item.update(payload or {})

                    media.append(item)

                data["media"] = dumps(media)

                self.logger.debug(
                    f"Telegram media group POST URL: {url} "
                    f"(cert_verify={self.verify_certificate!r})"
                )

                # Always call throttle before any remote server i/o is made
                self.throttle()

                r = requests.post(
                    url,
                    headers={"User-Agent": self.app_id},
                    files=files,
                    data=data,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

        except requests.RequestException as e:
            self.logger.warning(
                "A connection error occurred posting Telegram media group."
            )
            self.logger.debug(f"Socket Exception: {e!s}")
            return TelegramGroupResult.FAIL

        except OSError as e:
            # OSError also covers the legacy IOError name
            self.logger.warning(
                "An I/O error occurred reading a Telegram media group"
                " attachment."
            )
            self.logger.debug(f"I/O Exception: {e!s}")
            return TelegramGroupResult.FAIL

        if r.status_code == requests.codes.ok:
            # Content was sent successfully if we got here
            return TelegramGroupResult.OK

        # We had a problem
        status_str = NotifyTelegram.http_response_code_lookup(r.status_code)

        self.logger.warning(
            "Failed to send Telegram media group: {}{}error={}.".format(
                status_str,
                ", " if status_str else "",
                r.status_code,
            )
        )

        self.logger.debug("Response Details:\r\n%r", (r.content or b"")[:2000])

        # A rejected album may still work as separate messages
        return (
            TelegramGroupResult.RETRY
            if r.status_code == requests.codes.bad_request
            else TelegramGroupResult.FAIL
        )

    def _send_album_item(
        self,
        target: tuple,
        notify_type: NotifyType,
        attachment: AttachBase,
        kind: str,
        payload: dict,
    ) -> bool:
        """Send one attachment on its own while album mode is enabled."""

        # Try the attachment's usual endpoint first so media shows inline
        if self.send_media(
            target, notify_type, payload=dict(payload), attach=attachment
        ):
            return True

        if kind == TelegramMediaKind.SINGLE:
            # There is nothing else to try
            return False

        # Telegram refused the photo or video, so send it as a plain file
        self.logger.info(
            "Sending Telegram attachment %s as a document.",
            attachment.url(privacy=True),
        )
        return self.send_media(
            target,
            notify_type,
            payload=dict(payload),
            attach=attachment,
            document=True,
        )

    def _send_album_attachments(
        self,
        target: tuple,
        notify_type: NotifyType,
        attach: AppriseAttachment,
        payload: Optional[dict] = None,
    ) -> bool:
        """Send supported attachments in Telegram albums."""

        # Work out up front how each attachment wants to travel
        attachments = list(attach)
        kinds = [self._album_kind(x) for x in attachments]

        # Track each item so retries skip attachments already delivered.
        keys = [
            ("attachment", target, no) for no in range(1, len(attachments) + 1)
        ]

        # Only photos and videos can be grouped into an album
        grouped = (TelegramMediaKind.PHOTO, TelegramMediaKind.VIDEO)

        # Only the first thing we send carries the caption
        caption = payload if payload else {}

        no = 0
        while no < len(attachments):
            if self.is_delivered(keys[no]):
                # This one arrived on an earlier attempt, and took the
                # caption with it if it was first
                caption = {}
                no += 1
                continue

            # Group adjacent media without changing attachment order.
            end = no

            # Album uploads use memory, so cap each batch at 50 MB.
            total = 0
            while (
                end < len(attachments)
                and kinds[end] in grouped
                and end - no < TELEGRAM_MEDIA_GROUP_MAX
                and total + len(attachments[end]) <= TELEGRAM_FILE_MAX_BYTES
                and not self.is_delivered(keys[end])
            ):
                total += len(attachments[end])
                end += 1

            # Too few media for an album are sent one at a time
            result = (
                self._send_media_group(
                    target,
                    attachments[no:end],
                    kinds[no:end],
                    payload=caption,
                )
                if end - no >= TELEGRAM_MEDIA_GROUP_MIN
                else TelegramGroupResult.RETRY
            )

            if result == TelegramGroupResult.FAIL:
                # We failed; don't continue
                return False

            if result == TelegramGroupResult.RETRY:
                # Retry rejected or ungrouped items separately.
                end = max(end, no + 1)
                for idx in range(no, end):
                    if not self._send_album_item(
                        target,
                        notify_type,
                        attachments[idx],
                        kinds[idx],
                        caption if idx == no else {},
                    ):
                        # We failed; don't continue
                        return False

                    # Delivered; a retry can safely skip it
                    self.logger.info(
                        f"Sent Telegram attachment: {attachments[idx]}."
                    )
                    self.mark_delivered(keys[idx])

            else:
                # The whole album arrived together
                for idx in range(no, end):
                    self.logger.info(
                        f"Sent Telegram attachment: {attachments[idx]}."
                    )
                    self.mark_delivered(keys[idx])

            # The caption has been spent
            caption = {}
            no = end

        return True

    def _send_attachments(
        self,
        target: tuple,
        notify_type: NotifyType,
        attach: AppriseAttachment,
        payload: Optional[dict] = None,
    ) -> bool:
        """Sends our attachments."""

        if self.album:
            # Album mode groups eligible media instead of sending one
            # message per attachment
            return self._send_album_attachments(
                target, notify_type, attach, payload=payload
            )

        if payload is None:
            payload = {}
        has_error = False
        # Send our attachments now (if specified and if it exists)
        for no, attachment in enumerate(attach, start=1):
            attachment_key = ("attachment", target, no)
            if self.is_delivered(attachment_key):
                continue

            payload = payload if payload and no == 1 else {}
            payload.update(
                {
                    "title": (
                        attachment.name
                        if attachment.name
                        else f"file{no:03}.dat"
                    )
                }
            )

            if not self.send_media(
                target, notify_type, payload=payload, attach=attachment
            ):
                # We failed; don't continue
                has_error = True
                break

            self.logger.info(f"Sent Telegram attachment: {attachment}.")
            self.mark_delivered(attachment_key)

        return not has_error

    def _gen_rich_payload(self, body, title, notify_type):
        """Generates and validates our Rich Message 'blocks' content from
        our configured template.

        Returns the parsed InputRichMessage dictionary, or False if the
        template could not be loaded, read, parsed, or validated.
        """

        # Acquire our template attachment
        template = self.template[0]
        if not template:
            # We could not access the attachment
            self.logger.warning(
                "Could not access Telegram Rich Message template"
                f" {template.url(privacy=True)}."
            )
            return False

        # Take a copy of our token dictionary
        tokens = self.tokens.copy()

        # Apply some defaults template values
        tokens["app_body"] = body
        tokens["app_title"] = title
        tokens["app_type"] = notify_type.value
        tokens["app_id"] = self.app_id
        tokens["app_desc"] = self.app_desc
        tokens["app_color"] = self.color(notify_type)
        # app_color_hex is an explicit alias for app_color so templates
        # can reference the hex variant by a self-documenting name
        tokens["app_color_hex"] = self.color(notify_type)
        tokens["app_image_url"] = (
            self.image_url(notify_type) if self.include_image else None
        )
        tokens["app_url"] = self.app_url

        # Templates are always Rich Message JSON; enforce JSON escaping
        tokens["app_mode"] = TemplateType.JSON

        # Stringify substitutions before JSON escaping; preserve app_mode.
        safe_tokens = {
            k: (
                v
                if k == "app_mode" or isinstance(v, str)
                else ("" if v is None else str(v))
            )
            for k, v in tokens.items()
        }

        try:
            with open(template.path, encoding=self.asset.encoding) as fp:
                # Drop a byte order mark that some Windows editors add.
                content = apply_template(
                    fp.read().removeprefix("\ufeff"), **safe_tokens
                )

        except (OSError, LookupError, UnicodeDecodeError) as e:
            self.logger.warning(
                "Telegram Rich Message template"
                f" {template.url(privacy=True)} could not be read."
            )
            self.logger.debug("Template Exception: %s", str(e))
            return False

        # Parse and validate as JSON
        try:
            content = loads(content)

        except JSONDecodeError as e:
            self.logger.warning(
                "Telegram Rich Message template"
                f" {template.url(privacy=True)} contains invalid JSON."
            )
            self.logger.debug(f"JSONDecodeError: {e}")
            return False

        # Template must parse to a JSON object, not an array or scalar
        if not isinstance(content, dict):
            self.logger.warning(
                "Telegram Rich Message template"
                f" {template.url(privacy=True)} must be a JSON object"
                f" (got {type(content).__name__})."
            )
            return False

        # 'blocks' must be a non-empty list (Rich Message requirement)
        if (
            not isinstance(content.get("blocks"), list)
            or not content["blocks"]
        ):
            self.logger.warning(
                "Telegram Rich Message template"
                f" {template.url(privacy=True)} must contain"
                " a non-empty 'blocks' list."
            )
            return False

        # Every block must be a dict with a 'type' string
        if not all(
            isinstance(b, dict) and isinstance(b.get("type"), str)
            for b in content["blocks"]
        ):
            self.logger.warning(
                "Telegram Rich Message template"
                f" {template.url(privacy=True)} contains"
                " a block missing a 'type' string."
            )
            return False

        # Return the validated Rich Message content
        return content

    def _send_rich_message(self, body, title, notify_type, attach=None):
        """Sends a Telegram Rich Message (built from our configured
        template) to every target, followed by any attachments exactly as
        they would be sent for a normal notification."""

        # Generate our payload once; its content does not vary by target
        rich_message = self._gen_rich_payload(body, title, notify_type)
        if rich_message is False:
            return False

        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
        }

        url = "{}{}/{}".format(
            self.notify_url, self.bot_token, "sendRichMessage"
        )

        has_error = False
        for target in self.targets:
            chat_id, topic = target

            # Printable chat_id details
            pchat_id = f"{chat_id}" if not topic else f"{chat_id}:{topic}"

            payload = {"chat_id": chat_id, "rich_message": rich_message}
            if topic:
                payload["message_thread_id"] = topic
            if not self.preview:
                payload["link_preview_options"] = {"is_disabled": True}

            self.throttle()

            self.logger.debug(
                f"Telegram POST URL: {url} "
                f"(cert_verify={self.verify_certificate!r})"
            )
            self.logger.debug(f"Telegram Payload: {payload!s}")

            try:
                r = requests.post(
                    url,
                    data=dumps(payload),
                    headers=headers,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

                if r.status_code != requests.codes.ok:
                    status_str = NotifyTelegram.http_response_code_lookup(
                        r.status_code
                    )

                    # Extract JSON Payload
                    content = requests_json_payload(r)

                    # Try to get the error message if we can:
                    error_msg = (
                        content.get("description", "unknown")
                        if content
                        else None
                    )

                    self.logger.warning(
                        "Failed to send Telegram Rich Message to"
                        f" {pchat_id}: "
                        f"{error_msg if error_msg else status_str}, "
                        f"error={r.status_code}."
                    )
                    self.logger.debug(f"Response Details:\r\n{r.content}")

                    has_error = True
                    continue

            except requests.RequestException as e:
                self.logger.warning(
                    "A connection error occurred sending a Telegram"
                    f" Rich Message to {pchat_id}."
                )
                self.logger.debug(f"Socket Exception: {e!s}")

                has_error = True
                continue

            self.logger.info("Sent Telegram Rich Message.")

            # Attachments are untouched by Rich Message mode -- they are
            # always sent afterward, exactly as a normal notification
            # would send them.
            if (
                attach
                and self.attachment_support
                and not self._send_attachments(
                    target=target, notify_type=notify_type, attach=attach
                )
            ):
                has_error = True

        return not has_error

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol[0], self.bot_token)

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {
            "image": self.include_image,
            "detect": "yes" if self.detect_owner else "no",
            "silent": "yes" if self.silent else "no",
            "preview": "yes" if self.preview else "no",
            "album": "yes" if self.album else "no",
            "content": self.content,
            "mdv": TELEGRAM_MARKDOWN_VERSIONS[self.markdown_ver],
        }

        if self.topic:
            params["topic"] = self.topic

        if self.template:
            params["template"] = self.template[0].url(privacy=privacy)

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        # Store any Rich Message template token entries if specified
        params.update(self.url_kwargs(":", self.tokens, privacy))

        targets = []
        for chat_id, topic_ in self.targets:
            topic = topic_ if topic_ else self.topic

            targets.append(
                "".join(
                    [
                        (
                            NotifyTelegram.quote(f"{chat_id}", safe="@")
                            if isinstance(chat_id, str)
                            else f"{chat_id}"
                        ),
                        "" if not topic else f":{topic}",
                    ]
                )
            )

        # No need to check the user token because the user automatically gets
        # appended into the list of chat ids
        return "{schema}://{bot_token}/{targets}/?{params}".format(
            schema=self.secure_protocol[0],
            bot_token=self.pprint(self.bot_token, privacy, safe=""),
            targets="/".join(targets),
            params=NotifyTelegram.urlencode(params),
        )

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        return 1 if not self.targets else len(self.targets)

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        # This is a dirty hack; but it's the only work around to tgram://
        # messages since the bot_token has a colon in it. It invalidates a
        # normal URL.

        # This hack searches for this bogus URL and corrects it so we can
        # properly load it further down. The other alternative is to ask users
        # to actually change the colon into a slash (which will work too), but
        # it's more likely to cause confusion... So this is the next best thing
        # we also check for %3A (incase the URL is encoded) as %3A == :
        try:
            tgram = re.match(
                r"(?P<protocol>(?:{})://)".format(
                    "|".join(NotifyTelegram.secure_protocol)
                )
                + r"(bot)?(?P<prefix>([a-z0-9_-]+)"
                r"(:[a-z0-9_-]+)?@)?(?P<btoken_a>[0-9]+)(:|%3A)+"
                r"(?P<remaining>.*)$",
                url,
                re.I,
            )

        except (TypeError, AttributeError):
            # url is bad; force tgram to be None
            tgram = None

        if not tgram:
            # Content is simply not parseable
            return None

        if tgram.group("prefix"):
            # Try again
            results = NotifyBase.parse_url(
                "{}{}{}/{}".format(
                    tgram.group("protocol"),
                    tgram.group("prefix"),
                    tgram.group("btoken_a"),
                    tgram.group("remaining"),
                ),
                verify_host=False,
            )

        else:
            # Try again
            results = NotifyBase.parse_url(
                "{}{}/{}".format(
                    tgram.group("protocol"),
                    tgram.group("btoken_a"),
                    tgram.group("remaining"),
                ),
                verify_host=False,
            )

        if not results:
            # We're done early as we couldn't load the results
            return results

        # The first token is stored in the hostname
        bot_token_a = NotifyTelegram.unquote(results["host"])

        # Get a nice unquoted list of path entries
        entries = NotifyTelegram.split_path(results["fullpath"])
        if not entries:
            # Nothing follows the colon, so half of the token is missing
            return None

        # Now fetch the remaining tokens
        bot_token_b = entries.pop(0)

        bot_token = f"{bot_token_a}:{bot_token_b}"

        # Store our chat ids (as these are the remaining entries)
        results["targets"] = entries

        # content to be displayed 'before' or 'after' attachments
        if "content" in results["qsd"] and len(results["qsd"]["content"]):
            results["content"] = results["qsd"]["content"]

        # Support the 'to' variable so that we can support rooms this way too
        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyTelegram.parse_list(
                results["qsd"]["to"]
            )

        # Store our bot token
        results["bot_token"] = bot_token

        # Support Markdown Version
        if "mdv" in results["qsd"] and len(results["qsd"]["mdv"]):
            results["mdv"] = results["qsd"]["mdv"]

        # Support Thread Topic
        if "topic" in results["qsd"] and len(results["qsd"]["topic"]):
            results["topic"] = results["qsd"]["topic"]

        elif "thread" in results["qsd"] and len(results["qsd"]["thread"]):
            results["topic"] = results["qsd"]["thread"]

        # Silent (Sends the message Silently); users will receive
        # notification with no sound.
        results["silent"] = parse_bool(results["qsd"].get("silent", False))

        # Show Web Page Preview
        results["preview"] = parse_bool(results["qsd"].get("preview", False))

        # Group eligible photo/video attachments into Telegram media groups
        results["album"] = parse_bool(results["qsd"].get("album", False))

        # Include images with our message
        results["include_image"] = parse_bool(
            results["qsd"].get("image", False)
        )

        # Include images with our message
        results["detect_owner"] = parse_bool(
            results["qsd"].get("detect", not results["targets"])
        )

        # Rich Message Template Handling
        if "template" in results["qsd"] and results["qsd"]["template"]:
            results["template"] = NotifyTelegram.unquote(
                results["qsd"]["template"], normalize=True
            )

        # Store our Rich Message template tokens
        results["tokens"] = results["qsd:"]

        return results
