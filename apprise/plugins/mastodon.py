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

import contextlib
from copy import deepcopy
from datetime import datetime, timezone
from json import dumps, loads
import re
from typing import Any, Optional

import requests

from ..attachment.base import AttachBase
from ..common import NotifyFormat, NotifyImageSize, NotifyType
from ..conversion import commonmark_decode_backslash_escapes
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import PrivacyMode
from ..utils.parse import parse_bool, parse_choice, parse_list, validate_regex
from .base import NotifyBase

# Accept:
# - @username
# - username
# - username@host.com
# - @username@host.com
IS_USER = re.compile(
    r"^\s*@?(?P<user>[A-Z0-9_]+(?:@(?P<host>[A-Z0-9_.-]+))?)$", re.I
)

USER_DETECTION_RE = re.compile(
    r"(@[A-Z0-9_]+(?:@[A-Z0-9_.-]+)?)(?=$|[\s,.&()\[\]]+)", re.I
)

MENTION_DETECTION_RE = re.compile(
    r"(?<![\w@])(@[A-Z0-9_]+(?:@[A-Z0-9_.-]+)?)(?=$|[\s,.&()\[\]<>]+)",
    re.I,
)

HASHTAG_DETECTION_RE = re.compile(
    r"(?<![#%\w])(#[^\W_][\w]*)(?![#%\w])",
    re.I,
)

HASHTAG_VALUE_RE = re.compile(r"^[^\W_][\w]*$", re.I)

# A leading CommonMark heading such as "# Title" or "## Title ##".
# Closing markers and spaces are removed separately to keep matching fast.
LEADING_HEADING_RE = re.compile(
    r"\A {0,3}#{1,6}(?:[ \t]+(?P<title>.*))?(?=\r?\n|\Z)"
)


class MastodonMessageVisibility:
    """The visibility of any status message made."""

    # post visibility defaults to the accounts default-visibilty setting
    DEFAULT = "default"

    # post will be visible only to mentioned users
    # similar to a Twitter DM
    DIRECT = "direct"

    # post will be visible only to followers
    PRIVATE = "private"

    # post will be public but not appear on the public timeline
    UNLISTED = "unlisted"

    # post will be public
    PUBLIC = "public"


# Define the types in a list for validation purposes
MASTODON_MESSAGE_VISIBILITIES = (
    MastodonMessageVisibility.DEFAULT,
    MastodonMessageVisibility.DIRECT,
    MastodonMessageVisibility.PRIVATE,
    MastodonMessageVisibility.UNLISTED,
    MastodonMessageVisibility.PUBLIC,
)


class NotifyMastodon(NotifyBase):
    """A wrapper for Notify Mastodon Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Mastodon"

    # The services URL
    service_url = "https://joinmastodon.org"

    # The default protocol
    protocol = ("mastodon", "toot")

    # The default secure protocol
    secure_protocol = ("mastodons", "toots")

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/mastodon/"

    # Support attachments
    attachment_support = True

    # Allows the user to specify the NotifyImageSize object
    # Allows the user to specify the NotifyImageSize object; this is supported
    # through the webhook
    image_size = NotifyImageSize.XY_128

    # it is documented on the site that the maximum images per toot
    # is 4 (unless it's a GIF, then it's only 1)
    __toot_non_gif_images_batch = 4

    # Mastodon API Reference To Acquire Current Users Information
    # See: https://docs.joinmastodon.org/methods/accounts/
    # Requires Scope Element: read:accounts
    mastodon_whoami = "/api/v1/accounts/verify_credentials"

    # URL for posting media files
    mastodon_media = "/api/v1/media"

    # URL for posting status messages
    mastodon_toot = "/api/v1/statuses"

    # URL for posting direct messages
    mastodon_dm = "/api/v1/dm"

    # The title is not used
    title_maxlen = 0

    # The maximum size of the message
    mastodon_body_maxlen = 500

    # Default to text
    notify_format = NotifyFormat.TEXT

    # Mastodon is kind enough to return how many more requests we're allowed to
    # continue to make within it's header response as:
    # X-Rate-Limit-Reset: The epoc time (in seconds) we can expect our
    #                    rate-limit to be reset.
    # X-Rate-Limit-Remaining: an integer identifying how many requests we're
    #                        still allow to make.
    request_rate_per_sec = 0

    # For Tracking Purposes
    ratelimit_reset = datetime.now(timezone.utc).replace(tzinfo=None)

    # Default to 1000; users can send up to 1000 DM's and 2400 toot a day
    # This value only get's adjusted if the server sets it that way
    ratelimit_remaining = 1

    # Define object templates
    templates = (
        "{schema}://{token}@{host}",
        "{schema}://{token}@{host}:{port}",
        "{schema}://{token}@{host}/{targets}",
        "{schema}://{token}@{host}:{port}/{targets}",
    )

    # Define our template arguments
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "host": {
                "name": _("Hostname"),
                "type": "string",
                "required": True,
            },
            "token": {
                "name": _("Access Token"),
                "type": "string",
                "private": True,
                "required": True,
            },
            "port": {
                "name": _("Port"),
                "type": "int",
                "min": 1,
                "max": 65535,
            },
            "target_user": {
                "name": _("Target User"),
                "type": "string",
                "prefix": "@",
                "map_to": "targets",
            },
            "targets": {
                "name": _("Targets"),
                "type": "list:string",
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "token": {
                "alias_of": "token",
            },
            "visibility": {
                "name": _("Visibility"),
                "type": "choice:string",
                "values": MASTODON_MESSAGE_VISIBILITIES,
                "default": MastodonMessageVisibility.DEFAULT,
            },
            "spoiler": {
                "name": _("Spoiler Text"),
                "type": "string",
            },
            "key": {
                "name": _("Idempotency-Key"),
                "type": "string",
            },
            "language": {
                "name": _("Language Code"),
                "type": "string",
            },
            "cache": {
                "name": _("Cache Results"),
                "type": "bool",
                "default": True,
            },
            "sensitive": {
                "name": _("Sensitive Attachments"),
                "type": "bool",
                "default": False,
            },
            "to": {
                "alias_of": "targets",
            },
            "batch": {
                "name": _("Batch Mode"),
                "type": "bool",
                "default": True,
            },
            # Explicit mention and hashtag targets. Examples:
            #  - ping=@caronc,@alice@example.com
            #  - ping=#apprise,#notifications
            "ping": {
                "name": _("Ping Users/Tags"),
                "type": "list:string",
            },
        },
    )

    def __init__(
        self,
        token=None,
        targets=None,
        batch=True,
        sensitive=None,
        spoiler=None,
        visibility=None,
        cache=True,
        key=None,
        language=None,
        ping=None,
        **kwargs,
    ):
        """Initialize Notify Mastodon Object."""
        super().__init__(**kwargs)

        # Set our schema
        self.schema = "https" if self.secure else "http"

        # Initialize our cache value
        self._whoami_cache = None

        self.token = validate_regex(token)
        if not self.token:
            msg = "An invalid Mastodon Access Token was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        if visibility:
            # Input is a string; attempt to get the lookup from our
            # sound mapping
            vis = (
                "invalid"
                if not isinstance(visibility, str)
                else visibility.lower().strip()
            )

            # This little bit of black magic allows us to match against
            # against multiple versions of the same string
            # ... etc
            self.visibility = parse_choice(vis, MASTODON_MESSAGE_VISIBILITIES)

            if self.visibility not in MASTODON_MESSAGE_VISIBILITIES:
                msg = (
                    f"The Mastodon visibility specified ({visibility}) is"
                    " invalid."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        else:
            self.visibility = self.template_args["visibility"]["default"]

        # Prepare our URL
        self.api_url = f"{self.schema}://{self.host}"

        if isinstance(self.port, int):
            self.api_url += f":{self.port}"

        # Set Cache Flag
        self.cache = cache

        # Prepare Image Batch Mode Flag
        self.batch = (
            self.template_args["batch"]["default"] if batch is None else batch
        )

        # Images to be marked sensitive
        self.sensitive = (
            self.template_args["sensitive"]["default"]
            if sensitive is None
            else sensitive
        )

        # Text marked as being a spoiler
        self.spoiler = spoiler if isinstance(spoiler, str) else None

        # Idempotency Key
        self.idempotency_key = key if isinstance(key, str) else None

        # Over-ride default language (ISO 639) (e.g: en, fr, es, etc)
        self.language = language if isinstance(language, str) else None

        # Our target users
        self.targets = []
        self.hashtags = []
        tag_seen = set()

        # Track any errors
        has_error = False

        # Identify our targets
        for target in parse_list(targets):
            match = IS_USER.match(target)
            if match and match.group("user"):
                self.targets.append("@" + match.group("user"))
                continue

            normalized = self.normalize_ping_token(target)
            if normalized and normalized.startswith("#"):
                key = normalized.casefold()
                if key not in tag_seen:
                    tag_seen.add(key)
                    self.hashtags.append(normalized)
                continue

            has_error = True
            self.logger.warning(
                f"Dropped invalid Mastodon target ({target}) specified.",
            )

        if has_error and not (self.targets or self.hashtags):
            # We have specified that we want to notify one or more individual
            # and we failed to load any of them.  Since it's also valid to
            # notify no one at all (which means we notify ourselves), it's
            # important we don't switch from the users original intentions
            msg = "No Mastodon targets to notify."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Ping targets (tokens from URL, already split by parse_list)
        self.ping = []
        ping_seen = set()
        for target in parse_list(ping):
            normalized = self.normalize_ping_token(target)
            if not normalized:
                continue

            key = normalized.casefold()
            if key not in ping_seen:
                ping_seen.add(key)
                self.ping.append(normalized)

        return

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (
            self.secure_protocol[0],
            self.token,
            self.host,
            self.port if self.port else (443 if self.secure else 80),
        )

    @property
    def body_maxlen(self):
        """Return the body space available after configured status tokens."""

        tokens = self.ping_tokens(
            " ".join(self.targets + self.hashtags + self.ping),
            normalize=True,
        )
        return max(
            self.mastodon_body_maxlen - len(self.ping_payload(tokens)), 0
        )

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {
            "visibility": self.visibility,
            "batch": "yes" if self.batch else "no",
            "sensitive": "yes" if self.sensitive else "no",
            "cache": "yes" if self.cache else "no",
        }

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        if self.spoiler:
            # Our Spoiler if one was specified
            params["spoiler"] = self.spoiler

        if self.idempotency_key:
            # Our Idempotency Key
            params["key"] = self.idempotency_key

        if self.language:
            # Override Language
            params["language"] = self.language

        if self.ping:
            params["ping"] = ",".join(self.ping)

        default_port = 443 if self.secure else 80
        return "{schema}://{token}@{host}{port}/{targets}?{params}".format(
            schema=(
                self.secure_protocol[0] if self.secure else self.protocol[0]
            ),
            token=self.pprint(
                self.token, privacy, mode=PrivacyMode.Secret, safe=""
            ),
            # never encode hostname since we're expecting it to be a valid one
            host=self.host,
            port=(
                ""
                if self.port is None or self.port == default_port
                else f":{self.port}"
            ),
            targets="/".join(
                [
                    NotifyMastodon.quote(x, safe="@")
                    for x in self.targets + self.hashtags
                ]
            ),
            params=NotifyMastodon.urlencode(params),
        )

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        targets = len(self.targets)
        return targets if targets > 0 else 1

    def dialect_convert(
        self,
        body: str,
        body_format: Optional[NotifyFormat] = None,
        *args: Any,
        **kwargs: Any,
    ) -> str:
        """Turn CommonMark into the plain text a Mastodon status expects.

        - A leading ``# title`` heading becomes a plain first line.
        - Backslash escapes are removed so text reads as it was written.
        """
        if body_format != NotifyFormat.MARKDOWN:
            return body

        def _heading(match: re.Match) -> str:
            """Return a heading's title without its closing "#" run."""
            title = match.group("title") or ""

            # A carriage return right before the new line is not part
            # of the title; keep it after the title instead
            cr = ""
            if title.endswith("\r") and match.end() < len(body):
                title, cr = title[:-1], "\r"

            # Drop trailing spaces, then a closing "#" run, but only
            # when a space separates that run from the title or the run
            # is all there is
            title = title.rstrip(" \t")
            text = title.rstrip("#")
            if text != title and (not text or text.endswith((" ", "\t"))):
                title = text.rstrip(" \t")

            return title + cr

        # Statuses are plain text, so a heading is just its own line
        body = LEADING_HEADING_RE.sub(_heading, body, count=1)

        # Drop the escapes so mentions and hashtags stay intact
        return commonmark_decode_backslash_escapes(body)

    def send(
        self,
        body,
        title="",
        notify_type=NotifyType.INFO,
        attach=None,
        **kwargs,
    ):
        """Wrapper to _send since we can alert more then one channel."""

        # Build a list of our attachments
        attachments = []

        targets = set()
        if self.visibility == MastodonMessageVisibility.DIRECT:
            # Smart Target Detection for Direct Messages; this prevents us
            # from adding @user entries that were already placed in the body.
            users = set(MENTION_DETECTION_RE.findall(body))
            targets = set(self.targets) - users
            if not self.targets:
                result = self._whoami(lazy=self.cache)
                if not result:
                    # Could not access our status
                    return False

                myself = "@" + next(iter(result.keys()))
                if myself not in users:
                    targets.add(myself)

        if attach and self.attachment_support:
            # We need to upload our payload first so that we can source it
            # in remaining messages
            for attachment in attach:
                # Perform some simple error checking
                if not attachment:
                    # We could not access the attachment
                    self.logger.error(
                        "Could not access attachment"
                        f" {attachment.url(privacy=True)}."
                    )
                    return False

                #
                # Images (PNG, JPG, GIF) up to 8MB.
                #  - Images will be downscaled to 1.6 megapixels (enough for a
                #    1280x1280 image).
                #  -  Up to 4 images can be attached.
                #  -  Animated GIFs are converted to soundless MP4s like on
                #     Imgur/Gfycat (GIFV).
                #  - You can also upload soundless MP4 and WebM, which will
                #     be handled the same way.
                # Videos (MP4, M4V, MOV, WebM) up to 40MB.
                #  - Video will be transcoded to H.264 MP4 with a maximum
                #     bitrate of 1300kbps and framerate of 60fps.
                # Audio (MP3, OGG, WAV, FLAC, OPUS, AAC, M4A, 3GP) up to 40MB.
                #  - Audio will be transcoded to MP3 using V2 VBR (roughly
                #      192kbps).
                if not re.match(
                    r"^(image|video|audio)/.*", attachment.mimetype, re.I
                ):
                    # Only support images at this time
                    self.logger.warning(
                        "Ignoring unsupported Mastodon attachment"
                        f" {attachment.url(privacy=True)}."
                    )
                    continue

                self.logger.debug(
                    "Preparing Mastodon attachment"
                    f" {attachment.url(privacy=True)}"
                )

                # Upload our image and get our id associated with it
                postokay, response = self._request(
                    self.mastodon_media,
                    payload=attachment,
                )

                if not postokay:
                    # We can't post our attachment
                    if response and "authorized scopes" in response.get(
                        "error", ""
                    ):
                        self.logger.warning(
                            "Failed to Send Attachment to Mastodon: "
                            "missing scope: write:media"
                        )

                    # All other failures should cause us to abort
                    return False

                if not (isinstance(response, dict) and response.get("id")):
                    self.logger.debug(
                        "Could not attach the file to Mastodon: %s (mime=%s)",
                        attachment.name,
                        attachment.mimetype,
                    )
                    continue

                # If we get here, our output will look something like this:
                # {
                #  'id': '12345',
                #  'type': 'image',
                #  'url': 'https://.../6dad4663a.jpeg',
                #  'preview_url': 'https://.../adde6dad4663a.jpeg',
                #  'remote_url': None,
                #  'preview_remote_url': None,
                #  'text_url': None,
                #  'meta': {
                #     'original': {
                #       'width': 640,
                #       'height': 640,
                #       'size': '640x640',
                #       'aspect': 1.0
                #      },
                #     'small': {
                #       'width': 400,
                #       'height': 400,
                #       'size': '400x400',
                #       'aspect': 1.0
                #      }
                #  },
                #  'description': None,
                #  'blurhash': 'UmIsdJnT^mX4V@XQofnQ~Ebq%4o3ofnQjZbt'
                # }
                response.update(
                    {
                        # Update our response to additionally include the
                        # attachment details
                        "file_name": attachment.name,
                        "file_mime": attachment.mimetype,
                        "file_path": attachment.path,
                    }
                )

                # Save our pre-prepared payload for attachment posting
                attachments.append(response)

        ping_tokens = []
        seen = {target.casefold() for target in targets}
        if self.notify_format == NotifyFormat.TEXT:
            self.ping_tokens(body, seen=seen)

        # Markdown content can carry visible mention and hashtag tokens.
        # Other formats only append explicitly configured ping values.
        if self.notify_format == NotifyFormat.MARKDOWN:
            ping_tokens.extend(self.ping_tokens(body, seen=seen))
            if self.targets or self.hashtags or self.ping:
                ping_tokens.extend(
                    self.ping_tokens(
                        " ".join(self.targets + self.hashtags + self.ping),
                        normalize=True,
                        seen=seen,
                    )
                )

        # Non-markdown content is not scanned for mention or hashtag tokens.
        elif self.targets or self.hashtags or self.ping:
            ping_tokens.extend(
                self.ping_tokens(
                    " ".join(self.targets + self.hashtags + self.ping),
                    normalize=True,
                    seen=seen,
                )
            )

        status = "{} {}".format(" ".join(targets), body) if targets else body
        status += self.ping_payload(ping_tokens)

        payload = {
            "status": status,
            "sensitive": self.sensitive,
        }

        # Handle Visibility Flag
        if self.visibility != MastodonMessageVisibility.DEFAULT:
            payload["visibility"] = self.visibility

        # Set Spoiler text (if set)
        if self.spoiler:
            payload["spoiler_text"] = self.spoiler

        # Set Idempotency-Key (if set)
        if self.idempotency_key:
            payload["Idempotency-Key"] = self.idempotency_key

        # Set Language
        if self.language:
            payload["language"] = self.language

        payloads = []
        if not attachments:
            payloads.append(payload)

        else:
            # Group our images if batch is set to do so
            batch_size = (
                1 if not self.batch else self.__toot_non_gif_images_batch
            )

            # Track our batch control in our message generation
            batches = []
            batch = []
            for attachment in attachments:
                batch.append(attachment["id"])
                # Mastodon supports batching images together.  This allows
                # the batching of multiple images together.  Mastodon also
                # makes it clear that you can't batch `gif` files; they need
                # to be separate.  So the below preserves the ordering that
                # a user passed their attachments in.  if 4-non-gif images
                # are passed, they are all part of a single message.
                #
                # however, if they pass in image, gif, image, gif.  The
                # gif's inbetween break apart the batches so this would
                # produce 4 separate toots.
                #
                # If you passed in, image, image, gif, image. <- This would
                # produce 3 images (as the first 2 images could be lumped
                # together as a batch)
                if (
                    not re.match(
                        r"^image/(png|jpe?g)", attachment["file_mime"], re.I
                    )
                    or len(batch) >= batch_size
                ):
                    batches.append(batch)
                    batch = []

            if batch:
                batches.append(batch)

            for no, media_ids in enumerate(batches):
                payload_ = deepcopy(payload)
                payload_["media_ids"] = media_ids

                if no or not body:
                    # strip text and replace it with the image representation
                    payload_["status"] = f"{no + 1:02d}/{len(batches):02d}"
                    # No longer sensitive information
                    payload_["sensitive"] = False
                    if self.idempotency_key:
                        # Support multiposts while a Idempotency Key has been
                        # defined
                        payload_["Idempotency-Key"] = (
                            f"{self.idempotency_key}-part{no:02d}"
                        )
                payloads.append(payload_)

        # Error Tracking
        has_error = False

        for no, payload in enumerate(payloads, start=1):
            # Skip a post that already went out so a retry does not
            # publish it twice.
            if self.is_delivered(no):
                continue

            postokay, response = self._request(self.mastodon_toot, payload)
            if not postokay:
                # Track our error
                has_error = True

                # We can't post our attachment
                if response and "authorized scopes" in response.get(
                    "error", ""
                ):
                    self.logger.warning(
                        "Failed to Send Status to Mastodon: "
                        "missing scope: write:statuses"
                    )

                continue

            # Example Attachment Output:
            # {
            #    "id":"109315796435904505",
            #    "created_at":"2022-11-09T20:44:39.017Z",
            #    "in_reply_to_id":null,
            #    "in_reply_to_account_id":null,
            #    "sensitive":false,
            #    "spoiler_text":"",
            #    "visibility":"public",
            #    "language":"en",
            #    "uri":"https://host/users/caronc/statuses/109315796435904505",
            #    "url":"https://host/@caronc/109315796435904505",
            #    "replies_count":0,
            #    "reblogs_count":0,
            #    "favourites_count":0,
            #    "edited_at":null,
            #    "favourited":false,
            #    "reblogged":false,
            #    "muted":false,
            #    "bookmarked":false,
            #    "pinned":false,
            #    "content":"<p>test</p>",
            #    "reblog":null,
            #    "application":{
            #       "name":"Apprise Notifications",
            #       "website":"https://github.com/caronc/apprise"
            #    },
            #    "account":{
            #       "id":"109310334138718878",
            #       "username":"caronc",
            #       "acct":"caronc",
            #       "display_name":"Chris",
            #       "locked":false,
            #       "bot":false,
            #       "discoverable":false,
            #       "group":false,
            #       "created_at":"2022-11-08T00:00:00.000Z",
            #       "note":"content",
            #       "url":"https://host/@caronc",
            #       "avatar":"https://host/path/file.png",
            #       "avatar_static":"https://host/path/file.png",
            #       "header":"https://host/headers/original/missing.png",
            #       "header_static":"https://host/path/missing.png",
            #       "followers_count":0,
            #       "following_count":0,
            #       "statuses_count":15,
            #       "last_status_at":"2022-11-09",
            #       "emojis":[
            #
            #       ],
            #       "fields":[
            #
            #       ]
            #    },
            #    "media_attachments":[
            #       {
            #          "id":"109315796405707501",
            #          "type":"image",
            #          "url":"https://host/path/file.jpeg",
            #          "preview_url":"https://host/path/file.jpeg",
            #          "remote_url":null,
            #          "preview_remote_url":null,
            #          "text_url":null,
            #          "meta":{
            #             "original":{
            #                "width":640,
            #                "height":640,
            #                "size":"640x640",
            #                "aspect":1.0
            #             },
            #             "small":{
            #                "width":400,
            #                "height":400,
            #                "size":"400x400",
            #                "aspect":1.0
            #             }
            #          },
            #          "description":null,
            #          "blurhash":"UmIsdJnT^mX4V@XQofnQ~Ebq%4o3ofnQjZbt"
            #       }
            #    ],
            #    "mentions":[
            #
            #    ],
            #    "tags":[
            #
            #    ],
            #    "emojis":[
            #
            #    ],
            #    "card":null,
            #    "poll":null
            # }

            try:
                url = "{}/web/@{}".format(
                    self.api_url, response["account"]["username"]
                )

            except (KeyError, TypeError):
                url = "unknown"

            self.logger.debug(
                "Mastodon [%.2d/%.2d] (%d attached) delivered to %s",
                no,
                len(payloads),
                len(payload.get("media_ids", [])),
                url,
            )

            self.logger.info(
                "Sent [%.2d/%.2d] Mastodon notification as public toot.",
                no,
                len(payloads),
            )

            # Delivered; a retry can safely skip this post.
            self.mark_delivered(no)

        return not has_error

    def ping_tokens(self, *args, normalize=False, seen=None):
        """
        Takes one or more strings and returns Mastodon-recognizable mention
        and hashtag tokens detected within.
        """

        results = []
        seen = seen if seen is not None else set()

        for arg in args:
            if normalize:
                for token in parse_list(arg):
                    normalized = self.normalize_ping_token(token)
                    if not normalized:
                        continue

                    key = normalized.casefold()
                    if key not in seen:
                        seen.add(key)
                        results.append(normalized)

                continue

            for token in MENTION_DETECTION_RE.findall(arg):
                key = token.casefold()
                if key not in seen:
                    seen.add(key)
                    results.append(token)

            for token in HASHTAG_DETECTION_RE.findall(arg):
                if not self.valid_hashtag(token):
                    continue

                key = token.casefold()
                if key not in seen:
                    seen.add(key)
                    results.append(token)

        return results

    @staticmethod
    def ping_payload(tokens):
        """Return a status suffix from one or more ping tokens."""

        return (" " + " ".join(tokens)) if tokens else ""

    @staticmethod
    def normalize_ping_token(token):
        """Normalize a configured ping token into a mention or hashtag."""

        token = token.strip()
        if not token:
            return None

        match = IS_USER.match(token)
        if match and token.startswith("@") and match.group("user"):
            return "@" + match.group("user")

        if token.startswith("#"):
            return token if NotifyMastodon.valid_hashtag(token) else None

        return None

    @staticmethod
    def valid_hashtag(token):
        """Return True if a token is a valid Mastodon hashtag."""

        value = token[1:] if token.startswith("#") else token
        if not HASHTAG_VALUE_RE.match(value):
            return False

        return not value.replace("_", "").isdecimal()

    def _whoami(self, lazy=True):
        """Looks details of current authenticated user."""

        if lazy and self._whoami_cache is not None:
            # Use cached response
            return self._whoami_cache

        # Send Mastodon Whoami request
        postokay, response = self._request(
            self.mastodon_whoami,
            method="GET",
        )

        if postokay:
            # Sample Response:
            # {
            #   'id': '12345',
            #   'username': 'caronc',
            #   'acct': 'caronc',
            #   'display_name': 'Chris',
            #   'locked': False,
            #   'bot': False,
            #   'discoverable': False,
            #   'group': False,
            #   'created_at': '2022-11-08T00:00:00.000Z',
            #   'note': 'details',
            #   'url': 'https://noc.social/@caronc',
            #   'avatar': 'https://host/path/image.png',
            #   'avatar_static': 'https://host/path/image.png',
            #   'header': 'https://host/path/missing.png',
            #   'header_static': 'https://host/path/missing.png',
            #   'followers_count': 0,
            #   'following_count': 0,
            #   'statuses_count': 2,
            #   'last_status_at': '2022-11-09',
            #   'source': {
            #     'privacy': 'public',
            #     'sensitive': False,
            #     'language': None,
            #     'note': 'details',
            #     'fields': [],
            #     'follow_requests_count': 0
            #   },
            #   'emojis': [],
            #   'fields': []
            # }
            with contextlib.suppress(TypeError, KeyError):
                # Cache our response for future references
                self._whoami_cache = {response["username"]: response["id"]}

        elif response and "authorized scopes" in response.get("error", ""):
            self.logger.warning(
                "Failed to lookup Mastodon Auth details; "
                "missing scope: read:accounts"
            )

        return self._whoami_cache if postokay else {}

    def _request(self, path, payload=None, method="POST"):
        """Wrapper to Mastodon API requests object."""

        headers = {
            "User-Agent": self.app_id,
            "Authorization": f"Bearer {self.token}",
        }

        data = None
        files = None

        # Prepare our message
        url = f"{self.api_url}{path}"

        # Some Debug Logging
        self.logger.debug(
            f"Mastodon {method} URL:"
            f" {url} (cert_verify={self.verify_certificate})"
        )

        # Open our attachment path if required:
        if isinstance(payload, AttachBase):
            # prepare payload
            files = {
                "file": (
                    payload.name,
                    # file handle is safely closed in `finally`; inline open
                    # is intentional
                    open(payload.path, "rb"),  # noqa: SIM115
                    "application/octet-stream",
                )
            }

            # Provide a description
            data = {
                "description": payload.name,
            }

        else:
            headers["Content-Type"] = "application/json"
            data = dumps(payload)
            self.logger.debug(f"Mastodon Payload: {payload!s}")

        # Default content response object
        content = {}

        # By default set wait to None
        wait = None

        if self.ratelimit_remaining == 0:
            # Determine how long we should wait for or if we should wait at
            # all. This isn't fool-proof because we can't be sure the client
            # time (calling this script) is completely synced up with the
            # Mastodon server.  One would hope we're on NTP and our clocks are
            # the same allowing this to role smoothly:

            now = datetime.now(timezone.utc).replace(tzinfo=None)
            if now < self.ratelimit_reset:
                # We need to throttle for the difference in seconds
                # We add 0.5 seconds to the end just to allow a grace
                # period.
                wait = (self.ratelimit_reset - now).total_seconds() + 0.5

        # Always call throttle before any remote server i/o is made;
        self.throttle(wait=wait)

        # acquire our request mode
        fn = requests.post if method == "POST" else requests.get

        try:
            r = fn(
                url,
                data=data,
                files=files,
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            try:
                content = loads(r.content)

            except (AttributeError, TypeError, ValueError):
                # ValueError = r.content is Unparsable
                # TypeError = r.content is None
                # AttributeError = r is None
                content = {}

            if r.status_code not in (
                requests.codes.ok,
                requests.codes.created,
                requests.codes.accepted,
            ):
                # We had a problem
                status_str = NotifyMastodon.http_response_code_lookup(
                    r.status_code
                )

                self.logger.warning(
                    "Failed to send Mastodon {} to {}: {}error={}.".format(
                        method, url, ", " if status_str else "", r.status_code
                    )
                )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )

                # Mark our failure
                return (False, content)

            try:
                # Capture rate limiting if possible
                self.ratelimit_remaining = int(
                    r.headers.get("X-RateLimit-Remaining")
                )
                self.ratelimit_reset = datetime.fromtimestamp(
                    int(r.headers.get("X-RateLimit-Limit")), timezone.utc
                ).replace(tzinfo=None)

            except (TypeError, ValueError):
                # This is returned if we could not retrieve this information
                # gracefully accept this state and move on
                pass

        except requests.RequestException as e:
            self.logger.warning(
                f"Exception received when sending Mastodon {method} to {url}: "
            )
            self.logger.debug(f"Socket Exception: {e!s}")

            # Mark our failure
            return (False, content)

        except OSError as e:
            self.logger.warning(
                "An I/O error occurred while handling {}.".format(
                    payload.name
                    if isinstance(payload, AttachBase)
                    else payload
                )
            )
            self.logger.debug(f"I/O Exception: {e!s}")
            return (False, content)

        finally:
            # Close our file (if it's open) stored in the second element
            # of our files tuple (index 1)
            if files:
                files["file"][1].close()

        return (True, content)

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        if isinstance(url, str):
            base, sep, query = url.partition("?")
            url = base.replace("/#", "/%23") + sep + query

        results = NotifyBase.parse_url(url)
        if not results:
            # We're done early as we couldn't load the results
            return results

        if "token" in results["qsd"] and len(results["qsd"]["token"]):
            results["token"] = NotifyMastodon.unquote(results["qsd"]["token"])

        elif not results["password"] and results["user"]:
            results["token"] = NotifyMastodon.unquote(results["user"])

        # Apply our targets
        results["targets"] = NotifyMastodon.split_path(results["fullpath"])

        # The defined Mastodon visibility
        if "visibility" in results["qsd"] and len(
            results["qsd"]["visibility"]
        ):
            # Simplified version
            results["visibility"] = NotifyMastodon.unquote(
                results["qsd"]["visibility"]
            )

        elif results["schema"].startswith("toot"):
            results["visibility"] = MastodonMessageVisibility.PUBLIC

        # Get Idempotency Key (if specified)
        if "key" in results["qsd"] and len(results["qsd"]["key"]):
            results["key"] = NotifyMastodon.unquote(results["qsd"]["key"])

        # Get Spoiler Text
        if "spoiler" in results["qsd"] and len(results["qsd"]["spoiler"]):
            results["spoiler"] = NotifyMastodon.unquote(
                results["qsd"]["spoiler"]
            )

        # Get Language (if specified)
        if "language" in results["qsd"] and len(results["qsd"]["language"]):
            results["language"] = NotifyMastodon.unquote(
                results["qsd"]["language"]
            )

        # Extract ping targets, comma/space separated
        if "ping" in results["qsd"]:
            results["ping"] = NotifyMastodon.unquote(results["qsd"]["ping"])

        # Get Sensitive Flag (for Attachments)
        results["sensitive"] = parse_bool(
            results["qsd"].get(
                "sensitive",
                NotifyMastodon.template_args["sensitive"]["default"],
            )
        )

        # Get Cache Flag
        results["cache"] = parse_bool(
            results["qsd"].get(
                "cache", NotifyMastodon.template_args["cache"]["default"]
            )
        )

        # Get Batch Mode Flag
        results["batch"] = parse_bool(
            results["qsd"].get(
                "batch", NotifyMastodon.template_args["batch"]["default"]
            )
        )

        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyMastodon.parse_list(
                results["qsd"]["to"]
            )

        return results
