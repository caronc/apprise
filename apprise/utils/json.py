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

import base64
from datetime import datetime
import json
from typing import TypeVar

import requests

from ..common import AWARE_DATE_ISO_FORMAT, NAIVE_DATE_ISO_FORMAT
from ..locale import LazyTranslation

# The type of JSON a caller expects back; an object or a list
T = TypeVar("T", dict, list)


def requests_json_payload(
    response: requests.Response, expect: type[T] = dict
) -> T:
    """Return the JSON of a reply, or an empty ``expect`` if it can't be used.

    - A reply that is not valid JSON, or holds another type, returns empty.
    - Connection errors are not handled here; the caller does that.
    - The caller must still check if the service accepted the request.
    """
    try:
        # Convert the reply into a Python object
        content = json.loads(response.content)

    except (AttributeError, RecursionError, TypeError, ValueError):
        # We could not read the reply:
        # ValueError = the content is not valid JSON
        # TypeError = the content is None
        # AttributeError = there is no response, or it has no content
        # RecursionError = the content is nested too deeply to read

        # Return an empty object (or list)
        return expect()

    # Check that we got the type we were expecting
    if not isinstance(content, expect):
        # Valid JSON, but not something our caller can use
        # Return an empty object (or list)
        return expect()

    # Return our JSON payload
    return content


class AppriseJSONEncoder(json.JSONEncoder):
    """A JSON Encoder for handling Apprise internals."""

    def default(self, entry):
        # Handle dates
        if isinstance(entry, datetime):
            # Include the timezone if we have one
            return entry.strftime(
                AWARE_DATE_ISO_FORMAT
                if entry.tzinfo is not None
                else NAIVE_DATE_ISO_FORMAT
            )

        # Handle binary data; JSON can only store it as text
        elif isinstance(entry, bytes):
            return base64.b64encode(entry).decode("utf-8")

        # Handle sets and tuples; JSON only knows about lists
        elif isinstance(entry, (set, frozenset, tuple)):
            return list(entry)

        # Handle translations; use the translated text
        elif isinstance(entry, LazyTranslation):
            return str(entry)

        # Let Python raise an error for anything we do not support
        return super().default(entry)
