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

from datetime import date, datetime
import hashlib
import re
import sys
import threading
import time
from typing import Any, Optional
from urllib.parse import quote as _quote, unquote as _unquote
from xml.sax.saxutils import escape as sax_escape

from .asset import AppriseAsset
from .locale import gettext_lazy as _
from .logger import logger
from .tag import AppriseTag
from .utils.cwe312 import cwe312_word, is_secret_option
from .utils.parse import (
    URL_PATH_SAFE_CHARS,
    URLDecodedStr,
    parse_bool,
    parse_list,
    parse_phone_no,
    parse_url,
    urlencode,
)

# Used to break a path list into parts
PATHSPLIT_LIST_DELIM = re.compile(r"[ \t\r\n,\\/]+")

# Maps shorthand token keys to their canonical kwarg names.  Applied by
# post_process_parse_url_results() for URL-parsed results, and imported by
# the YAML config layer (config/base.py) to normalize YAML tokens that
# bypass parse_url() entirely.  Add new aliases here to extend support.
URL_TOKEN_ALIASES = {
    # 'pass' is the conventional URL shorthand for 'password'
    "pass": "password",
}


class PrivacyMode:
    # Defines different privacy modes strings can be printed as
    # Astrisk sets 4 of them: e.g. ****
    # This is used for passwords
    Secret = "*"

    # Outer takes the first and last character displaying them with
    # 3 dots between.  Hence, 'i-am-a-token' would become 'i...n'
    Outer = "o"

    # Displays the last four characters
    Tail = "t"


# Define the HTML Lookup Table
HTML_LOOKUP = {
    400: "Bad Request - Unsupported Parameters.",
    401: "Verification Failed.",
    404: "Page not found.",
    405: "Method not allowed.",
    500: "Internal server error.",
    503: "Servers are overloaded.",
}


class URLBase:
    """This is the base class for all URL Manipulation."""

    # The default descriptive name associated with the URL
    service_name = None

    # The default simple (insecure) protocol
    # all inheriting entries must provide their protocol lookup
    # protocol:// (in this example they would specify 'protocol')
    protocol = None

    # The default secure protocol
    # all inheriting entries must provide their protocol lookup
    # protocols:// (in this example they would specify 'protocols')
    # This value can be the same as the defined protocol.
    secure_protocol = None

    # Throttle
    request_rate_per_sec = 0

    # The connect timeout is the number of seconds Requests will wait for your
    # client to establish a connection to a remote machine (corresponding to
    # the connect()) call on the socket.
    socket_connect_timeout = 4.0

    # The read timeout is the number of seconds the client will wait for the
    # server to send a response.
    socket_read_timeout = 4.0

    # provide the information required to allow for unique id generation when
    # calling url_id().  Over-ride this in calling classes. Calling classes
    # should set this to false if there can be no url_id generated
    url_identifier = None

    # Tracks the last generated url_id() to prevent regeneration; initializes
    # to False and is set thereafter.  This is an internal value for this class
    # only and should not be set to anything other then False below...
    __cached_url_identifier = False

    # Handle
    # Maintain a set of tags to associate with this specific notification
    tags = set()

    # Secure sites should be verified against a Certificate Authority
    verify_certificate = True

    # By default, HTTP redirects are followed, matching the behaviour of the
    # underlying requests library. Set to False to prevent redirect-chain
    # credential forwarding to destinations not explicitly configured by the
    # operator.
    redirects = True

    # Logging to our global logger
    logger = logger

    # Define a default set of template arguments used for dynamically building
    # details about our individual plugins for developers.

    # Define object templates
    templates = ()

    # Provides a mapping of tokens, certain entries are fixed and automatically
    # configured if found (such as schema, host, user, pass, and port)
    template_tokens = {}

    # Here is where we define all of the arguments we accept on the url
    # such as: schema://whatever/?cto=5.0&rto=15
    # These act the same way as tokens except they are optional and/or
    # have default values set if mandatory. This rule must be followed
    template_args = {
        "verify": {
            "name": _("Verify SSL"),
            # SSL Certificate Authority Verification
            "type": "bool",
            # Provide a default
            "default": verify_certificate,
            # look up default using the following parent class value at
            # runtime.
            "_lookup_default": "verify_certificate",
        },
        "redirect": {
            "name": _("Follow Redirects"),
            # Whether to follow HTTP 3xx redirects
            "type": "bool",
            # Provide a default
            "default": redirects,
            # look up default using the following parent class value at
            # runtime.
            "_lookup_default": "redirects",
        },
        "rto": {
            "name": _("Socket Read Timeout"),
            "type": "float",
            # Provide a default
            "default": socket_read_timeout,
            # look up default using the following parent class value at
            # runtime. The variable name identified here (in this case
            # socket_read_timeout) is checked and it's result is placed
            # over-top of  the 'default'. This is done because once a parent
            # class inherits this one, the overflow_mode already set as a
            # default 'could' be potentially over-ridden and changed to a
            # different value.
            "_lookup_default": "socket_read_timeout",
        },
        "cto": {
            "name": _("Socket Connect Timeout"),
            "type": "float",
            # Provide a default
            "default": socket_connect_timeout,
            # look up default using the following parent class value at
            # runtime. The variable name identified here (in this case
            # socket_connect_timeout) is checked and it's result is placed
            # over-top of  the 'default'. This is done because once a parent
            # class inherits this one, the overflow_mode already set as a
            # default 'could' be potentially over-ridden and changed to a
            # different value.
            "_lookup_default": "socket_connect_timeout",
        },
    }

    # kwargs are dynamically built because a prefix causes us to parse the
    # content slightly differently. The prefix is required and can be either
    # a (+ or -). Below would handle the +key=value:
    #    {
    #        'headers': {
    #           'name': _('HTTP Header'),
    #           'prefix': '+',
    #           'type': 'string',
    #        },
    #    },
    #
    # In a kwarg situation, the 'key' is always presumed to be treated as
    # a string.  When the 'type' is defined, it is being defined to respect
    # the 'value'.

    template_kwargs = {}

    # Internal Values

    def __init__(self, asset=None, **kwargs):
        """Initialize some general logging and common server arguments that
        will keep things consistent when working with the children that inherit
        this class."""
        # Prepare our Asset Object
        if asset is not None and not isinstance(asset, AppriseAsset):
            # A non-None value that is not an AppriseAsset object was passed;
            # log at debug level so the caller knows the value was not used.
            logger.debug(
                "Invalid asset type (%s) ignored; using default AppriseAsset",
                type(asset).__name__,
            )

        self.asset = (
            asset if isinstance(asset, AppriseAsset) else AppriseAsset()
        )

        # Certificate Verification (for SSL calls); default to being enabled
        self.verify_certificate = parse_bool(
            kwargs.get("verify", URLBase.verify_certificate)
        )

        # Redirect support; default to enabled to match the behaviour of the
        # underlying requests library. The asset-level http_redirects flag
        # acts as the global default so operators can disable redirect
        # following across all plugins without touching every individual URL.
        self.redirects = parse_bool(
            kwargs.get("redirect", self.asset.http_redirects)
        )

        # Schema
        self.schema = kwargs.get("schema", "unknown").lower()

        # Secure Mode
        self.secure = kwargs.get("secure")
        if not isinstance(self.secure, bool):
            # Attempt to detect
            self.secure = self.schema[-1:] == "s"

        self.host = URLBase.unquote(kwargs.get("host"))
        self.port = kwargs.get("port")
        if self.port:
            try:
                self.port = int(self.port)

            except (TypeError, ValueError):
                self.logger.warning(
                    f"Invalid port number specified {self.port}"
                )
                self.port = None

        self.user = kwargs.get("user")
        if self.user:
            # Always unquote user if it exists
            self.user = URLBase.unquote(self.user)

        self.password = kwargs.get("password")
        if self.password:
            # Always unquote the password if it exists
            self.password = URLBase.unquote(self.password)

        # Store our full path consistently ensuring it ends with a `/'
        self.fullpath = URLBase.unquote(kwargs.get("fullpath"))
        if not isinstance(self.fullpath, str) or not self.fullpath:
            self.fullpath = "/"

        # Store our Timeout Variables; each must be a number of seconds
        # above zero that this platform can wait for, otherwise the default
        # is kept
        if "rto" in kwargs:
            try:
                rto = float(kwargs.get("rto"))
                if not 0 < rto <= threading.TIMEOUT_MAX:
                    raise ValueError()

                self.socket_read_timeout = rto

            except (TypeError, ValueError):
                self.logger.warning(
                    "Invalid socket read timeout (rto)"
                    " was specified {}".format(kwargs.get("rto"))
                )

        if "cto" in kwargs:
            try:
                cto = float(kwargs.get("cto"))
                if not 0 < cto <= threading.TIMEOUT_MAX:
                    raise ValueError()

                self.socket_connect_timeout = cto

            except (TypeError, ValueError):
                self.logger.warning(
                    "Invalid socket connect timeout (cto)"
                    " was specified {}".format(kwargs.get("cto"))
                )

        if "tag" in kwargs:
            # Parse all tags as AppriseTag objects so priority metadata is
            # preserved.  Existing tags on the class (if any) are also
            # converted so the set stays homogeneous.
            existing = {
                t if isinstance(t, AppriseTag) else AppriseTag.parse(str(t))
                for t in self.tags
            }
            self.tags = existing | {
                AppriseTag.parse(t) for t in parse_list(kwargs.get("tag"))
            }

        # Tracks the time any i/o was made to the remote server.  This value
        # is automatically set and controlled through the throttle() call.
        self._last_io_datetime = None

    def throttle(self, last_io=None, wait=None):
        """A common throttle control.

        if a wait is specified, then it will force a sleep of the specified
        time if it is larger then the calculated throttle time.
        """

        if last_io is not None:
            # Assume specified last_io
            self._last_io_datetime = last_io

        # Get ourselves a reference time of 'now'
        reference = datetime.now()

        if self._last_io_datetime is None:
            # Set time to 'now' and no need to throttle
            self._last_io_datetime = reference
            return

        if self.request_rate_per_sec <= 0.0 and not wait:
            # We're done if there is no throttle limit set
            return

        # If we reach here, we need to do additional logic.
        # If the difference between the reference time and 'now' is less than
        # the defined request_rate_per_sec then we need to throttle for the
        # remaining balance of this time.

        elapsed = (reference - self._last_io_datetime).total_seconds()

        if wait is not None:
            self.logger.debug(f"Throttling forced for {wait}s...")
            time.sleep(wait)

        elif elapsed < self.request_rate_per_sec:
            self.logger.debug(
                f"Throttling for {self.request_rate_per_sec - elapsed}s..."
            )
            time.sleep(self.request_rate_per_sec - elapsed)

        # Update our timestamp before we leave
        self._last_io_datetime = datetime.now()
        return

    def url(self, privacy=False, *args, **kwargs):
        """Assembles the URL associated with the notification based on the
        arguments provied."""

        # Our default parameters
        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        # Determine Authentication
        auth = self.url_auth(privacy)

        default_port = 443 if self.secure else 80
        return "{schema}://{auth}{hostname}{port}{fullpath}{params}".format(
            schema="https" if self.secure else "http",
            auth=auth,
            # never encode hostname since we're expecting it to be a valid one
            hostname=self.host,
            port=(
                ""
                if self.port is None or self.port == default_port
                else f":{self.port}"
            ),
            fullpath=(
                URLBase.quote(self.fullpath, safe=URL_PATH_SAFE_CHARS)
                if self.fullpath
                else "/"
            ),
            params=("?" + URLBase.urlencode(params) if params else ""),
        )

    def url_id(self, lazy=True, hash_engine=hashlib.sha256):
        """Returns a unique URL identifier that representing the Apprise URL
        itself. The url_id is always a hash string or None if it can't be
        generated.

        The idea is to only build the ID based on the credentials or specific
        elements relative to the URL itself. The URL ID should never factor in
        (or else it's a bug) the following:
          - any targets defined
          - all GET parameters options unless they explicitly change the
            complete function of the code.

             For example: GET parameters like ?image=false&avatar=no should
             have no bearing in the uniqueness of the Apprise URL Identifier.

             Consider plugins where some get parameters completely change
             how the entire upstream comunication works such as slack:// and
             matrix:// which has a mode. In these circumstances, they should
             be considered in he unique generation.

        The intention of this function is to help align Apprise URLs that are
        common with one another and therefore can share the same persistent
        storage even when subtle changes are made to them.

        Hence the following would all return the same URL Identifier:
             json://abc/def/ghi?image=no
             json://abc/def/ghi/?test=yes&image=yes
        """

        if lazy and self.__cached_url_identifier is not False:
            return (
                self.__cached_url_identifier
                if not (
                    self.__cached_url_identifier and self.asset.storage_idlen
                )
                else self.__cached_url_identifier[: self.asset.storage_idlen]
            )

        # Python v3.9 introduces usedforsecurity argument
        kwargs = (
            {"usedforsecurity": False} if sys.version_info >= (3, 9) else {}
        )

        if self.url_identifier is False:
            # Disabled
            self.__cached_url_identifier = None

        elif self.url_identifier in (None, True):
            # Prepare our object
            engine = hash_engine(
                self.asset.storage_salt
                + self.schema.encode(self.asset.encoding),
                **kwargs,
            )

            # We want to treat `None` differently then a blank entry
            engine.update(
                b"\0"
                if self.password is None
                else self.password.encode(self.asset.encoding)
            )
            engine.update(
                b"\0"
                if self.user is None
                else self.user.encode(self.asset.encoding)
            )
            engine.update(
                b"\0"
                if not self.host
                else self.host.encode(self.asset.encoding)
            )
            engine.update(
                b"\0"
                if self.port is None
                else f"{self.port}".encode(self.asset.encoding)
            )
            engine.update(
                self.fullpath.rstrip("/").encode(self.asset.encoding)
            )
            engine.update(b"s" if self.secure else b"i")

            # Save our generated content
            self.__cached_url_identifier = engine.hexdigest()

        elif isinstance(self.url_identifier, str):
            self.__cached_url_identifier = hash_engine(
                self.asset.storage_salt
                + self.url_identifier.encode(self.asset.encoding),
                **kwargs,
            ).hexdigest()

        elif isinstance(self.url_identifier, bytes):
            self.__cached_url_identifier = hash_engine(
                self.asset.storage_salt + self.url_identifier, **kwargs
            ).hexdigest()

        elif isinstance(self.url_identifier, (list, tuple, set)):
            self.__cached_url_identifier = hash_engine(
                self.asset.storage_salt
                + b"".join(
                    [
                        (
                            x
                            if isinstance(x, bytes)
                            else str(x).encode(self.asset.encoding)
                        )
                        for x in self.url_identifier
                    ]
                ),
                **kwargs,
            ).hexdigest()

        elif isinstance(self.url_identifier, dict):
            self.__cached_url_identifier = hash_engine(
                self.asset.storage_salt
                + b"".join(
                    [
                        (
                            x
                            if isinstance(x, bytes)
                            else str(x).encode(self.asset.encoding)
                        )
                        for x in self.url_identifier.values()
                    ]
                ),
                **kwargs,
            ).hexdigest()

        else:
            self.__cached_url_identifier = hash_engine(
                self.asset.storage_salt
                + str(self.url_identifier).encode(self.asset.encoding),
                **kwargs,
            ).hexdigest()

        return (
            self.__cached_url_identifier
            if not (self.__cached_url_identifier and self.asset.storage_idlen)
            else self.__cached_url_identifier[: self.asset.storage_idlen]
        )

    def __contains__(self, tags):
        """Returns true if the tag specified is associated with this
        notification.

        tag can also be a tuple, set, and/or list
        """
        if isinstance(tags, (tuple, set, list)):
            return bool({AppriseTag.parse(t) for t in tags} & self.tags)

        # return any match
        return AppriseTag.parse(tags) in self.tags

    def __str__(self):
        """Returns the url path."""
        return self.url(privacy=True)

    @staticmethod
    def escape_html(html, convert_new_lines=False, whitespace=True):
        """Takes html text as input and escapes it so that it won't conflict
        with any xml/html wrapping characters.

        Args:
            html (str): The HTML code to escape
            convert_new_lines (:obj:`bool`, optional): escape new lines (\n)
            whitespace (:obj:`bool`, optional): escape whitespace

        Returns:
            str: The escaped html
        """
        if not isinstance(html, str) or not html:
            return ""

        # Escape HTML
        escaped = sax_escape(html, {"'": "&apos;", '"': "&quot;"})

        if whitespace:
            # Tidy up whitespace too
            escaped = escaped.replace("\t", "&emsp;").replace(" ", "&nbsp;")

        if convert_new_lines:
            return escaped.replace("\n", "<br/>")

        return escaped

    @staticmethod
    def unquote(
        content: Optional[str],
        encoding: str = "utf-8",
        errors: str = "replace",
        normalize: bool = False,
        safe: str = "",
    ) -> str:
        """Replace %xx escapes by their single-character equivalent. The
        optional encoding and errors parameters specify how to decode percent-
        encoded sequences.

        Wrapper to Python's `unquote` while remaining compatible with both
        Python 2 & 3 since the reference to this function changed between
        versions.

        Note: errors set to 'replace' means that invalid sequences are
              replaced by a placeholder character.

        A value that was already decoded, such as one from results["qsd"], is
        returned as it is. Set normalize only for an option that url() encodes
        twice (such as ?secret=), or did in an older release (such as
        ?keyfile=). Both of these then give a+b:

            a%2Bb   was written by url(); it is decoded again
            a+b     was typed by hand; it is kept

        Args:
            content (str): The quoted URI string you wish to unquote
            encoding (:obj:`str`, optional): encoding type
            errors (:obj:`str`, errors): how to handle invalid character found
                in encoded string (defined by encoding)
            normalize (bool, optional): Decode the content again if it looks
                like url() encoded it twice.
            safe (str, optional): Only used with normalize. The characters
                url() does not quote for the same option.

        Returns:
            str: The unquoted URI string
        """
        if not content:
            return ""

        if normalize:
            # Decode it, then quote it again. If that gives back what we
            # started with, then url() wrote it. Otherwise it was typed by
            # hand.
            text = _unquote(content, encoding=encoding, errors=errors)
            return text if _quote(text, safe=safe) == content else str(content)

        # Decoding this again would change a value such as 5%20off
        if isinstance(content, URLDecodedStr):
            return str(content)

        return _unquote(content, encoding=encoding, errors=errors)

    @staticmethod
    def quote(content, safe="/", encoding=None, errors=None):
        """Replaces single character non-ascii characters and URI specific ones
        by their %xx code.

        Wrapper to Python's `quote` while remaining compatible with both
        Python 2 & 3 since the reference to this function changed between
        versions.

        Args:
            content (str): The URI string you wish to quote
            safe (str): non-ascii characters and URI specific ones that you
                        do not wish to escape (if detected). Setting this
                        string to an empty one causes everything to be
                        escaped.
            encoding (:obj:`str`, optional): encoding type
            errors (:obj:`str`, errors): how to handle invalid character found
                in encoded string (defined by encoding)

        Returns:
            str: The quoted URI string
        """
        if not content:
            return ""

        return _quote(content, safe=safe, encoding=encoding, errors=errors)

    @staticmethod
    def pprint(
        content,
        privacy=True,
        mode=PrivacyMode.Outer,
        # privacy print; quoting is ignored when privacy is set to True
        quote=True,
        safe="/",
        encoding=None,
        errors=None,
    ):
        """Privacy Print is used to mainpulate the string before passing it
        into part of the URL.  It is used to mask/hide private details such as
        tokens, passwords, apikeys, etc from on-lookers.  If the privacy=False
        is set, then the quote variable is the next flag checked.

        Quoting is never done if the privacy flag is set to true to avoid
        skewing the expected output.
        """

        if not privacy:
            if quote:
                # Return quoted string if specified to do so
                return URLBase.quote(
                    content, safe=safe, encoding=encoding, errors=errors
                )

                # Return content 'as-is'
            return content

        if mode is PrivacyMode.Secret:
            # Return 4 Asterisks
            return "****"

        if not isinstance(content, str) or not content:
            # Nothing more to do
            return ""

        if mode is PrivacyMode.Tail:
            # Return the trailing 4 characters
            return f"...{content[-4:]}"

        # Default mode is Outer Mode
        return f"{content[0:1]}...{content[-1:]}"

    @staticmethod
    def urlencode(query, doseq=False, safe="", encoding=None, errors=None):
        """Convert a mapping object or a sequence of two-element tuples.

        Wrapper to Python's `urlencode` while remaining compatible with both
        Python 2 & 3 since the reference to this function changed between
        versions.

        The resulting string is a series of key=value pairs separated by '&'
        characters, where both key and value are quoted using the quote()
        function.

        Note: If the dictionary entry contains an entry that is set to None
              it is not included in the final result set. If you want to
              pass in an empty variable, set it to an empty string.

        Args:
            query (str): The dictionary to encode
            doseq (:obj:`bool`, optional): Handle sequences
            safe (:obj:`str`): non-ascii characters and URI specific ones that
                you do not wish to escape (if detected). Setting this string
                to an empty one causes everything to be escaped.
            encoding (:obj:`str`, optional): encoding type
            errors (:obj:`str`, errors): how to handle invalid character found
                in encoded string (defined by encoding)

        Returns:
            str: The escaped parameters returned as a string
        """
        return urlencode(
            query, doseq=doseq, safe=safe, encoding=encoding, errors=errors
        )

    @staticmethod
    def split_path(path: Optional[str], unquote: bool = True) -> list[str]:
        """Splits a URL up into a list object.

        Parses a specified URL and breaks it into a list.

        Args:
            path (str): The path to split up into a list.
            unquote (:obj:`bool`, optional): decode each element added to the
                 returned list. A path that was already decoded, such as a
                 value from results["qsd"], is never decoded again.

        Returns:
            list: A list containing all of the elements in the path
        """

        # The elements of a decoded path are decoded too
        decoded = isinstance(path, URLDecodedStr)

        try:
            paths = PATHSPLIT_LIST_DELIM.split(path.lstrip("/"))
            if unquote:
                paths = [
                    x if decoded else URLBase.unquote(x)
                    for x in filter(bool, paths)
                ]

        except AttributeError:
            # path is not useable, we still want to gracefully return an
            # empty list
            paths = []

        return paths

    @staticmethod
    def parse_list(
        content: Any,
        allow_whitespace: bool = True,
        unquote: bool = True,
    ) -> list[str]:
        """A wrapper to utils.parse_list() with unquoting support.

        Parses a specified set of data and breaks it into a list.

        Args:
            content (str): The text to split up into a list. If a list is
                 provided, then it's individual entries are processed.

            allow_whitespace (:obj:`bool`, optional): whitespace is to be
                 treated as a delimiter

            unquote (:obj:`bool`, optional): decode each element added to the
                 returned list. Text that was already decoded, such as a
                 value from results["qsd"], is never decoded again.

        Returns:
            list: A sorted list of each unique element found in the text
        """

        # The entries of a decoded string are decoded too
        decoded = isinstance(content, URLDecodedStr)

        content = parse_list(content, allow_whitespace=allow_whitespace)
        if unquote and not decoded:
            content = [URLBase.unquote(x) for x in filter(bool, content)]

        return content

    @staticmethod
    def parse_phone_no(content, unquote=True, prefix=False):
        """A wrapper to utils.parse_phone_no() with unquoting support.

        Parses a specified set of data and breaks it into a list.

        Args:
            content (str): The path to split up into a list. If a list is
                 provided, then it's individual entries are processed.

            unquote (:obj:`bool`, optional): call unquote on each element
                 added to the returned list.

        Returns:
            list: A unique list containing all of the elements in the path
        """

        if unquote:
            try:
                content = URLBase.unquote(content)
            except TypeError:
                # Nothing further to do
                return []

        content = parse_phone_no(content, prefix=prefix)

        return content

    @property
    def app_id(self):
        return self.asset.app_id if self.asset.app_id else ""

    @property
    def app_desc(self):
        return self.asset.app_desc if self.asset.app_desc else ""

    @property
    def app_url(self):
        return self.asset.app_url if self.asset.app_url else ""

    @property
    def request_timeout(self):
        """This is primarily used to fullfill the `timeout` keyword argument
        that is used by requests.get() and requests.put() calls."""
        return (self.socket_connect_timeout, self.socket_read_timeout)

    @property
    def request_auth(self) -> Optional[tuple[str, str]]:
        """This is primarily used to fullfill the `auth` keyword argument that
        is used by requests.get() and requests.put() calls."""
        if not (self.user or self.password):
            # No credentials were given, so no Basic auth is sent
            return None

        # Basic auth (RFC 7617) allows an empty user or an empty password.
        # A missing one is sent empty so requests never sends "None".
        return (self.user or "", self.password or "")

    def url_auth(self, privacy: bool = False) -> str:
        """Return the ``user:password@`` part of a URL, or ``""``."""
        if self.password:
            # A password keeps its colon so an empty user reads back
            return "{user}:{password}@".format(
                user=URLBase.quote(self.user or "", safe=""),
                password=self.pprint(
                    self.password, privacy, mode=PrivacyMode.Secret, safe=""
                ),
            )

        # A user on its own, or no credentials at all
        return f"{URLBase.quote(self.user, safe='')}@" if self.user else ""

    def url_kwargs(
        self, prefix: str, values: dict[str, Any], privacy: bool = False
    ) -> dict[str, Any]:
        """Return ``values`` as URL parameters led by ``prefix``.

        When ``privacy`` is set, the same rules as our logs are used:

        - A value named like a secret (such as X-Api-Key) is hidden.
        - So is one that looks like a secret, being long or random.
        - So is anything other than simple text, a number or a date (such as
          a list, a mapping or bytes), since any part may be a secret.
        - Anything else is shown.
        """
        # A name can be a number when it came from YAML
        params = {f"{prefix}{key}": value for key, value in values.items()}
        if not privacy:
            return params

        return {
            key: self.pprint(
                value, privacy, mode=PrivacyMode.Secret, quote=False
            )
            if is_secret_option(key)
            or not isinstance(value, (str, int, float, date, type(None)))
            else cwe312_word(value)
            for key, value in params.items()
        }

    @property
    def request_url(self):
        """Assemble a simple URL that can be used by the requests library."""

        # Acquire our schema
        schema = "https" if self.secure else "http"

        # Prepare our URL
        url = f"{schema}://{self.host}"

        # Apply Port information if present
        if isinstance(self.port, int):
            url += f":{self.port}"

        # Append our full path
        return url + self.fullpath

    def url_parameters(self, *args, **kwargs):
        """Provides a default set of args to work with. This can greatly
        simplify URL construction in the acommpanied url() function.

        The following property returns a dictionary (of strings) containing all
        of the parameters that can be set on a URL and managed through this
        class.
        """

        # parameters are only provided on demand to keep the URL short
        params = {}

        # The socket read timeout
        if self.socket_read_timeout != URLBase.socket_read_timeout:
            params["rto"] = str(self.socket_read_timeout)

        # The request/socket connect timeout
        if self.socket_connect_timeout != URLBase.socket_connect_timeout:
            params["cto"] = str(self.socket_connect_timeout)

        # Certificate verification
        if self.verify_certificate != URLBase.verify_certificate:
            params["verify"] = "yes" if self.verify_certificate else "no"

        # Redirect following -- compare against the asset default, not the
        # class constant, so that a per-URL override is preserved when the
        # asset global has been changed (round-trip idempotency).
        if self.redirects != self.asset.http_redirects:
            params["redirect"] = "yes" if self.redirects else "no"

        return params

    @staticmethod
    def post_process_parse_url_results(results):
        """After parsing the URL, this function applies a bit of extra logic to
        support extra entries like `pass` becoming `password`, etc.

        This function assumes that parse_url() was called previously setting up
        the basics to be checked
        """

        # if our URL ends with an 's', then assume our secure flag is set.
        results["secure"] = results["schema"][-1] == "s"

        # QSD Checking (over-rides all)
        qsd_exists = bool(isinstance(results.get("qsd"), dict))

        if qsd_exists and "verify" in results["qsd"]:
            # Pulled from URL String
            results["verify"] = parse_bool(results["qsd"].get("verify", True))

        elif "verify" in results:
            # Pulled from YAML Configuratoin
            results["verify"] = parse_bool(results.get("verify", True))

        else:
            # Support SSL Certificate 'verify' keyword. Default to being
            # enabled
            results["verify"] = True

        if qsd_exists and "redirect" in results["qsd"]:
            # Pulled from URL String
            results["redirect"] = parse_bool(
                results["qsd"].get("redirect", True)
            )

        elif "redirect" in results:
            # Pulled from YAML Configuration
            results["redirect"] = parse_bool(results.get("redirect", True))

        # When redirect= is not specified, leave it absent so that URLBase
        # __init__ falls back to asset.http_redirects as the global default.

        # Apply URL token aliases (e.g. 'pass' -> 'password') to the
        # top-level results dict (covers values from URL path segments
        # as well as flat YAML-style token dicts passed directly).
        for alias, canonical in URL_TOKEN_ALIASES.items():
            if alias in results:
                # Only populate the canonical key when it has not already
                # been set to a real value (parse_url() always initialises
                # 'password' to None, so a None value means it was not
                # explicitly provided).  This avoids clobbering an actual
                # password extracted from the URL path with a 'pass=' alias.
                if results.get(canonical) is None:
                    results[canonical] = results[alias]

                else:
                    # canonical already holds a value from the URL path or
                    # a prior assignment; the alias is redundant and is
                    # dropped.  Log at WARNING so the operator knows an
                    # alias key was present but ignored.  No values are
                    # logged to avoid leaking credentials.
                    logger.warning(
                        "URL token alias '%s' ignored; '%s' is already"
                        " set -- alias was dropped",
                        alias,
                        canonical,
                    )

                del results[alias]

        if qsd_exists:
            if "password" in results["qsd"]:
                results["password"] = results["qsd"]["password"]

            # Apply URL token aliases from query-string parameters
            for alias, canonical in URL_TOKEN_ALIASES.items():
                if alias in results["qsd"]:
                    results[canonical] = results["qsd"][alias]

            # User overrides
            if "user" in results["qsd"]:
                results["user"] = results["qsd"]["user"]

            # parse_url() always creates a 'password' and 'user' entry in the
            # results returned.  Entries are set to None if they weren't
            # specified.  A simple parse (used by @notify) leaves them out
            # entirely, so a missing entry is treated the same as None.
            if results.get("password") is None and "user" in results["qsd"]:
                # Handle cases where the user= provided in 2 locations, we want
                # the original to fall back as a being a password (if one
                # wasn't otherwise defined) e.g.
                #    mailtos://PASSWORD@hostname?user=admin@mail-domain.com
                # - in the above, the PASSWORD gets lost in the parse url()
                #   since a user= over-ride is specified.
                presults = parse_url(results["url"])
                if presults:
                    # Store our Password
                    results["password"] = presults["user"]

            # Store our socket read timeout if specified
            if "rto" in results["qsd"]:
                results["rto"] = results["qsd"]["rto"]

            # Store our socket connect timeout if specified
            if "cto" in results["qsd"]:
                results["cto"] = results["qsd"]["cto"]

            if "port" in results["qsd"]:
                results["port"] = results["qsd"]["port"]

        return results

    @staticmethod
    def parse_url(
        url,
        verify_host=True,
        plus_to_space=False,
        strict_port=False,
        sanitize=True,
    ):
        """Parses the URL and returns it broken apart into a dictionary.

        This is very specific and customized for Apprise.


        Args:
            url (str): The URL you want to fully parse.
            verify_host (:obj:`bool`, optional): a flag kept with the parsed
                 URL which some child classes will later use to verify SSL
                 keys (if SSL transactions take place).  Unless under very
                 specific circumstances, it is strongly recommended that
                 you leave this default value set to True.

        Returns:
            A dictionary is returned containing the URL fully parsed if
            successful, otherwise None is returned.
        """

        results = parse_url(
            url,
            default_schema="unknown",
            verify_host=verify_host,
            plus_to_space=plus_to_space,
            strict_port=strict_port,
            sanitize=sanitize,
        )

        if not results:
            # We're done; we failed to parse our url
            return results

        return URLBase.post_process_parse_url_results(results)

    @staticmethod
    def http_response_code_lookup(code, response_mask=None):
        """Parses the interger response code returned by a remote call from a
        web request into it's human readable string version.

        You can over-ride codes or add new ones by providing your own
        response_mask that contains a dictionary of integer -> string mapped
        variables
        """
        if isinstance(response_mask, dict) and code in response_mask:
            # A plugin override wins without changing the shared table.
            return response_mask[code]

        # Look up our response
        try:
            response = HTML_LOOKUP[code]

        except KeyError:
            response = ""

        return response

    def __len__(self):
        """Should be over-ridden and allows the tracking of how many targets
        are associated with each URLBase object.

        Default is always 1
        """
        return 1

    def schemas(self):
        """A simple function that returns a set of all schemas associated with
        this object based on the object.protocol and object.secure_protocol."""

        schemas = set()

        for key in ("protocol", "secure_protocol"):
            schema = getattr(self, key, None)
            if isinstance(schema, str):
                schemas.add(schema)

            elif isinstance(schema, (set, list, tuple)):
                # Support iterables list types
                for s in schema:
                    if isinstance(s, str):
                        schemas.add(s)

        return schemas
