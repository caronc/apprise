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

import atexit
import base64
from collections.abc import Iterator, KeysView, Sequence, Set as AbstractSet
import contextlib
from datetime import datetime, timedelta, timezone
import glob
import gzip
import hashlib
from itertools import chain
import json
import os
import re
import time
from typing import Any, Optional, Union
import weakref
import zlib

from . import exception
from .common import (
    AWARE_DATE_ISO_FORMAT,
    JSON_COMPACT_SEPARATORS,
    NAIVE_DATE_ISO_FORMAT,
    PersistentStoreMode,
)
from .exception import AppriseImproperlyConfigured
from .logger import logger
from .utils.disk import atomic_write, path_decode
from .utils.flock import AppriseLockState, FileLock

# Used for writing/reading time stored in cache file
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

# What reading a damaged cache file raises.  ValueError covers bad JSON and
# text that is not valid UTF-8; RecursionError, very deeply nested JSON.
DAMAGED_CONTENT_ERRORS = (
    gzip.BadGzipFile,
    EOFError,
    zlib.error,
    ValueError,
    TypeError,
    AttributeError,
    RecursionError,
)

# AUTO mode stores that save their changes when Python exits.  The set only
# holds weak references, so it never keeps a store alive.
_AUTO_STORES = weakref.WeakSet()


def _flush_auto_stores() -> None:
    """Save every AUTO mode store that is still in use."""
    # This runs before Python starts tearing down its modules.  A store
    # saved any later can no longer open files, so its changes would be lost.
    for store in list(_AUTO_STORES):
        try:
            store.flush()

        except Exception as e:
            # One store that can't be saved must not stop the others
            logger.warning("A persistent store could not be saved at exit.")
            logger.debug("Persistent Storage Exception: %s", str(e))


# Save AUTO mode stores when Python exits
atexit.register(_flush_auto_stores)


class CacheObject:
    hash_engine = hashlib.sha256
    hash_length = 6

    def __init__(
        self,
        value: Any = None,
        expires: Union[bool, float, int, datetime, None] = False,
        persistent: bool = True,
    ) -> None:
        """Tracks our objects and associates a time limit with them."""

        self.__value = value
        self.__class_name = value.__class__.__name__
        self.__expires = None

        if expires:
            self.set_expiry(expires)

        # Whether or not we persist this object to disk or not
        self.__persistent = bool(persistent)

    def set(
        self,
        value: Any,
        expires: Union[bool, float, int, datetime, None] = None,
        persistent: Optional[bool] = None,
    ) -> None:
        """Replace the value and optionally update its metadata.

        Existing expiry and persistence settings remain when their arguments
        are ``None``.
        """

        self.__value = value
        self.__class_name = value.__class__.__name__
        if expires is not None:
            self.set_expiry(expires)

        if persistent is not None:
            self.__persistent = bool(persistent)

    def set_expiry(
        self, expires: Union[datetime, bool, float, int, None] = None
    ) -> None:
        """Sets a new expiry."""

        try:
            if isinstance(expires, datetime):
                self.__expires = expires.astimezone(timezone.utc)

            elif expires in (None, False):
                # Accepted - no expiry
                self.__expires = None

            elif expires is True:
                # Force expiry to now
                self.__expires = datetime.now(tz=timezone.utc)

            elif isinstance(expires, (float, int)):
                self.__expires = datetime.now(tz=timezone.utc) + timedelta(
                    seconds=expires
                )

            else:  # Unsupported
                raise AppriseImproperlyConfigured(
                    f"An invalid expiry time ({expires}) was specified"
                )

        except (OverflowError, ValueError):
            # Such as NaN, infinity, or a time too far away for a date
            raise AppriseImproperlyConfigured(
                f"An invalid expiry time ({expires}) was specified"
            ) from None

    def hash(self) -> str:
        """Our checksum to track the validity of our data."""
        return self.hash_engine(
            str(self).encode("utf-8"), usedforsecurity=False
        ).hexdigest()

    def json(self) -> Optional[dict[str, Any]]:
        """Returns our preparable json object."""

        return {
            "v": self.__value,
            "x": (
                (self.__expires - EPOCH).total_seconds()
                if self.__expires
                else None
            ),
            "c": (
                self.__class_name
                if not isinstance(self.__value, datetime)
                else (
                    "aware_datetime"
                    if self.__value.tzinfo
                    else "naive_datetime"
                )
            ),
            "!": self.hash()[: self.hash_length],
        }

    @staticmethod
    def instantiate(
        content: dict[str, Any],
        persistent: bool = True,
        verify: bool = True,
    ) -> Optional["CacheObject"]:
        """Loads back data read in and returns a CacheObject or None if it
        could not be loaded.

        You can pass in the contents of CacheObject.json() and you'll receive a
        copy assuming the hash checks okay
        """
        try:
            value = content["v"]
            expires = content["x"]
            if expires is not None:
                expires = datetime.fromtimestamp(expires, timezone.utc)

            # Acquire some useful integrity objects
            class_name = content.get("c", "")
            if not isinstance(class_name, str):
                raise AppriseImproperlyConfigured(
                    "Class name not expected string"
                )

            hashsum = content.get("!", "")
            if not isinstance(hashsum, str):
                raise AppriseImproperlyConfigured(
                    "SHA1SUM not expected string"
                )

        except (TypeError, KeyError, ValueError, OverflowError, OSError) as e:
            # A missing field or an unusable expiry (NaN, or far too big).
            # Only this entry is dropped.  Don't log the content, since it
            # may hold a password or key.
            logger.trace("CacheObject could not be parsed")
            logger.trace("CacheObject exception: %s", str(e))
            return None

        if class_name in ("aware_datetime", "naive_datetime", "datetime"):
            # If datetime is detected, it will fall under the naive category
            iso_format = (
                AWARE_DATE_ISO_FORMAT
                if class_name[0] == "a"
                else NAIVE_DATE_ISO_FORMAT
            )
            try:
                # Python v3.6 Support
                value = datetime.strptime(value, iso_format)

            except (TypeError, ValueError):
                # TypeError is thrown if content is not string
                # ValueError is thrown if the string is not a valid format
                logger.trace("CacheObject (dt) corrupted while loading")
                return None

        elif class_name == "bytes":
            try:
                # Convert our object back to a bytes
                value = base64.b64decode(value)

            except (TypeError, ValueError):
                # TypeError is thrown if content is not a string
                # ValueError (binascii.Error included) is thrown if the
                # string is not valid base64 or not plain ASCII
                logger.trace("CacheObject (bin) corrupted while loading")
                return None

        # Initialize our object
        co = CacheObject(value, expires, persistent=persistent)
        if verify and co.hash()[: co.hash_length] != hashsum:
            # Our object was tampered with (don't log its value)
            logger.debug("Tampering detected with a cache entry")
            del co
            return None

        return co

    @property
    def value(self) -> Any:
        """Returns our value."""
        return self.__value

    @property
    def persistent(self) -> bool:
        """Returns our persistent value."""
        return self.__persistent

    @property
    def expires(self) -> Optional[datetime]:
        """Returns the datetime the object will expire."""
        return self.__expires

    @property
    def expires_sec(self) -> Optional[float]:
        """Returns the number of seconds from now the object will expire."""

        return (
            None
            if self.__expires is None
            else max(
                0.0,
                (
                    self.__expires - datetime.now(tz=timezone.utc)
                ).total_seconds(),
            )
        )

    def __bool__(self) -> bool:
        """Returns True it the object hasn't expired, and False if it has."""
        if self.__expires is None:
            # No Expiry
            return True

        # Calculate if we've expired or not
        return self.__expires > datetime.now(tz=timezone.utc)

    def __eq__(self, other) -> bool:
        """Handles equality == flag."""
        if isinstance(other, CacheObject):
            return str(self) == str(other)

        return self.__value == other

    def __str__(self) -> str:
        """String output of our data."""
        persistent = "+" if self.persistent else "-"
        return f"{self.__class_name}:{persistent}:{self.__value} expires: " + (
            "never"
            if self.__expires is None
            else self.__expires.strftime(NAIVE_DATE_ISO_FORMAT)
        )


class CacheJSONEncoder(json.JSONEncoder):
    """A JSON Encoder for handling each of our cache objects."""

    def default(self, entry):
        if isinstance(entry, datetime):
            return entry.strftime(
                AWARE_DATE_ISO_FORMAT
                if entry.tzinfo is not None
                else NAIVE_DATE_ISO_FORMAT
            )

        elif isinstance(entry, CacheObject):
            return entry.json()

        elif isinstance(entry, bytes):
            return base64.b64encode(entry).decode("utf-8")

        return super().default(entry)


class PersistentStore:
    """An object to make working with persistent storage easier.

    read() and write() are used for direct file i/o

    set(), get() are used for caching
    """

    # The maximum file-size we will allow the persistent store to grow to
    # 1 MB = 1048576 bytes
    max_file_size = 1048576

    # 30 days in seconds
    default_file_expiry = 2678400

    # File encoding to use
    encoding = "utf-8"

    # Default data set
    base_key = "default"

    # Directory to store cache
    __cache_key = "cache"

    # Our Temporary working directory
    temp_dir = "tmp"

    # The directory our persistent store content gets placed in
    data_dir = "var"

    # Our Persistent Store File Extension
    __extension = ".psdata"

    # The file processes lock to take turns in a namespace.  The leading dot
    # keeps it out of files(), size() and delete().
    __lock_file = ".lock"

    # How long (in seconds) lock() and flush() wait for another thread or
    # process before carrying on without the lock
    lock_timeout = 10.0

    # Identify our backup file extension
    __backup_extension = "._psbak"

    # Used to verify the key specified is valid
    #  - must start with an alpha_numeric
    #  - following optional characters can include period, underscore and
    #    equal
    __valid_key = re.compile(r"[a-z0-9][a-z0-9._-]*", re.I)

    # Reference only
    __not_found_ref = (None, None)

    def __init__(
        self,
        path: Optional[str] = None,
        namespace: str = "default",
        mode: Optional[Union[str, PersistentStoreMode]] = None,
    ) -> None:
        """Provide the namespace to work within.

        namespaces can only contain alpha-numeric characters with the exception
        of '-' (dash), '_' (underscore), and '.' (period). The namespace must
        be be relative to the current URL being controlled.
        """
        # Initalize our mode so __del__() calls don't go bad on the
        # error checking below
        self.__mode = None

        # Populated only once and after size() is called
        self.__exclude_list = None

        # Files to renew on calls to flush
        self.__renew = set()

        # Keys we set or removed since our last save.  Only these get
        # written, so changes from other processes are kept.
        self.__changed = set()

        # Set by clear() with no keys, so the next save wipes everything on
        # disk, even keys we never saw
        self.__purged = False

        # How deep we are in nested lock() calls, and the process counting
        # them.  A forked child starts its count over.
        self.__lock_depth = 0
        self.__lock_pid = os.getpid()

        # A memory store is never shared with other processes, so a plain
        # thread lock is all it needs
        self.__memory_lock = FileLock()

        if not isinstance(namespace, str) or not self.__valid_key.fullmatch(
            namespace
        ):
            raise AppriseImproperlyConfigured(
                f"Persistent Storage namespace ({namespace}) provided is"
                " invalid"
            )

        if isinstance(path, str):
            # A storage path has been defined
            if mode is None:
                # Store Default if no mode was provided along side of it
                mode = PersistentStoreMode.AUTO

            # Store our information
            self.__base_path = os.path.join(path_decode(path), namespace)
            self.__temp_path = os.path.join(self.__base_path, self.temp_dir)
            self.__data_path = os.path.join(self.__base_path, self.data_dir)

        else:  # If no storage path is provide we set our mode to MEMORY
            mode = PersistentStoreMode.MEMORY
            self.__base_path = None
            self.__temp_path = None
            self.__data_path = None

        # The lock shared by everything using this namespace on disk.  We
        # keep hold of it so what it learns (such as being stuck) lasts
        # between our calls.
        self.__file_lock = (
            FileLock.get(os.path.join(self.__base_path, self.__lock_file))
            if self.__base_path
            else None
        )

        # Tracks when we have content to flush
        self.__dirty = False

        # A caching value to track persistent storage disk size
        self.__cache_size = None
        self.__cache_files = {}

        # Internal Cache
        self._cache = None

        try:
            # Store our mode
            self.__mode = (
                mode
                if isinstance(mode, PersistentStoreMode)
                else PersistentStoreMode(mode.lower())
            )

        except (AttributeError, ValueError):
            err = f"An invalid persistent storage mode ({mode}) was specified."
            logger.warning(err)
            raise AppriseImproperlyConfigured(err) from None

        if self.__mode == PersistentStoreMode.AUTO:
            # Save our changes when Python exits, in case we are still in
            # use then
            _AUTO_STORES.add(self)

        # Prepare our environment
        self.__prepare()

    def read(
        self,
        key: Optional[str] = None,
        compress: bool = True,
        expires: Union[bool, float, int] = False,
    ) -> Optional[bytes]:
        """Read stored content as bytes.

        With ``expires=False``, the entry is marked for renewal so pruning
        does not remove it.
        """
        # Use the default key so renewal targets the file actually read.
        if key is None:
            key = self.base_key

        try:
            with self.open(key, mode="rb", compress=compress) as fd:
                results = fd.read(self.max_file_size)
                if expires is False:
                    self.__renew.add(
                        os.path.join(
                            self.__data_path, f"{key}{self.__extension}"
                        )
                    )

                return results

        except (FileNotFoundError, exception.AppriseDiskIOError):
            # FileNotFoundError: No problem
            # exception.AppriseDiskIOError:
            #   - Logging of error already occurred inside self.open()
            pass

        except (OSError, zlib.error, EOFError, UnicodeDecodeError) as e:
            # We can't access the file or it does not exist
            logger.warning("Could not read with persistent key: %s", key)
            logger.debug("Persistent Storage Exception: %s", str(e))

        # return none
        return None

    def write(
        self,
        data: Union[bytes, str, Any],
        key: Optional[str] = None,
        compress: bool = True,
        _recovery: bool = False,
    ) -> bool:
        """Write content when it fits within the file-size limit.

        Content is stored as bytes. ``_recovery`` is for internal use.
        """

        if key is None:
            key = self.base_key

        elif not isinstance(key, str) or not self.__valid_key.fullmatch(key):
            raise AppriseImproperlyConfigured(
                f"Persistent Storage key ({key} provided is invalid"
            )

        if not isinstance(data, (bytes, str)):
            # Accept readable objects when they return bytes or text.
            if not (hasattr(data, "read") and callable(data.read)):
                raise AppriseImproperlyConfigured(
                    f"Invalid data type {type(data)} provided to Persistent"
                    " Storage"
                )

            try:
                # Read in our data
                data = data.read()
                if not isinstance(data, (bytes, str)):
                    raise AppriseImproperlyConfigured(
                        f"Invalid data type {type(data)} provided to"
                        " Persistent Storage"
                    )

            except Exception as e:
                logger.warning(
                    "Could read() from potential iostream with persistent "
                    "key: %s",
                    key,
                )
                logger.debug("Persistent Storage Exception: %s", str(e))
                raise exception.AppriseDiskIOError(
                    f"Invalid data type {type(data)} provided to Persistent"
                    " Storage"
                ) from None

        if self.__mode == PersistentStoreMode.MEMORY:
            # Nothing further can be done
            return False

        # Lock the namespace while we write, so a prune can't delete the
        # file mid-write.  If the lock stays busy we write anyway.
        lock = self.__namespace_lock()
        with lock.hold(self.__wait(lock, self.lock_timeout)):
            return self.__write(data, key, compress, _recovery)

    def __write(
        self,
        data: Union[bytes, str],
        key: str,
        compress: bool,
        _recovery: bool = False,
    ) -> bool:
        """write() once the namespace lock is held."""

        if _recovery:
            # Attempt to recover from a bad directory structure or setup
            self.__prepare()

        # generate our filename based on the key provided
        io_file = os.path.join(self.__data_path, f"{key}{self.__extension}")

        # Calculate the files current filesize
        try:
            prev_size = os.stat(io_file).st_size

        except FileNotFoundError:
            # No worries, no size to accommodate
            prev_size = 0

        except OSError as e:
            # Permission error of some kind or disk problem...
            # There is nothing we can do at this point
            logger.warning("Could not write with persistent key: %s", key)
            logger.debug("Persistent Storage Exception: %s", str(e))
            return False

        try:
            content = (
                data.encode(self.encoding) if isinstance(data, str) else data
            )

            if compress:
                # Compress first, so the size is known before writing
                content = gzip.compress(content)

            # Measure the folder again rather than trust an older count,
            # since other stores may have written to it since
            if (
                self.max_file_size > 0
                and (len(content) + self.size(lazy=False) - prev_size)
                > self.max_file_size
            ):
                # The content to store is too large.
                logger.warning(
                    "Persistent content exceeds allowable maximum file length"
                    f" ({int(self.max_file_size / 1024)}KB); provide"
                    f" {int(len(content) / 1024)}KB"
                )
                return False

            # Readers only ever see the old or the new content.  The old one
            # is kept as a backup.
            with atomic_write(
                io_file,
                temp_dir=self.__temp_path,
                backup=self.__backup(io_file),
                # Once in place it's saved, even where the folder can't be
                # synced (such as some network shares)
                strict=False,
            ) as f:
                f.write(content)

            # Log our progress
            logger.trace(
                "Wrote %d bytes of data to persistent key: %s",
                len(content),
                key,
            )

        except FileNotFoundError:
            # This happens if the directory path is gone preventing the file
            # from being created...
            if not _recovery:
                return self.__write(data, key, compress, _recovery=True)

            # We've already made our best effort to recover if we are here in
            # our code base... we're going to have to exit
            return False

        except (OSError, UnicodeEncodeError, zlib.error) as e:
            # We can't access the file or it does not exist
            logger.warning("Could not write to persistent key: %s", key)
            logger.debug("Persistent Storage Exception: %s", str(e))
            return False

        # Resetour reference variables
        self.__cache_size = None
        self.__cache_files.clear()

        # Content installed
        return True

    def __backup(self, path: str) -> str:
        """Return where the file at ``path`` is kept when it is replaced."""
        return path[: -len(self.__extension)] + self.__backup_extension

    def __set_aside(self, path: str) -> bool:
        """Move a damaged file into the temporary folder; never delete it.

        - It is kept there for someone to look at, never counts towards the
          storage size, and is pruned with the other temporary files.
        - Returns False when it could not be moved; the reason is logged.
        """
        aside = os.path.join(
            self.__temp_path, os.path.basename(path) + ".damaged"
        )
        try:
            os.makedirs(self.__temp_path, mode=0o770, exist_ok=True)
            os.replace(path, aside)
            logger.warning("Damaged persistent content set aside: %s", aside)

        except FileNotFoundError:
            # Already gone
            pass

        except OSError as e:
            # Permission error of some kind or disk problem...
            logger.warning(
                "Could not set aside damaged persistent content: %s", path
            )
            logger.debug("Persistent Storage Exception: %s", str(e))
            return False

        return True

    def open(
        self,
        key: Optional[str] = None,
        mode: str = "r",
        buffering: int = -1,
        encoding: Optional[str] = None,
        errors: Optional[str] = None,
        newline: Optional[str] = None,
        closefd: bool = True,
        opener: Optional[Any] = None,
        compress: bool = False,
        compresslevel: int = 9,
    ) -> Any:
        """Open a stored file by key, using the default when omitted."""

        if key is None:
            key = self.base_key

        elif not isinstance(key, str) or not self.__valid_key.fullmatch(key):
            raise AppriseImproperlyConfigured(
                f"Persistent Storage key ({key} provided is invalid"
            )

        if self.__mode == PersistentStoreMode.MEMORY:
            # Memory-only storage has no file that can be opened.
            raise exception.AppriseFileNotFound(
                "Persistent storage has no disk-backed file"
            )

        io_file = os.path.join(self.__data_path, f"{key}{self.__extension}")
        try:
            return (
                open(
                    io_file,
                    mode=mode,
                    buffering=buffering,
                    encoding=encoding,
                    errors=errors,
                    newline=newline,
                    closefd=closefd,
                    opener=opener,
                )
                if not compress
                else gzip.open(
                    io_file,
                    compresslevel=compresslevel,
                    encoding=encoding,
                    errors=errors,
                    newline=newline,
                )
            )

        except FileNotFoundError:
            # pass along (but wrap with Apprise exception)
            raise exception.AppriseFileNotFound(
                f"No such file or directory: '{io_file}'"
            ) from None

        except (OSError, zlib.error) as e:
            # We can't access the file or it does not exist
            logger.warning("Could not read with persistent key: %s", key)
            logger.debug("Persistent Storage Exception: %s", str(e))
            raise exception.AppriseDiskIOError(str(e)) from None

    def get(
        self,
        key: str,
        default: Any = None,
        lazy: bool = True,
    ) -> Any:
        """Fetches from cache."""

        if self._cache is None and not self.__load_cache():
            return default

        if (
            key in self._cache
            and self.__mode != PersistentStoreMode.MEMORY
            and not self.__dirty
        ):
            # ensure we renew our content
            self.__renew.add(self.cache_file)

        return self._cache[key].value if self._cache.get(key) else default

    def set(
        self,
        key: str,
        value: Any,
        expires: Union[float, int, datetime, bool, None] = None,
        persistent: bool = True,
        lazy: bool = True,
    ) -> bool:
        """Cache reference."""

        if self._cache is None and not self.__load_cache():
            return False

        cache = CacheObject(value, expires, persistent=persistent)
        # Fetch our cache value
        try:
            if lazy and cache == self._cache[key]:
                # We're done; nothing further to do
                return True

        except KeyError:
            pass

        # Replacing a saved entry changes what is on disk too
        replaced = key in self._cache and self._cache[key].persistent

        # Store our new cache
        self._cache[key] = cache

        # Set our dirty flag, but never clear it.  An earlier change may
        # still be waiting to be written.
        self.__dirty = self.__dirty or persistent or replaced

        if persistent or replaced:
            # Track the key so the next save writes it
            self.__changed.add(key)

        if self.__dirty and self.__mode == PersistentStoreMode.FLUSH:
            # Flush changes to disk
            return self.flush()

        return True

    def clear(self, *args: str) -> Optional[bool]:
        """Remove selected cache keys, or all keys when none are given.

        Examples: ``clear("key")``, ``clear("key1", "key2")``, or
        ``clear()``.
        """
        if self._cache is None and not self.__load_cache():
            return False

        if args:
            for arg in args:
                # Remove our copy, if we have one
                self._cache.pop(arg, None)

                # Set our dirty flag (if not set already)
                self.__dirty = True

                # Track the key so the next save removes it from disk.  We
                # do this even without a copy, since another store may
                # have saved it since we last read the disk.
                self.__changed.add(arg)

        else:
            # Remove everything, even if this store looks empty.  Other
            # processes may have saved keys we never saw.

            # Set our dirty flag (if not set already)
            self.__dirty = True

            # Reset our object
            self._cache.clear()

            # Have the next save wipe the whole file
            self.__purged = True
            self.__changed.clear()

        if self.__dirty and self.__mode == PersistentStoreMode.FLUSH:
            # Flush changes to disk
            return self.flush()

    def prune(self) -> bool:
        """Eliminates expired cache entries."""
        if self._cache is None and not self.__load_cache():
            return False

        change = False
        for key in list(self._cache.keys()):
            if key not in self:
                # It's identified as being expired
                if not change and self._cache[key].persistent:
                    # track change only if content was persistent
                    change = True

                    # Set our dirty flag
                    self.__dirty = True

                # Our copy expired, so we have no value of our own to save.
                # Saves already leave expired values out, so another
                # store's newer value for this key is kept.
                self.__changed.discard(key)

                del self._cache[key]

        if self.__dirty and self.__mode == PersistentStoreMode.FLUSH:
            # Flush changes to disk
            return self.flush()

        return change

    def __load_cache(self, _recovery=False):
        """Loads our cache.

        _recovery is reserved for internal usage and should not be changed
        """

        # Prepare our dirty flag
        self.__dirty = False

        if self.__mode == PersistentStoreMode.MEMORY:
            # Nothing further to do
            self._cache = {}
            return True

        # Prepare our cache file
        cache_file = self.cache_file
        try:
            # Read our content from disk.  Anything dropped from it makes
            # us dirty, so the next save leaves it out.
            self._cache, self.__dirty = self.__read_entries()

        except DAMAGED_CONTENT_ERRORS:
            # Let users known there was a problem
            logger.warning(
                "Corrupted access persistent cache content: %s", cache_file
            )

            # None of it can be used, so start from nothing
            self._cache = {}

            if not _recovery and self.__set_aside(cache_file):
                # Start again without it
                return self.__load_cache(_recovery=True)

            return False

        except FileNotFoundError:
            # No problem; no cache to load
            self._cache = {}

        except OSError as e:
            # Permission error of some kind or disk problem...
            # There is nothing we can do at this point
            logger.warning(
                "Could not load persistent cache for namespace %s",
                os.path.basename(self.__base_path),
            )
            logger.debug("Persistent Storage Exception: %s", str(e))
            return False

        # Ensure our dirty flag is set to False
        return True

    def __prepare(self, flush=True):
        """Prepares a working environment."""
        if self.__mode != PersistentStoreMode.MEMORY:
            # Ensure our path exists
            try:
                os.makedirs(self.__base_path, mode=0o770, exist_ok=True)

            except OSError as e:
                # Permission error
                logger.debug(
                    "Could not create persistent store directory %s",
                    self.__base_path,
                )
                logger.debug("Persistent Storage Exception: %s", str(e))

                # Mode changed back to MEMORY
                self.__mode = PersistentStoreMode.MEMORY

            # Ensure our path exists
            try:
                os.makedirs(self.__temp_path, mode=0o770, exist_ok=True)

            except OSError as e:
                # Permission error
                logger.debug(
                    "Could not create persistent store directory %s",
                    self.__temp_path,
                )
                logger.debug("Persistent Storage Exception: %s", str(e))

                # Mode changed back to MEMORY
                self.__mode = PersistentStoreMode.MEMORY

            try:
                os.makedirs(self.__data_path, mode=0o770, exist_ok=True)

            except OSError as e:
                # Permission error
                logger.debug(
                    "Could not create persistent store directory %s",
                    self.__data_path,
                )
                logger.debug("Persistent Storage Exception: %s", str(e))

                # Mode changed back to MEMORY
                self.__mode = PersistentStoreMode.MEMORY

            if self.__mode is PersistentStoreMode.MEMORY:
                logger.warning(
                    "The persistent storage could not be fully initialized; "
                    "operating in MEMORY mode"
                )

            else:
                if self._cache:
                    # Recovery taking place
                    self.__dirty = True
                    logger.warning(
                        "The persistent storage environment was disrupted"
                    )

                    if self.__mode is PersistentStoreMode.FLUSH and flush:
                        # Flush changes to disk
                        return self.flush(_recovery=True)

    @contextlib.contextmanager
    def lock(self, timeout: Optional[float] = None) -> Iterator[bool]:
        """Hold this namespace while reading and changing values in it.

        Use it when a new value depends on the current one, such as a
        counter.  Other threads, other stores for the same namespace and
        other processes sharing the storage path wait their turn::

            with self.store.lock():
                count = self.store.get("count", 0) + 1
                self.store.set("count", count)

        - On entry, values other processes saved are read in, so the block
          starts from the newest data.  This store's unsaved changes stay.
        - On exit, changes are saved straight away in every mode, even when
          the block raised an error.
        - Keep the block short and never make network requests inside it.
          Others wait on it for up to ``timeout`` seconds
          (``lock_timeout`` when not given).
        - Yields True while everyone else is held off.  The block still
          runs when that could not be done, and False is yielded:

          - Another thread or process kept the lock past the time limit.
          - The storage path does not support file locks (such as some
            network shares), or the lock file can't be used.

          Code that must never run alongside another copy of itself should
          check this and back out.
        - Calls may be nested in the same thread.
        """
        lock = self.__namespace_lock()

        # How long we may wait for the lock
        wait = self.__wait(
            lock, self.lock_timeout if timeout is None else timeout
        )

        # Wait our turn (FileLock logs it if the lock stays busy)
        held = lock.acquire(wait)

        # The process we entered in; it changes if we fork inside lock()
        pid = os.getpid()

        if held and self.__lock_pid != pid:
            # We're a forked copy.  A thread that was inside lock() when we
            # forked doesn't exist here, so its count goes too.  Holding the
            # lock means no other thread here is inside it either.
            self.__lock_depth = 0
            self.__lock_pid = pid

        # Only the outermost lock() refreshes and saves.  If we didn't get
        # the lock we can't track nesting, so every call does both.
        outer = not held or self.__lock_depth == 0
        if held:
            self.__lock_depth += 1

        # True only when no other thread or process can get in
        alone = held and lock.state is AppriseLockState.HELD

        try:
            if outer:
                # Start from the newest values other processes saved
                self.__refresh(alone)

            yield alone

        finally:
            if held and pid == os.getpid():
                # Leaving one level of lock().  Skipped when we forked
                # inside it, since the child started its count over and a
                # thread there may be inside lock() now.
                self.__lock_depth -= 1

            try:
                if outer:
                    # Save right away so others see our changes.  If we
                    # already waited out the timeout, don't wait again.
                    self.__flush(wait if held else 0)

            finally:
                if held:
                    # Always let others in, even if the save failed
                    lock.release()

    def __namespace_lock(self) -> FileLock:
        """Return the lock shared by everything using this namespace."""
        return (
            self.__memory_lock
            if self.__mode == PersistentStoreMode.MEMORY
            else self.__file_lock
        )

    @staticmethod
    def __wait(lock: FileLock, timeout: float) -> float:
        """Return how long to wait for ``lock``, at most ``timeout`` seconds.

        A lock that stayed busy for a whole wait last time was likely left
        behind (such as by a crashed client on a network share).  It is
        tried once without waiting until it can be taken again, so every
        save is not held up by it.
        """
        # Wait the full time unless the last try found it stuck
        return 0.0 if lock.state is AppriseLockState.BUSY else timeout

    def __refresh(self, held: bool) -> None:
        """Read in what other processes saved, keeping our own changes.

        ``held``: whether this thread holds the namespace lock.
        """

        if self.__mode == PersistentStoreMode.MEMORY:
            # Nothing here is shared with anyone else
            return

        if self._cache is None:
            # Nothing loaded yet, so a fresh load is all we need
            if self.__load_cache() and held:
                # Our copy matches the disk until we let go of the lock
                self.__namespace_lock().synced = self

            return

        # Merge what's on disk with our own changes
        self.__merge(held)

    def __merge(self, held: bool) -> None:
        """Fold the copy saved on disk into our cache.

        - Keys this store set or removed keep our version.
        - Every other key takes the version on disk, so changes another
          process saved are kept instead of being overwritten by our older
          copy.
        - Values kept in memory only (``persistent=False``) never reach the
          disk, so ours carry over unchanged.
        - If the disk copy can't be read, our cache is left as it is.
        - ``held``: whether this thread holds the namespace lock.  The disk
          is not read again while nobody can have changed it since.
        """
        lock = self.__namespace_lock()
        if held and lock.synced is self:
            # We've held the lock since our copy last matched the disk
            return

        # Start from what's on disk, unless clear() wiped everything
        saved = {} if self.__purged else self.__read_disk()
        if saved is None:
            # Can't read it, so keep our copy for the next save to replace
            return

        for key in self.__changed:
            entry = self._cache.get(key)
            if entry is not None and entry.persistent:
                # Our newer value wins
                saved[key] = entry

            else:
                # We removed it, or it's memory-only now
                saved.pop(key, None)

        for key, entry in self._cache.items():
            if not entry.persistent:
                # Memory-only values stay with this store
                saved[key] = entry

        # What's on disk, plus our own changes
        self._cache = saved

        if held:
            # Our copy matches the disk until we let go of the lock
            lock.synced = self

    def __read_cache_bytes(self, f: gzip.GzipFile) -> bytes:
        """Return the unpacked cache content read from ``f``.

        - Reads at most one byte past ``max_file_size``, so a small file
          that unpacks into a huge one never fills the memory.
        - Content over the limit raises ValueError, so it is handled like
          any other damaged cache.  Saves never write that much.
        """
        if self.max_file_size <= 0:
            # No limit was set
            return f.read()

        # Read one byte past the limit to see if it's too big
        content = f.read(self.max_file_size + 1)
        if len(content) > self.max_file_size:
            logger.warning(
                "Persistent cache content exceeds the %dKB limit: %s",
                int(self.max_file_size / 1024),
                self.cache_file,
            )
            raise ValueError("Persistent cache content is too large")

        return content

    def __read_entries(self) -> tuple[dict[str, CacheObject], bool]:
        """Read the cache file and return its usable entries.

        - Also returns whether any entry was left out (damaged or expired).
        - Errors are passed on (FileNotFoundError, OSError, or one of
          ``DAMAGED_CONTENT_ERRORS``), since each caller handles them its
          own way.
        """
        with gzip.open(self.cache_file, "rb") as f:
            # Unpack and parse it
            content = json.loads(
                self.__read_cache_bytes(f).decode(self.encoding)
            )

        entries = {}
        dropped = False
        for k, v in content.items():
            co = CacheObject.instantiate(v)
            if co:
                # Keep only entries that are intact and not expired
                entries[k] = co

            else:
                # Left out; whoever saves next drops it from the disk too
                dropped = True

        return entries, dropped

    def __read_disk(self) -> Optional[dict[str, CacheObject]]:
        """Return the entries saved on disk right now.

        Returns an empty dict when nothing is saved yet, and None when the
        file can't be read.  A damaged file is set aside, so the next save
        starts a new one.
        """
        try:
            # Read our content from disk
            entries, _ = self.__read_entries()
            return entries

        except FileNotFoundError:
            # Nothing was saved yet, or it was cleaned up
            return {}

        except DAMAGED_CONTENT_ERRORS:
            # Set it aside for someone to look at.  The caller keeps what
            # it already has.
            logger.warning(
                "Corrupted access persistent cache content: %s",
                self.cache_file,
            )
            self.__set_aside(self.cache_file)
            return None

        except OSError as e:
            # Can't read it right now, so the caller keeps what it has
            logger.debug(
                "Could not read persistent cache content: %s", self.cache_file
            )
            logger.debug("Persistent Storage Exception: %s", str(e))
            return None

    def flush(
        self,
        force: bool = False,
        _recovery: bool = False,
    ) -> bool:
        """Save the cache to disk.

        - Only keys this store changed are written.  Anything another
          process saved since this store last read the disk is kept.
        - The namespace lock is held while the disk is read and written, so
          two saves never interleave.
        """
        return self.__flush(
            self.lock_timeout, force=force, _recovery=_recovery
        )

    def __flush(
        self,
        timeout: float,
        force: bool = False,
        _recovery: bool = False,
    ) -> bool:
        """flush(), waiting up to ``timeout`` seconds for the lock."""

        if (
            self.__mode == PersistentStoreMode.MEMORY
            or self._cache is None
            or not (force or self.__dirty)
        ):
            # Nothing to write, though file timestamps may still be renewed
            return self.__save(force=force, _recovery=_recovery)

        # Keep other savers out while we read, merge and write.  If the
        # lock stays busy we save anyway.
        lock = self.__namespace_lock()
        # Only a lock that truly holds everyone off can be trusted
        with lock.hold(self.__wait(lock, timeout)) as held:
            # Pick up what other processes saved since our last read
            self.__merge(held)

            # Write the merged copy
            saved = self.__save(force=force, _recovery=_recovery)
            if held:
                # A good save leaves the disk matching our copy.  After a
                # failed one, read it again next time to be safe.
                lock.synced = self if saved else None

            if not saved:
                return False

            # Saved, so nothing is pending any more
            self.__changed.clear()
            self.__purged = False
            return True

    def __save(
        self,
        force: bool = False,
        _recovery: bool = False,
    ) -> bool:
        """Write our cache to disk as it is; flush() prepares it first."""

        if self.__mode == PersistentStoreMode.MEMORY:
            # nothing to do
            return True

        while self.__renew:
            # update our files
            path = self.__renew.pop()
            ftime = time.time()

            try:
                # (access_time, modify_time)
                os.utime(path, (ftime, ftime))
                logger.trace("file timestamp updated: %s", path)

            except FileNotFoundError:
                # No worries... move along
                pass

            except OSError as e:
                # We can't access the file or it does not exist
                logger.debug("Could not update file timestamp: %s", path)
                logger.debug("Persistent Storage Exception: %s", str(e))

        if self._cache is None:
            # The cache was never loaded, so there is nothing to save
            return True

        if not force and self.__dirty is False:
            # Nothing further to do
            logger.trace("Persistent cache is consistent with memory map")
            return True

        if _recovery:
            # Attempt to recover from a bad directory structure or setup
            self.__prepare(flush=False)

        # Unset our size lazy setting
        self.__cache_size = None
        self.__cache_files.clear()

        # Prepare our cache file
        cache_file = self.cache_file
        if not self._cache:
            #
            # We're deleting the cache file s there are no entries left in it
            #
            backup_file = self.__backup(cache_file)

            try:
                os.unlink(backup_file)
                logger.trace(
                    "Removed previous persistent cache backup: %s", backup_file
                )

            except FileNotFoundError:
                # no worries; we were removing it anyway
                pass

            except OSError as e:
                # Permission error of some kind or disk problem...
                # There is nothing we can do at this point
                logger.warning(
                    "Could not remove persistent cache backup: %s", backup_file
                )
                logger.debug("Persistent Storage Exception: %s", str(e))
                return False

            try:
                os.rename(cache_file, backup_file)
                logger.trace(
                    "Persistent cache backup file created: %s", backup_file
                )

            except FileNotFoundError:
                # Not a problem; do not create a log entry
                pass

            except OSError as e:
                # This isn't good... we couldn't put our new file in place
                logger.warning(
                    "Could not remove stale persistent cache file: %s",
                    cache_file,
                )
                logger.debug("Persistent Storage Exception: %s", str(e))
                return False

            # The disk now matches our empty cache
            self.__dirty = False
            return True

        #
        # If we get here, we need to update our file based cache
        #

        try:
            # The cache as JSON, before it is compressed
            raw = json.dumps(
                {k: v for k, v in self._cache.items() if v and v.persistent},
                separators=JSON_COMPACT_SEPARATORS,
                cls=CacheJSONEncoder,
            ).encode(self.encoding)

            if 0 < self.max_file_size < len(raw):
                # Too big to ever load back, so do not write it
                logger.error(
                    "Persistent cache exceeds the %dKB limit and was not "
                    "saved: %s",
                    int(self.max_file_size / 1024),
                    cache_file,
                )
                return False

            # Compress it to save space
            content = gzip.compress(raw)

            # Readers only ever see the old or the new copy.  The old one is
            # kept as a backup.
            with atomic_write(
                cache_file,
                temp_dir=self.__temp_path,
                backup=self.__backup(cache_file),
                # Once in place it's saved, even where the folder can't be
                # synced (such as some network shares)
                strict=False,
            ) as f:
                f.write(content)

        except FileNotFoundError:
            # This happens if the directory path is gone preventing the file
            # from being created...
            if not _recovery:
                return self.__save(force=True, _recovery=True)

            # We've already made our best effort to recover; give up
            return False

        except (TypeError, ValueError, RecursionError) as e:
            # JSON object contains content that can not be encoded to disk,
            # such as an object that refers to itself or one nested too
            # deeply
            logger.error(
                "Persistent cache can not be written; bad input data: %s",
                cache_file,
            )
            logger.debug("Persistent Storage Exception: %s", str(e))
            return False

        except (OSError, zlib.error) as e:
            logger.error("Could not save persistent cache: %s", cache_file)
            logger.debug("Persistent Storage Exception: %s", str(e))
            return False

        # Ensure our dirty flag is set to False
        self.__dirty = False

        return True

    def files(
        self,
        exclude: bool = True,
        lazy: bool = True,
    ) -> list[str]:
        """Returns the total files."""

        if lazy and exclude in self.__cache_files:
            # Take an early exit with our cached results
            return self.__cache_files[exclude]

        elif self.__mode == PersistentStoreMode.MEMORY:
            # Take an early exit
            # exclude is our cache switch and can be either True or False.
            # For the below, we just set both cases and set them up as an
            # empty record
            self.__cache_files.update({True: [], False: []})
            return []

        if not lazy or self.__exclude_list is None:
            # A list of criteria that should be excluded from the size count
            self.__exclude_list = (
                # Exclude backup cache file from count
                re.compile(
                    re.escape(
                        os.path.join(
                            self.__base_path,
                            f"{self.__cache_key}{self.__backup_extension}",
                        )
                    )
                ),
                # Exclude temporary files
                re.compile(re.escape(self.__temp_path) + r"[/\\].+"),
                # Exclude custom backup persistent files
                re.compile(
                    re.escape(self.__data_path)
                    + r"[/\\].+"
                    + re.escape(self.__backup_extension)
                ),
            )

        try:
            if exclude:
                self.__cache_files[exclude] = [
                    path
                    for path in filter(
                        os.path.isfile,
                        glob.glob(
                            os.path.join(self.__base_path, "**", "*"),
                            recursive=True,
                        ),
                    )
                    if next(
                        (False for p in self.__exclude_list if p.match(path)),
                        True,
                    )
                ]

            else:  # No exclusion list applied
                self.__cache_files[exclude] = list(
                    filter(
                        os.path.isfile,
                        glob.glob(
                            os.path.join(self.__base_path, "**", "*"),
                            recursive=True,
                        ),
                    )
                )

        except OSError:
            # We can't access the directory or it does not exist
            self.__cache_files[exclude] = []

        return self.__cache_files[exclude]

    @staticmethod
    def disk_scan(
        path: str,
        namespace: Optional[
            Union[str, Sequence[str], AbstractSet[str]]
        ] = None,
        closest: bool = True,
    ) -> list[str]:
        """Scan a path and return the detected namespaces."""

        logger.trace("Persistent path can of: %s", path)

        def is_namespace(x):
            """Validate what was detected is a valid namespace.

            A link is never one; it could lead a prune outside ``path``.
            """
            entry = os.path.join(path, x)
            return (
                os.path.isdir(entry)
                and not os.path.islink(entry)
                and PersistentStore.__valid_key.fullmatch(x)
            )

        # Handle our namespace searching
        if namespace:
            if isinstance(namespace, str):
                namespace = [namespace]

            elif not isinstance(namespace, (tuple, set, list)):
                raise AppriseImproperlyConfigured(
                    "namespace must be None, a string, or a tuple/set/list "
                    "of strings"
                )

        try:
            # Acquire all of the files in question.  An empty entry in the
            # namespace list matches nothing, so a prune can not widen to
            # every namespace by mistake.
            namespaces = (
                [
                    ns
                    for ns in filter(is_namespace, os.listdir(path))
                    if not namespace
                    or next(
                        (True for n in namespace if n and ns.startswith(n)),
                        False,
                    )
                ]
                if closest
                else [
                    ns
                    for ns in filter(is_namespace, os.listdir(path))
                    if not namespace or ns in namespace
                ]
            )

        except FileNotFoundError:
            # no worries; Nothing to do
            logger.debug("Disk Prune path not found; nothing to clean.")
            return []

        except OSError as e:
            # Permission error of some kind or disk problem...
            # There is nothing we can do at this point
            logger.error("Disk Scan detetcted inaccessible path: %s", path)
            logger.debug("Persistent Storage Exception: %s", str(e))
            return []

        return namespaces

    @staticmethod
    def disk_prune(
        path: str,
        namespace: Optional[
            Union[str, Sequence[str], AbstractSet[str]]
        ] = None,
        expires: Optional[Union[int, float]] = None,
        action: bool = False,
    ) -> dict[str, list[dict[str, Union[str, bool]]]]:
        """Find expired persistent files below ``path``.

        ``namespace`` limits the scan. ``action=False`` previews matches;
        ``action=True`` removes them and records the result.
        """

        # Prepare our File Expiry.  A missing or negative value falls
        # back to the default expiry.
        try:
            expires = datetime.now() - timedelta(
                seconds=expires
                if isinstance(expires, (float, int)) and expires >= 0
                else PersistentStore.default_file_expiry
            )

        except OverflowError:
            # Further back than a date can go (such as infinity), so no
            # file is old enough to remove
            expires = datetime.min

        # Get our namespaces
        namespaces = PersistentStore.disk_scan(path, namespace)

        # Track matches
        map_ = {}

        for namespace in namespaces:
            # Prepare our map
            map_[namespace] = []

            # Reference Directories
            base_dir = os.path.join(path, namespace)
            data_dir = os.path.join(base_dir, PersistentStore.data_dir)
            temp_dir = os.path.join(base_dir, PersistentStore.temp_dir)

            # Careful to only focus on files created by this Persistent Store
            # object
            files = [
                os.path.join(
                    base_dir,
                    f"{PersistentStore.__cache_key}"
                    f"{PersistentStore.__extension}",
                ),
                os.path.join(
                    base_dir,
                    f"{PersistentStore.__cache_key}"
                    f"{PersistentStore.__backup_extension}",
                ),
            ]

            # Update our files (applying what was defined above too)
            valid_data_re = re.compile(
                r".*("
                + re.escape(PersistentStore.__extension)
                + r"|"
                + re.escape(PersistentStore.__backup_extension)
                + r")$"
            )

            files = [
                path
                for path in filter(
                    os.path.isfile,
                    chain(
                        glob.glob(
                            os.path.join(data_dir, "*"), recursive=False
                        ),
                        files,
                    ),
                )
                if valid_data_re.match(path)
            ]

            # Now all temporary files
            files.extend(
                list(
                    filter(
                        os.path.isfile,
                        glob.glob(
                            os.path.join(temp_dir, "*"), recursive=False
                        ),
                    )
                )
            )

            if any(os.path.islink(d) for d in (base_dir, data_dir, temp_dir)):
                # A link could lead us outside the storage path.  Check again
                # here in case one was swapped in after the scan.
                logger.warning(
                    "Disk Prune (ns=%s) skipped; a link sits in place of "
                    "one of its folders",
                    namespace,
                )
                continue

            # Track if we should do a directory sweep later on
            dir_sweep = True

            # A preview changes nothing, so it never takes the lock
            lock = None
            if action:
                # Lock the namespace while we delete its files, so no store
                # reads or saves at the same time.  We don't wait: a busy
                # namespace is skipped and pruned next time.
                lock = FileLock.get(
                    os.path.join(base_dir, PersistentStore.__lock_file)
                )

                # Another thread in this process may be using it
                in_use = not lock.acquire(0)
                if not in_use and (
                    lock.state is AppriseLockState.BUSY or lock.depth > 1
                ):
                    # Another process has it, or this thread is inside a
                    # lock() on it right now
                    lock.release()
                    in_use = True

                if in_use:
                    # Leave this namespace alone for now
                    logger.info(
                        "Disk Prune (ns=%s, clean=yes) skipped; the "
                        "namespace is in use",
                        namespace,
                    )
                    continue

                # We have it now.  If file locks don't work here we carry on
                # anyway, or this storage would never get cleaned up.  Only
                # expired files are removed.

            try:
                # Scan our files
                for file in files:
                    try:
                        mtime = datetime.fromtimestamp(os.path.getmtime(file))

                    except FileNotFoundError:
                        # no worries; we were removing it anyway
                        continue

                    except OSError as e:
                        # Permission error of some kind or disk problem...
                        # There is nothing we can do at this point
                        logger.error(
                            "Disk Prune (ns=%s, clean=%s) detetcted "
                            "inaccessible file: %s",
                            namespace,
                            "yes" if action else "no",
                            file,
                        )
                        logger.debug(
                            "Persistent Storage Exception: %s", str(e)
                        )

                        # No longer worth doing a directory sweep
                        dir_sweep = False
                        continue

                    if expires < mtime:
                        continue

                    #
                    # Handle Removing
                    #
                    record = {
                        "path": file,
                        "removed": False,
                    }

                    if action:
                        try:
                            os.unlink(file)
                            # Update our record
                            record["removed"] = True
                            logger.info(
                                "Disk Prune (ns=%s, clean=%s) removed "
                                "persistent file: %s",
                                namespace,
                                "yes" if action else "no",
                                file,
                            )

                        except FileNotFoundError:
                            # no longer worth doing a directory sweep
                            dir_sweep = False

                            # otherwise, no worries; we were removing the file
                            # anyway

                        except OSError as e:
                            # Permission error of some kind or disk problem...
                            # There is nothing we can do at this point
                            logger.error(
                                "Disk Prune (ns=%s, clean=%s) failed to "
                                "remove persistent file: %s",
                                namespace,
                                "yes" if action else "no",
                                file,
                            )

                            logger.debug(
                                "Persistent Storage Exception: %s", str(e)
                            )

                            # No longer worth doing a directory sweep
                            dir_sweep = False

                    # Store our record
                    map_[namespace].append(record)

            finally:
                if lock is not None:
                    # Always let go, even after an error.  We release before
                    # the folder sweep below so an idle lock file can go.
                    lock.release()

            # Memory tidy
            del files

            if dir_sweep:
                # Gracefully cleanup our namespace directory. It's okay if we
                # fail; This just means there were files in the directory.
                for dirpath in (temp_dir, data_dir, base_dir):
                    if action:
                        if dirpath == base_dir:
                            # The lock file may be all that's left.  Remove
                            # it so the folder can go too, as long as nobody
                            # is using it.
                            PersistentStore.__remove_idle_lock(base_dir)

                        try:
                            os.rmdir(dirpath)
                            logger.info(
                                "Disk Prune (ns=%s, clean=%s) removed "
                                "persistent dir: %s",
                                namespace,
                                "yes" if action else "no",
                                dirpath,
                            )
                        except OSError:
                            # do nothing;
                            pass
        return map_

    @staticmethod
    def __remove_idle_lock(base_dir: str) -> bool:
        """Remove a namespace's lock file once nothing else is left there.

        - Leaves it alone while any other file or folder remains, since the
          namespace may still be in use.
        - Leaves it alone while any thread or process holds it.
        - Returns True when the lock file is gone afterwards.
        """
        try:
            if os.listdir(base_dir) != [PersistentStore.__lock_file]:
                # Other content remains, or there is no lock file at all
                return False

        except OSError:
            # The folder is gone or unreadable; nothing to do
            return False

        return FileLock.get(
            os.path.join(base_dir, PersistentStore.__lock_file)
        ).remove()

    def size(
        self,
        exclude: bool = True,
        lazy: bool = True,
    ) -> int:
        """Returns the total size of the persistent storage in bytes."""

        if lazy and self.__cache_size is not None:
            # Take an early exit
            return self.__cache_size

        elif self.__mode == PersistentStoreMode.MEMORY:
            # Take an early exit
            self.__cache_size = 0
            return self.__cache_size

        # Get a list of files (file paths) in the given directory
        try:
            self.__cache_size = sum(
                os.stat(path).st_size
                for path in self.files(exclude=exclude, lazy=lazy)
            )

        except OSError:
            # We can't access the directory or it does not exist
            self.__cache_size = 0

        return self.__cache_size

    def __del__(self) -> None:
        """Deconstruction of our object."""

        if self.__mode == PersistentStoreMode.AUTO:
            # Flush changes to disk
            self.flush()

    def __delitem__(self, key: str) -> None:
        """Remove a cache entry by its key."""
        if self._cache is None and not self.__load_cache():
            raise KeyError("Could not initialize cache")

        try:
            if self._cache[key].persistent:
                # Set our dirty flag in advance
                self.__dirty = True

                # Track the key so the next save removes it from disk
                self.__changed.add(key)

            # Store our new cache
            del self._cache[key]

        except KeyError:
            # Nothing to do
            raise

        if self.__dirty and self.__mode == PersistentStoreMode.FLUSH:
            # Flush changes to disk
            self.flush()

        return

    def __contains__(self, key: str) -> bool:
        """Return whether storage contains a non-expired key."""
        if self._cache is None and not self.__load_cache():
            return False

        return key in self._cache and self._cache[key]

    def __setitem__(self, key: str, value: Any) -> None:
        """Sets a cache value without disrupting existing settings in place."""

        if self._cache is None and not self.__load_cache():
            raise KeyError("Could not initialize cache")

        # An expired entry counts as missing, so it is replaced with one that
        # never expires.  A memory-only entry is still kept off the disk.
        entry = self._cache.get(key)
        if not entry and not self.set(
            key, value, persistent=entry is None or entry.persistent
        ):
            raise KeyError("Could not set cache")

        else:
            # Update our value
            self._cache[key].set(value)

            if self._cache[key].persistent:
                # Set our dirty flag in advance
                self.__dirty = True

                # Track the key so the next save writes it
                self.__changed.add(key)

        if self.__dirty and self.__mode == PersistentStoreMode.FLUSH:
            # Flush changes to disk
            self.flush()

        return

    def __getitem__(self, key: str) -> Any:
        """Returns the indexed value."""

        if self._cache is None and not self.__load_cache():
            raise KeyError("Could not initialize cache")

        result = self.get(key, default=self.__not_found_ref, lazy=False)
        if result is self.__not_found_ref:
            raise KeyError(f" {key} not found in cache")

        return result

    def keys(self) -> KeysView[str]:
        """Returns the keys that have not expired, in the order added."""
        if self._cache is None and not self.__load_cache():
            # There are no keys to return
            return {}.keys()

        # An entry is False once it has expired
        return {k: v for k, v in self._cache.items() if v}.keys()

    def delete(
        self,
        *args: str,
        all: Optional[bool] = None,
        temp: Optional[bool] = None,
        cache: Optional[bool] = None,
        validate: bool = True,
    ) -> bool:
        """Delete selected files, cached data, or all stored content.

        Examples: ``delete("key", "key2")`` or ``delete(all=True)``.

        The namespace lock is held meanwhile, so a save in progress elsewhere
        can't put back what was just deleted.
        """
        lock = self.__namespace_lock()
        with lock.hold(self.__wait(lock, self.lock_timeout)):
            return self.__delete(
                *args, all=all, temp=temp, cache=cache, validate=validate
            )

    def __delete(
        self,
        *args: str,
        all: Optional[bool] = None,
        temp: Optional[bool] = None,
        cache: Optional[bool] = None,
        validate: bool = True,
    ) -> bool:
        """delete(), once the namespace lock is held (or given up on)."""

        # Our failure flag
        has_error = False

        valid_key_re = re.compile(
            r"^(?P<key>.+)("
            + re.escape(self.__backup_extension)
            + r"|"
            + re.escape(self.__extension)
            + r")$",
            re.I,
        )

        # Default asignments
        if all is None:
            all = bool(not (len(args) or temp or cache))
        if temp is None:
            temp = bool(all)
        if cache is None:
            cache = bool(all)

        if cache:
            # The cache file goes below, so no store's copy can be trusted
            # to match the disk any more
            self.__namespace_lock().synced = None

        if cache and self._cache is not None:
            # Reset our object.  Even an empty cache can have removals
            # waiting to be saved.
            self._cache.clear()
            # Reset dirt flag
            self.__dirty = False

            # The cache file is deleted below, so there's nothing to save
            self.__changed.clear()
            self.__purged = False

        # Set when the cache file (or its backup) could not be removed
        cache_left = False

        # List the folder again rather than trust an older list, since other
        # stores may have added files since
        for path in self.files(exclude=False, lazy=False):
            # Some information we use to validate the actions of our clean()
            # call. This is so we don't remove anything we shouldn't
            base = os.path.dirname(path)
            fname = os.path.basename(path)

            # Clean printable path details
            ppath = os.path.join(os.path.dirname(base), fname)

            if base == self.__base_path and cache:
                # We're handling a cache file (hopefully)
                result = valid_key_re.match(fname)
                key = (
                    None
                    if not result
                    else (
                        result["key"]
                        if self.__valid_key.fullmatch(result["key"])
                        else None
                    )
                )

                if validate and key != self.__cache_key:
                    # We're not dealing with a cache key
                    logger.debug(
                        "Persistent File cleanup ignoring file: %s", path
                    )
                    continue

                #
                # We should proceed with removing the file if we get here
                #

            elif base == self.__data_path and (args or all):
                # We're handling a file found in our custom data path
                result = valid_key_re.match(fname)
                key = (
                    None
                    if not result
                    else (
                        result["key"]
                        if self.__valid_key.fullmatch(result["key"])
                        else None
                    )
                )

                if validate and key is None:
                    # we're set to validate and a non-valid file was found
                    logger.debug(
                        "Persistent File cleanup ignoring file: %s", path
                    )
                    continue

                elif not all and (key is None or key not in args):
                    # no match found
                    logger.debug(
                        "Persistent File cleanup ignoring file: %s", path
                    )
                    continue

                #
                # We should proceed with removing the file if we get here
                #

            elif base == self.__temp_path and temp:
                #
                # This directory is a temporary path and nothing in here needs
                # to be further verified. Proceed with the removing of the file
                #
                pass

            else:
                # No match; move on
                logger.debug("Persistent File cleanup ignoring file: %s", path)
                continue

            try:
                os.unlink(path)
                logger.info("Removed persistent file: %s", ppath)

            except FileNotFoundError:
                # no worries; we were removing it anyway
                pass

            except OSError as e:
                # Permission error of some kind or disk problem...
                # There is nothing we can do at this point
                has_error = True
                cache_left = cache_left or base == self.__base_path
                logger.error("Failed to remove persistent file: %s", ppath)
                logger.debug("Persistent Storage Exception: %s", str(e))

        if cache_left:
            # The old cache is still on disk.  Keep ours empty and treat it
            # as wiped, so its keys are never read back in and our next
            # save replaces it.
            if self._cache is None:
                self._cache = {}

            self.__purged = True
            self.__dirty = True

        # Reset our reference variables
        self.__cache_size = None
        self.__cache_files.clear()

        return not has_error

    @property
    def cache_file(self) -> str:
        """Returns the full path to the namespace directory."""
        return os.path.join(
            self.__base_path,
            f"{self.__cache_key}{self.__extension}",
        )

    @property
    def path(self) -> Optional[str]:
        """Returns the full path to the namespace directory."""
        return self.__base_path

    @property
    def mode(self) -> PersistentStoreMode:
        """Returns the Persistent Storage mode."""
        return self.__mode

    @staticmethod
    def forget_inherited_changes() -> None:
        """Drop the unsaved changes a forked child copied from its parent.

        - The parent still has them and saves them itself.  If the child
          saved its copy too (such as when it exits), it could put back an
          older value over one the parent saved since.
        - The values stay readable in the child; only changes it makes from
          here on are saved by it.
        """
        for store in list(_AUTO_STORES):
            store.__changed.clear()
            store.__dirty = False
            store.__purged = False


if hasattr(os, "register_at_fork"):  # pragma: no branch
    # Windows has no fork(), so there is nothing to drop there
    os.register_at_fork(
        after_in_child=PersistentStore.forget_inherited_changes
    )
