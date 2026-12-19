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
from collections.abc import Iterator
import contextlib
import errno
import logging
import os
from os.path import expanduser
import platform
import re
import shutil
import tempfile
from typing import IO, Optional

from ..logger import logger

# What fsync() raises on a file system that can't do it (such as some network
# shares).  Saving goes on without it there.
UNSUPPORTED_SYNC_ERRORS = frozenset(
    {errno.EINVAL, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS}
)

# The folders a non-strict atomic_write() could not put on disk, warned about
# once each.  A full set starts over rather than growing without end.
UNSYNCED_FOLDERS: "set[str]" = set()
MAX_UNSYNCED_FOLDERS = 1024

# Pre-Escape content since we reference it so much
ESCAPED_PATH_SEPARATOR = re.escape("\\/")
ESCAPED_WIN_PATH_SEPARATOR = re.escape("\\")
ESCAPED_NUX_PATH_SEPARATOR = re.escape("/")

TIDY_WIN_PATH_RE = re.compile(
    rf"(^[{ESCAPED_WIN_PATH_SEPARATOR}]{{2}}|[^{ESCAPED_WIN_PATH_SEPARATOR}\s][{ESCAPED_WIN_PATH_SEPARATOR}]|[\s][{ESCAPED_WIN_PATH_SEPARATOR}]{{2}}])([{ESCAPED_WIN_PATH_SEPARATOR}]+)",
)
TIDY_WIN_TRIM_RE = re.compile(
    rf"^(.+[^:][^{ESCAPED_WIN_PATH_SEPARATOR}])[\s{ESCAPED_WIN_PATH_SEPARATOR}]*$",
)

TIDY_NUX_PATH_RE = re.compile(
    rf"([{ESCAPED_NUX_PATH_SEPARATOR}])([{ESCAPED_NUX_PATH_SEPARATOR}]+)",
)

# A simple path decoder we can re-use which looks after
# ensuring our file info is expanded correctly when provided
# a path.
__PATH_DECODER = (
    os.path.expandvars
    if platform.system() == "Windows"
    else os.path.expanduser
)


def path_decode(path):
    """Returns the fully decoded path based on the operating system."""
    return os.path.abspath(__PATH_DECODER(path))


def tidy_path(path):
    """Take a filename and or directory and attempts to tidy it up by removing
    trailing slashes and correcting any formatting issues.

    For example: ////absolute//path// becomes:
        /absolute/path
    """
    # Windows
    path = TIDY_WIN_PATH_RE.sub("\\1", path.strip())
    # Linux
    path = TIDY_NUX_PATH_RE.sub("\\1", path)

    # Windows Based (final) Trim
    path = expanduser(TIDY_WIN_TRIM_RE.sub("\\1", path))
    return path


def dir_size(path, max_depth=3, missing_okay=True, _depth=0, _errors=None):
    """Scans a provided path an returns it's size (in bytes) of path
    provided."""

    if _errors is None:
        _errors = set()

    if _depth > max_depth:
        _errors.add(path)
        return (0, _errors)

    total = 0
    try:
        with os.scandir(path) as it:
            for entry in it:
                try:
                    if entry.is_file(follow_symlinks=False):
                        total += entry.stat(follow_symlinks=False).st_size

                    elif entry.is_dir(follow_symlinks=False):
                        (totals, _) = dir_size(
                            entry.path,
                            max_depth=max_depth,
                            _depth=_depth + 1,
                            _errors=_errors,
                        )
                        total += totals

                except FileNotFoundError:
                    # no worries; Nothing to do
                    continue

                except OSError as e:
                    # Permission error of some kind or disk problem...
                    # There is nothing we can do at this point
                    _errors.add(entry.path)
                    logger.warning(
                        "dir_size detetcted inaccessible path: %s",
                        os.fsdecode(entry.path),
                    )
                    logger.debug(f"dir_size Exception: {e!s}")
                    continue

    except FileNotFoundError:
        if not missing_okay:
            # Conditional error situation
            _errors.add(path)

    except OSError as e:
        # Permission error of some kind or disk problem...
        # There is nothing we can do at this point
        _errors.add(path)
        logger.warning(
            "dir_size detetcted inaccessible path: %s", os.fsdecode(path)
        )
        logger.debug(f"dir_size Exception: {e!s}")

    return (total, _errors)


def sync_file(fd: int) -> None:
    """Make sure what was written to an open file is on disk.

    - Skipped on a file system that can't do it, such as some network
      shares.  A real write error still raises ``OSError``.
    """
    try:
        os.fsync(fd)

    except OSError as e:
        if e.errno not in UNSUPPORTED_SYNC_ERRORS:
            raise


def sync_folder(path: str) -> None:
    """Make sure files just placed in a folder stay there after a crash.

    - Skipped on Windows, which can't open a folder like a file.
    - Skipped on a file system that can't sync a folder, such as some
      network shares.
    - Any other error, such as a folder that can't be opened, raises
      ``OSError`` so a caller never takes an unsaved change as saved.
    """
    if platform.system() == "Windows":
        # Windows can't open a folder to sync it
        return

    # Open the folder read-only so it can be synced
    fd = os.open(path, os.O_RDONLY)
    try:
        # Quietly skips file systems that can't sync; real errors still raise
        sync_file(fd)

    finally:
        os.close(fd)


@contextlib.contextmanager
def atomic_write(
    path: str,
    mode: str = "wb",
    temp_dir: Optional[str] = None,
    backup: Optional[str] = None,
    encoding: Optional[str] = None,
    strict: bool = True,
) -> Iterator[IO]:
    """Write a file so readers only ever see its old or its new content.

    - Yields a temporary file to write to, made in ``temp_dir`` (the folder
      of ``path`` when not given; it must be on the same disk).
    - When the block ends, the file is put on disk and then swapped into
      place in one step, so a crash never leaves half a file behind.
    - ``backup``: where to keep the file being replaced, if there is one.
    - An error raised before the swap leaves ``path`` as it was.  The
      temporary file is removed and the error is passed on.
    - An error putting the folder on disk after the swap is passed on
      too, but then ``path`` already holds the new content.  It may not
      survive a crash, so treat it as not saved.
    - ``strict``: set it to False when a caller must not report a save
      that readers already see as failed.  The folder error is then
      logged (a warning once per folder) and the save counts.
    """
    # A bare file name means the current folder
    folder = os.path.dirname(path) or os.curdir

    # The temporary name never ends in the suffix of a file that is read
    fd, temp = tempfile.mkstemp(
        prefix=os.path.basename(path), dir=temp_dir or folder
    )
    try:
        with os.fdopen(fd, mode, encoding=encoding) as f:
            yield f

            # Put the content on disk before it replaces the old one
            f.flush()
            sync_file(f.fileno())

        if backup:
            # Keep the file being replaced.  A hard link keeps it without
            # ever taking it away from ``path``.
            with contextlib.suppress(FileNotFoundError):
                os.unlink(backup)

            try:
                os.link(path, backup)

            except FileNotFoundError:
                # A new file; there is nothing to keep
                pass

            except OSError:
                # Such as a file system without hard links
                shutil.copy2(path, backup)

        # Swap it into place in one step
        os.replace(temp, path)

    except BaseException:
        # Leave nothing behind
        with contextlib.suppress(OSError):
            os.unlink(temp)

        raise

    try:
        # Put the swap itself on disk too
        sync_folder(folder)

    except OSError as e:
        if strict:
            raise

        # Saved and seen by readers; it only may not survive a crash
        quiet = folder in UNSYNCED_FOLDERS
        if len(UNSYNCED_FOLDERS) >= MAX_UNSYNCED_FOLDERS:
            # Start over rather than grow without end
            UNSYNCED_FOLDERS.clear()

        UNSYNCED_FOLDERS.add(folder)
        logger.log(
            logging.DEBUG if quiet else logging.WARNING,
            "Saved %s, but its folder could not be put on disk: %s",
            path,
            str(e),
        )


def bytes_to_str(value):
    """Covert an integer (in bytes) into it's string representation with
    acompanied unit value (such as B, KB, MB, GB, TB, etc)"""
    unit = "B"
    try:
        value = float(value)

    except (ValueError, TypeError):
        return None

    if value >= 1024.0:
        value = value / 1024.0
        unit = "KB"
        if value >= 1024.0:
            value = value / 1024.0
            unit = "MB"
            if value >= 1024.0:
                value = value / 1024.0
                unit = "GB"
                if value >= 1024.0:
                    value = value / 1024.0
                    unit = "TB"

    return f"{round(value, 2):.2f}{unit}"
