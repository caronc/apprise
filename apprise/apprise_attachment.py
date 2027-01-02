# BSD 2-Clause License
#
# Apprise - Push Notification Library.
# Copyright (c) 2027, Chris Caron <lead2gold@gmail.com>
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

from collections.abc import Iterator, Sequence, Set as AbstractSet
from typing import Any, Optional, Union

from .asset import AppriseAsset
from .attachment.base import AttachBase
from .attachment.file import AttachFile
from .attachment.http import AttachHTTP
from .common import ContentLocation
from .exception import AppriseImproperlyConfigured, AppriseInvalidData
from .logger import logger
from .manager_attachment import AttachmentManager
from .url import URLBase
from .utils.cwe312 import cwe312_loggable
from .utils.parse import GET_SCHEMA_RE, is_valid_text

# Grant access to our Notification Manager Singleton
A_MGR = AttachmentManager()


class AppriseAttachment:
    """Our Apprise Attachment File Manager."""

    def __init__(
        self,
        paths: Optional[
            Union[
                str,
                AttachBase,
                "AppriseAttachment",
                Sequence[Union[str, AttachBase, "AppriseAttachment"]],
                AbstractSet[Union[str, AttachBase, "AppriseAttachment"]],
            ]
        ] = None,
        asset: Optional[AppriseAsset] = None,
        cache: Optional[Union[bool, int]] = None,
        # Deprecated: use the asset's allow_path and allow_url instead
        location: Optional[Union[str, ContentLocation]] = None,
        **kwargs: Any,
    ) -> None:
        """Loads all of the paths/urls specified (if any).

        The path can either be a single string identifying one explicit
        location, otherwise you can pass in a series of locations to scan
        via a list.

        By default we cache our responses so that subsiquent calls does not
        cause the content to be retrieved again.  For local file references
        this makes no difference at all.  But for remote content, this does
        mean more then one call can be made to retrieve the (same) data.  This
        method can be somewhat inefficient if disabled.  Only disable caching
        if you understand the consequences.

        You can alternatively set the cache value to an int identifying the
        number of seconds the previously retrieved can exist for before it
        should be considered expired.

        Web content is always kept for at least 5 seconds, even with caching
        turned off, so sending to many services does not fetch it each time.

        A cache value given here is used instead of a ?cache= found in an
        attachment's URL.

        It's also worth nothing that the cache value is only set to elements
        that are not already of subclass AttachBase()

        ``location``: Deprecated; use the asset's ``allow_path`` and
        ``allow_url`` lists instead.  HOSTED stops files on this computer
        from being named as text, and INACCESSIBLE also stops web addresses.

        A local file given as text must also pass the asset's ``allow_path``
        and ``reject_path`` rules.  An attachment object built by the program
        itself is not checked.
        """

        # Initialize our attachment listings
        self.attachments = []

        # Set our cache flag
        self.cache = cache

        # Prepare our Asset Object
        self.asset = (
            asset if isinstance(asset, AppriseAsset) else AppriseAsset()
        )

        if location:
            # Deprecated: remove this block with the location argument
            logger.deprecate(
                "AppriseAttachment(location=) is deprecated; use"
                " AppriseAsset(allow_path=) and AppriseAsset(allow_url=)"
                " instead."
            )
            try:
                # Apply it to our own copy, leaving a shared asset untouched
                self.asset = self.asset.copy(
                    **AppriseAsset.location_preset(location)
                )

            except AppriseInvalidData:
                # Not the name of a location
                err = (
                    f"An invalid Attachment location ({location}) was "
                    "specified."
                )
                logger.warning(err)
                raise AppriseImproperlyConfigured(err) from None

        # Now parse any paths specified
        if paths is not None and not self.add(paths):
            raise AppriseImproperlyConfigured(
                "One or more attachments could not be added."
            )

    def add(
        self,
        attachments: Union[
            str,
            AttachBase,
            "AppriseAttachment",
            Sequence[Union[str, AttachBase, "AppriseAttachment"]],
            AbstractSet[Union[str, AttachBase, "AppriseAttachment"]],
        ],
        asset: Optional[AppriseAsset] = None,
        cache: Optional[Union[bool, int]] = None,
    ) -> bool:
        """Adds one or more attachments into our list.

        Passing another AppriseAttachment appends its entries in order,
        just as when it is supplied inside a list.

        By default we cache our responses so that subsiquent calls does not
        cause the content to be retrieved again.  For local file references
        this makes no difference at all.  But for remote content, this does
        mean more then one call can be made to retrieve the (same) data.  This
        method can be somewhat inefficient if disabled.  Only disable caching
        if you understand the consequences.

        You can alternatively set the cache value to an int identifying the
        number of seconds the previously retrieved can exist for before it
        should be considered expired.

        Web content is always kept for at least 5 seconds, even with caching
        turned off, so sending to many services does not fetch it each time.

        A cache value given here is used instead of a ?cache= found in an
        attachment's URL.

        It's also worth nothing that the cache value is only set to elements
        that are not already of subclass AttachBase()
        """
        # Initialize our return status
        return_status = True

        # Initialize our default cache value
        cache = cache if cache is not None else self.cache

        if asset is None:
            # prepare default asset
            asset = self.asset

        secure_logging = (
            asset.secure_logging if isinstance(asset, AppriseAsset) else True
        )

        if isinstance(attachments, (AttachBase, AppriseAttachment, str)):
            # store our instance
            attachments = (attachments,)

        elif not isinstance(attachments, (tuple, set, list)):
            logger.error(
                f"An invalid attachment url (type={type(attachments)}) was "
                "specified."
            )
            return False

        # Iterate over our attachments
        for attachment in attachments:
            if isinstance(attachment, str):
                logger.debug(
                    "Loading attachment: %s",
                    cwe312_loggable(attachment, secure_logging),
                )
                # Instantiate ourselves an object, this function throws or
                # returns None if it fails
                instance = AppriseAttachment.instantiate(
                    attachment, asset=asset, cache=cache
                )
                if not isinstance(instance, AttachBase):
                    return_status = False
                    continue

                if instance.cache is None:
                    # Neither the caller nor the URL chose; keep the content
                    instance.cache = True

                # A file or web address named as text must pass the asset's
                # allow and reject lists.  An attachment object the program
                # built itself (such as an upload it saved) is its own, and
                # is not checked.
                if isinstance(instance, AttachFile):
                    # Read from the checked path, whose links are already
                    # followed
                    instance.dirty_path = instance.asset.accepted_path(
                        instance.dirty_path
                    )
                    refused = instance.dirty_path is None

                else:
                    refused = isinstance(
                        instance, AttachHTTP
                    ) and not instance.asset.is_accepted_url(attachment)

                if refused:
                    logger.warning(
                        "Attachment was refused by the allow and reject"
                        " lists: %s",
                        cwe312_loggable(attachment, secure_logging),
                    )
                    return_status = False
                    continue

            elif isinstance(attachment, AppriseAttachment):
                # We were provided a list of Apprise Attachments
                # append our content together
                instance = attachment.attachments

            elif not isinstance(attachment, AttachBase):
                logger.warning(
                    f"An invalid attachment (type={type(attachment)}) was"
                    " specified."
                )
                return_status = False
                continue

            else:
                # our entry is of type AttachBase, so just go ahead and point
                # our instance to it for some post processing below
                instance = attachment

            # Add the initialized plugin to our attachment list.
            if isinstance(instance, list):
                self.attachments.extend(instance)

            else:
                self.attachments.append(instance)

        # Return our status
        return return_status

    @staticmethod
    def instantiate(
        url: str,
        asset: Optional[AppriseAsset] = None,
        cache: Optional[Union[bool, int]] = None,
        suppress_exceptions: bool = True,
    ) -> Optional[AttachBase]:
        """Returns the instance of a instantiated attachment plugin based on
        the provided Attachment URL.  If the url fails to be parsed, then None
        is returned.

        A specified cache value will over-ride anything set
        """
        # Prepare the asset before any URL can be written to a log.
        asset = asset if isinstance(asset, AppriseAsset) else AppriseAsset()
        loggable_url = cwe312_loggable(url, asset.secure_logging)

        # Attempt to acquire the schema at the very least to allow our
        # attachment based urls.
        schema = GET_SCHEMA_RE.match(url)
        if schema is None:
            # Plan B is to assume we're dealing with a file
            if not is_valid_text(url):
                # A path like this can not be written as a URL
                logger.warning("Unparseable file path; it is not valid text.")
                return None

            schema = "file"
            url = f"{schema}://{URLBase.quote(url)}"

        else:
            # Ensure our schema is always in lower case
            schema = schema.group("schema").lower()

            # Some basic validation
            if schema not in A_MGR:
                logger.warning(f"Unsupported schema {schema}.")
                return None

        # Parse the attachment URL into constructor arguments.
        results = A_MGR[schema].parse_url(url)

        if not results:
            # The attachment URL could not be parsed.
            logger.warning(f"Unparseable URL {loggable_url}.")
            return None

        # Prepare our Asset Object
        results["asset"] = asset

        if cache is not None:
            # Force an over-ride of the cache value to what we have specified
            results["cache"] = cache

        if suppress_exceptions:
            try:
                # Attempt to create an instance of our plugin using the parsed
                # URL information
                attach_plugin = A_MGR[results["schema"]](**results)

            except Exception:
                # the arguments are invalid or can not be used.
                logger.warning(f"Could not load URL: {loggable_url}")
                return None

        else:
            # Attempt to create an instance of our plugin using the parsed
            # URL information but don't wrap it in a try catch
            attach_plugin = A_MGR[results["schema"]](**results)

        return attach_plugin

    def sync(
        self,
        abort_on_error: bool = True,
        abort_if_empty: bool = True,
    ) -> bool:
        """Itereates over all of the attachments and retrieves them."""
        return (
            False
            if abort_if_empty and not self.attachments
            else (
                next((False for a in self.attachments if not a), True)
                if abort_on_error
                else next((True for a in self.attachments), True)
            )
        )

    def clear(self) -> None:
        """Empties our attachment list."""
        self.attachments[:] = []

    def size(self) -> int:
        """Returns the total size of accumulated attachments."""
        return sum(len(a) for a in self.attachments if len(a) > 0)

    def pop(self, index: int = -1) -> AttachBase:
        """Removes an indexed Apprise Attachment from the stack and returns it.

        by default the last element is poped from the list
        """
        # Remove our entry
        return self.attachments.pop(index)

    def __getitem__(self, index: int) -> AttachBase:
        """Returns the indexed entry of a loaded apprise attachments."""
        return self.attachments[index]

    def __bool__(self) -> bool:
        """Allows the Apprise object to be wrapped in an 'if statement'.

        True is returned if at least one service has been loaded.
        """
        return bool(self.attachments)

    def __iter__(self) -> Iterator[AttachBase]:
        """Returns an iterator to our attachment list."""
        return iter(self.attachments)

    def __len__(self) -> int:
        """Returns the number of attachment entries loaded."""
        return len(self.attachments)
