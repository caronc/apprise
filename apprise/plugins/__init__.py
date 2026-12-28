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

import copy
import logging
import os

from ..common import (
    NOTIFY_IMAGE_SIZES,
    NOTIFY_TYPES,
    NotifyImageSize,
    NotifyType,
)
from ..locale import LazyTranslation, gettext_lazy as _
from ..logger import logger
from ..manager_plugins import NotificationManager
from ..utils.cwe312 import cwe312_loggable
from ..utils.parse import GET_SCHEMA_RE, parse_list, strip_empty_options

# Used for testing
from .base import NotifyBase

# Grant access to our Notification Manager Singleton
N_MGR = NotificationManager()

__all__ = [
    "NOTIFY_IMAGE_SIZES",
    "NOTIFY_TYPES",
    "NotifyBase",
    # Reference
    "NotifyImageSize",
    "NotifyType",
    # Tokenizer
    "url_to_dict",
]


def _sanitize_token(tokens, default_delimiter):
    """This is called by the details() function and santizes the output by
    populating expected and consistent arguments if they weren't otherwise
    specified."""

    # Used for tracking groups
    group_map = {}

    # Iterate over our tokens
    for key in tokens:
        for element in tokens[key]:
            # Perform translations (if detected to do so)
            if isinstance(tokens[key][element], LazyTranslation):
                tokens[key][element] = str(tokens[key][element])

        if "alias_of" in tokens[key]:
            # Do not touch this field
            continue

        elif "name" not in tokens[key]:
            # Default to key
            tokens[key]["name"] = key

        if "map_to" not in tokens[key]:
            # Default type to key
            tokens[key]["map_to"] = key

        # Track our map_to objects
        if tokens[key]["map_to"] not in group_map:
            group_map[tokens[key]["map_to"]] = set()
        group_map[tokens[key]["map_to"]].add(key)

        if "type" not in tokens[key]:
            # Default type to string
            tokens[key]["type"] = "string"

        elif tokens[key]["type"].startswith("list"):
            if "delim" not in tokens[key]:
                # Default list delimiter (if not otherwise specified)
                tokens[key]["delim"] = default_delimiter

            if key in group_map[tokens[key]["map_to"]]:  # pragma: no branch
                # Remove ourselves from the list
                group_map[tokens[key]["map_to"]].remove(key)

            # Pointing to the set directly so we can dynamically update
            # ourselves
            tokens[key]["group"] = group_map[tokens[key]["map_to"]]

        elif (
            tokens[key]["type"].startswith("choice")
            and "default" not in tokens[key]
            and "values" in tokens[key]
            and len(tokens[key]["values"]) == 1
        ):
            # If there is only one choice; then make it the default
            #  - support dictionaries too
            tokens[key]["default"] = (
                tokens[key]["values"][0]
                if not isinstance(tokens[key]["values"], dict)
                else next(iter(tokens[key]["values"]))
            )

        if "values" in tokens[key] and isinstance(tokens[key]["values"], dict):
            # Convert values into a list if it was defined as a dictionary
            tokens[key]["values"] = list(tokens[key]["values"].keys())

        if "regex" in tokens[key]:
            # Verify that we are a tuple; convert strings to tuples
            if isinstance(tokens[key]["regex"], str):
                # Default tuple setup
                tokens[key]["regex"] = (tokens[key]["regex"], None)

            elif not isinstance(tokens[key]["regex"], (list, tuple)):
                # Invalid regex
                del tokens[key]["regex"]

        if "required" not in tokens[key]:
            # Default required is False
            tokens[key]["required"] = False

        if "private" not in tokens[key]:
            # Private flag defaults to False if not set
            tokens[key]["private"] = False

    # A list must conceal private members regardless of declaration order.
    for meta in tokens.values():
        if any(
            tokens.get(member, {}).get("private")
            for member in meta.get("group", ())
        ):
            meta["private"] = True
    return


def details(plugin):
    """Provides templates that can be used by developers to build URLs
    dynamically.

    If a list of templates is provided, then they will be used over the default
    value.

    If a list of tokens are provided, then they will over-ride any additional
    settings built from this script and/or will be appended to them afterwards.
    """

    # Our unique list of parsing will be based on the provided templates
    # if none are provided we will use our own
    templates = tuple(plugin.templates)

    # The syntax is simple
    #   {
    #       # The token_name must tie back to an entry found in the
    #       # templates list.
    #       'token_name': {
    #
    #            # Types include 'string', 'int', 'choice', 'list', 'float',
    #            # and 'email'.
    #
    #            # 'choice' and 'list' may identify their value type after a
    #            # colon; the default is 'string'.
    #
    #            # 'email' is one address (local-part@domain). URL builders
    #            # keep its '@' unescaped, matching plugin URLs.
    #            'type': 'choice:string',
    #
    #            # values will only exist the type must be a fixed
    #            # list of inputs (generated from type choice for example)
    #
    #            # If this is a choice:bool then you should ALWAYS define
    #            # this list as a (True, False) such as ('Yes, 'No') or
    #            # ('Enabled', 'Disabled'), etc
    #            'values': [ 'http', 'https' ],
    #
    #            # Identifies if the entry specified is required or not
    #            'required': True,
    #
    #            # Identifies all tokens detected to be associated with the
    #            # list:string
    #            # This is ony present in list:string objects and is only set
    #            # if this element acts as an alias for several other
    #            # kwargs/fields.
    #            'group': [],
    #
    #            # Identify a default value
    #            'default': 'http',
    #
    #            # Optional Verification Entries min and max are for floats
    #            # and/or integers
    #            'min': 4,
    #            'max': 5,
    #
    #            # A list will always identify a delimiter.  If this is
    #            # part of a path, this may be a '/', or it could be a
    #            # comma and/or space. delimiters are always in a list
    #            #  eg (if space and/or comma is a delimiter the entry
    #            #      would look like: 'delim': [',' , ' ' ]
    #            'delim': None,
    #
    #            # Use regex if you want to share the regular expression
    #            # required to validate the field. The regex will never
    #            # accommodate the prefix (if one is specified).  That is
    #            # up to the user building the URLs to include the prefix
    #            # on the URL when constructing it.
    #            # The format is ('regex', 'reg options')
    #            'regex': (r'[A-Z0-9]+', 'i'),
    #
    #            # A Prefix is always a string, to differentiate between
    #            # multiple arguments, sometimes content is prefixed.
    #            'prefix': '@',
    #
    #            # By default the key of this object is to be interpreted
    #            # as the argument to the notification in question. However
    #            # To accommodate cases where there are multiple types that
    #            # all map to the same entry, one can find a map_to value.
    #            'map_to': 'function_arg',
    #
    #            # Some arguments act as an alias_of an already defined object
    #            # This plays a role more with configuration file generation
    #            # since yaml files allow you to define different argumuments
    #            # in line to simplify things.  If this directive is set, then
    #            # it should be treated exactly the same as the object it is
    #            # an alias of
    #            'alias_of': 'function_arg',
    #
    #            # Advise developers to consider the potential sensitivity
    #            # of this field owned by the user. This is for passwords,
    #            # and api keys, etc...
    #            'private': False,
    #       },
    #   }

    # Template tokens identify the arguments required to initialize the
    # plugin itself.  It identifies all of the tokens and provides some
    # details on their use.  Each token defined should in some way map
    # back to at least one URL {token} defined in the templates

    # Since we nest a dictionary within a dictionary, a simple copy isn't
    # enough. a deepcopy allows us to manipulate this object in this
    # funtion without obstructing the original.
    template_tokens = copy.deepcopy(plugin.template_tokens)

    # Arguments and/or Options either have a default value and/or are
    # optional to be set.
    #
    # Since we nest a dictionary within a dictionary, a simple copy isn't
    # enough. a deepcopy allows us to manipulate this object in this
    # funtion without obstructing the original.
    template_args = copy.deepcopy(plugin.template_args)

    # Our template keyword arguments ?+key=value&-key=value
    # Basically the user provides both the key and the value. this is only
    # possibly by identifying the key prefix required for them to be
    # interpreted hence the +/- keys are built into apprise by default for easy
    # reference. In these cases, entry might look like '+' being the prefix:
    #   {
    #      'arg_name': {
    #          'name': 'label',
    #          'prefix': '+',
    #       }
    #   }
    #
    # Since we nest a dictionary within a dictionary, a simple copy isn't
    # enough. a deepcopy allows us to manipulate this object in this
    # funtion without obstructing the original.
    template_kwargs = copy.deepcopy(plugin.template_kwargs)

    # We automatically create a schema entry
    template_tokens["schema"] = {
        "name": _("Schema"),
        "type": "choice:string",
        "required": True,
        "values": parse_list(plugin.secure_protocol, plugin.protocol),
    }

    # Sanitize our tokens
    _sanitize_token(template_tokens, default_delimiter=("/",))
    # Delimiter(s) are space and/or comma
    _sanitize_token(template_args, default_delimiter=(",", " "))
    _sanitize_token(template_kwargs, default_delimiter=(",", " "))

    # Argument/Option Handling
    private_values = {
        meta["map_to"]
        for meta in template_tokens.values()
        if meta.get("private")
    }
    # An option that fills a private token is private too; set before any
    # alias is looked at, so the order options are declared in never matters
    for meta in template_args.values():
        if "alias_of" not in meta and meta["map_to"] in private_values:
            meta["private"] = True

    def is_private(name: str, seen: tuple = ()) -> bool:
        """Whether a token or option is private, following aliases through
        any number of steps; a loop of aliases ends as not private."""
        meta = template_tokens.get(name, template_args.get(name, {}))
        if meta.get("private"):
            return True

        if "alias_of" not in meta or name in seen:
            return False

        names = meta["alias_of"]
        if isinstance(names, str):
            names = (names,)

        return any(is_private(target, (*seen, name)) for target in names)

    for key in list(template_args.keys()):
        if "alias_of" in template_args[key]:
            # Check if the mapped reference is a list; if it is, then
            # we need to store a different delimiter
            alias_names = template_args[key]["alias_of"]
            if isinstance(alias_names, str):
                alias_names = (alias_names,)
            aliases = [
                template_tokens.get(name, template_args.get(name, {}))
                for name in alias_names
            ]
            # An alias is as private as what it stands for
            template_args[key]["private"] = is_private(key)

            if (
                any(
                    alias.get("type", "").startswith("list")
                    for alias in aliases
                )
                and "delim" not in template_args[key]
            ):
                # Set a default delimiter of a comma and/or space if one
                # hasn't already been specified
                template_args[key]["delim"] = (",", " ")

        # _lookup_default looks up what the default value
        if "_lookup_default" in template_args[key]:
            template_args[key]["default"] = getattr(
                plugin, template_args[key]["_lookup_default"]
            )

            # Tidy as we don't want to pass this along in response
            del template_args[key]["_lookup_default"]

        # _exists_if causes the argument to only exist IF after checking
        # the return of an internal variable requiring a check
        if "_exists_if" in template_args[key]:
            if not getattr(plugin, template_args[key]["_exists_if"]):
                # Remove entire object
                del template_args[key]

            else:
                # We only nee to remove this key
                del template_args[key]["_exists_if"]

    # notify_format may be one NotifyFormat or a tuple of supported
    # formats. `values` stays the broad three-item set because ?format=
    # remains a standard Apprise URL parameter on every plugin. The
    # additive `supported` field tells newer consumers which destination
    # formats this plugin actually renders natively, with index 0 as the
    # default. Keeping older `values`/`default` consumers working avoids
    # making the service metadata update a breaking change.
    # sort=False preserves declaration order because parse_list() sorts
    # alphabetically by default, which would change the fallback format.
    if "format" in template_args:
        formats = parse_list(plugin.notify_format, sort=False)
        template_args["format"]["supported"] = formats
        if len(formats) > 1:
            # A single-format plugin's default was already correctly
            # resolved above via _lookup_default; only a multi-format
            # plugin needs correcting here (that mechanism would
            # otherwise leave the raw tuple in place).
            template_args["format"]["default"] = formats[0]

    return {
        "templates": templates,
        "tokens": template_tokens,
        "args": template_args,
        "kwargs": template_kwargs,
    }


def requirements(plugin):
    """Provides a list of packages and its requirement details."""
    requirements = {
        # Use the description to provide a human interpretable description of
        # what is required to make the plugin work. This is only nessisary
        # if there are package dependencies
        "details": "",
        # Define any required packages needed for the plugin to run.  This is
        # an array of strings that simply look like lines in the
        # `requirements.txt` file...
        #
        # A single string is perfectly acceptable:
        # 'packages_required' = 'cryptography'
        #
        # Multiple entries should look like the following
        # 'packages_required' = [
        #   'cryptography < 3.4`,
        # ]
        #
        "packages_required": [],
        # Recommended packages identify packages that are not required to make
        # your plugin work, but would improve it's use or grant it access to
        # full functionality (that might otherwise be limited).
        # Similar to `packages_required`, you would identify each entry in
        # the array as you would in a `requirements.txt` file.
        #
        #   - Do not re-provide entries already in the `packages_required`
        "packages_recommended": [],
    }

    # Populate our template differently if we don't find anything above
    if not (
        hasattr(plugin, "requirements")
        and isinstance(plugin.requirements, dict)
    ):
        # We're done early
        return requirements

    # Get our required packages
    req_packages = plugin.requirements.get("packages_required")
    if isinstance(req_packages, str):
        # Convert to list
        req_packages = [req_packages]

    elif not isinstance(req_packages, (set, list, tuple)):
        # Allow one to set the required packages to None (as an example)
        req_packages = []

    requirements["packages_required"] = [str(p) for p in req_packages]

    # Get our recommended packages
    opt_packages = plugin.requirements.get("packages_recommended")
    if isinstance(opt_packages, str):
        # Convert to list
        opt_packages = [opt_packages]

    elif not isinstance(opt_packages, (set, list, tuple)):
        # Allow one to set the recommended packages to None (as an example)
        opt_packages = []

    requirements["packages_recommended"] = [str(p) for p in opt_packages]

    # Get our package details
    req_details = plugin.requirements.get("details")
    if not req_details:
        if not (req_packages or opt_packages):
            req_details = _("No dependencies.")

        elif req_packages:
            req_details = _("Packages are required to function.")

        else:  # opt_packages
            req_details = _(
                "Packages are recommended to improve functionality."
            )
    else:
        # Store our details if defined
        requirements["details"] = req_details

    # Return our compiled package requirements
    return requirements


def url_to_dict(url, secure_logging=True):
    """Takes an apprise URL and returns the tokens associated with it if they
    can be acquired based on the plugins available.

    None is returned if the URL could not be parsed, otherwise the tokens are
    returned.

    These tokens can be loaded into apprise through it's add() function.
    """

    # swap hash (#) tag values with their html version
    url_ = url.replace("/#", "/%23")

    # A ? with no options after it means nothing, so leave it out
    url_ = strip_empty_options(url_)

    # CWE-312 (Secure Logging) Handling
    loggable_url = cwe312_loggable(url, secure_logging)

    # Attempt to acquire the schema at the very least to allow our plugins to
    # determine if they can make a better interpretation of a URL geared for
    # them.
    schema = GET_SCHEMA_RE.match(url_)
    if schema is None:
        # Not a valid URL; take an early exit
        logger.error(f"Unsupported URL: {loggable_url}")
        return None

    # Ensure our schema is always in lower case
    schema = schema.group("schema").lower()
    if schema not in N_MGR:
        # Give the user the benefit of the doubt that the user may be using
        # one of the URLs provided to them by their notification service.
        # Before we fail for good, just scan all the plugins that support the
        # native_url() parse function
        results = None
        for plugin in N_MGR.plugins():
            try:
                results = plugin.parse_native_url(url_)

            except Exception as e:
                # One plugin must not stop the others from being asked.  The
                # error may quote the URL, so only its type is shown unless
                # secure logging is off
                logger.debug(
                    "%s Native URL Exception: %s",
                    plugin.service_name,
                    type(e).__name__ if secure_logging else e,
                )
                continue

            if results:
                break

        if not results:
            logger.error(f"Unparseable URL {loggable_url}")
            return None

    else:
        # Parse the service URL into constructor arguments.
        try:
            results = N_MGR[schema].parse_url(url_)

        except Exception as e:
            # A URL either loads or it does not; it never stops the caller.
            # The error may quote the URL here too
            logger.debug(
                "%s URL Exception: %s",
                N_MGR[schema].service_name,
                type(e).__name__ if secure_logging else e,
            )
            results = None

        if not results:
            logger.error(
                f"Unparseable {N_MGR[schema].service_name} URL {loggable_url}"
            )
            return None

    if logger.isEnabledFor(logging.TRACE):
        # Values may hold passwords and recipients, so only their names are
        # shown unless secure logging is off
        logger.trace(
            "URL %s unpacked as:%s%s",
            loggable_url,
            os.linesep,
            os.linesep.join(
                str(k) if secure_logging else f'{k}="{v}"'
                for k, v in results.items()
            ),
        )

    # Return our results
    return results
