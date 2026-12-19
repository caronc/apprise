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
from datetime import datetime
import errno
import gzip
import json

# Disable logging for a cleaner testing output
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from unittest import mock

import pytest

from apprise import persistent_store
from apprise.persistent_store import (
    CacheObject,
    PersistentStore,
    PersistentStoreMode,
)
from apprise.utils import flock

logging.disable(logging.CRITICAL)

# The repository root, so a child process imports this copy of Apprise
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Counts up under the lock from a separate process
COUNTER_SCRIPT = """
import sys
from apprise import persistent_store
from apprise.persistent_store import (
    CacheObject,
    PersistentStore,
    PersistentStoreMode,
)

path, rounds = sys.argv[1], int(sys.argv[2])
store = PersistentStore(
    namespace="shared", path=path, mode=PersistentStoreMode.AUTO
)
for _ in range(rounds):
    with store.lock() as held:
        assert held
        store.set("count", store.get("count", 0) + 1)
"""

# System file locks are needed to stand in for another process
needs_fcntl = pytest.mark.skipif(
    flock.fcntl is None, reason="Requires fcntl file locks"
)


def make_store(tmpdir, mode=PersistentStoreMode.AUTO, namespace="shared"):
    """Return a store in ``tmpdir`` for the shared test namespace."""
    return PersistentStore(namespace=namespace, path=str(tmpdir), mode=mode)


def lock_path(store):
    """Return the lock file of ``store``."""
    return os.path.join(store.path, ".lock")


def hold_elsewhere(path):
    """Lock ``path`` through a file of its own, like another process."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    flock.fcntl.flock(fd, flock.fcntl.LOCK_EX)
    return fd


def test_saves_keep_keys_other_stores_saved(tmpdir):
    """A save keeps keys another store saved after this one loaded."""
    first = make_store(tmpdir)
    second = make_store(tmpdir)

    # Both load the (empty) namespace before either one saves
    assert first.get("a") is None
    assert second.get("b") is None

    # Each saves its own key from its older copy
    assert first.set("a", 1)
    assert second.set("b", 2)
    assert first.flush()
    assert second.flush()

    # Neither save removed the other's key
    reloaded = make_store(tmpdir)
    assert reloaded.get("a") == 1
    assert reloaded.get("b") == 2

    # The saving store now sees the other store's key as well
    assert second.get("a") == 1


def test_saves_respect_keys_other_stores_removed(tmpdir):
    """A key another store removed is not brought back by a later save."""
    seed = make_store(tmpdir, mode=PersistentStoreMode.FLUSH)
    assert seed.set("gone", "x")

    first = make_store(tmpdir)
    second = make_store(tmpdir)
    assert first.get("gone") == "x"
    assert second.get("gone") == "x"

    # One store removes it; the other saves an unrelated change
    first.clear("gone")
    assert first.flush()
    assert second.set("kept", "y")
    assert second.flush()

    reloaded = make_store(tmpdir)
    assert reloaded.get("gone") is None
    assert reloaded.get("kept") == "y"


def test_clear_removes_keys_other_stores_saved(tmpdir):
    """clear() with no keys also removes keys saved by another store."""
    first = make_store(tmpdir)
    assert first.get("a") is None

    # Another store saves a key this one never saw
    second = make_store(tmpdir)
    assert second.set("b", 2)
    assert second.flush()

    # Clearing everything still removes it
    assert first.set("a", 1)
    first.clear()
    assert first.flush()
    assert not os.path.isfile(first.cache_file)

    # A key set after clear() survives the save that follows
    first.clear()
    assert first.set("c", 3)
    assert first.flush()
    assert make_store(tmpdir).keys() == {"c"}


def test_clear_on_an_empty_store_removes_keys_other_stores_saved(tmpdir):
    """clear() removes saved keys even when this store holds none."""
    first = make_store(tmpdir)
    assert first.get("a") is None

    # Another store saves a key after this one loaded nothing
    second = make_store(tmpdir)
    assert second.set("b", 2)
    assert second.flush()

    # Clearing an empty store still removes it from disk
    first.clear()
    assert first.flush()
    assert make_store(tmpdir).get("b") is None


def test_memory_only_values_survive_a_save(tmpdir):
    """Values kept in memory only stay in memory through a save."""
    first = make_store(tmpdir)
    assert first.set("temp", "x", persistent=False)

    # Another store saves meanwhile
    second = make_store(tmpdir)
    assert second.set("b", 2)
    assert second.flush()

    # Our save combines both but never writes the memory-only value
    assert first.set("a", 1)
    assert first.flush()
    assert first.get("temp") == "x"
    assert first.get("b") == 2
    assert make_store(tmpdir).get("temp") is None

    # Turning a saved key into a memory-only one removes it from disk
    assert first.set("a", 5, persistent=False)
    assert first.flush()
    assert first.get("a") == 5
    assert make_store(tmpdir).get("a") is None


def test_save_replaces_unreadable_disk_copy(tmpdir):
    """A save writes its own copy when the disk copy can't be read."""
    store = make_store(tmpdir)
    assert store.set("a", 1)
    assert store.flush()

    # Damage the saved copy after it was loaded
    with open(store.cache_file, "wb") as f:
        f.write(b"not gzip")

    assert store.set("b", 2)
    assert store.flush()

    reloaded = make_store(tmpdir)
    assert reloaded.get("a") == 1
    assert reloaded.get("b") == 2


def test_lock_reads_values_other_stores_saved(tmpdir):
    """lock() starts from the newest values on disk."""
    first = make_store(tmpdir)
    second = make_store(tmpdir)
    assert first.get("count") is None

    # The other store saves after this one loaded
    assert second.set("count", 5)
    assert second.flush()

    # This store's own unsaved change is kept as well
    assert first.set("mine", "x")
    with first.lock() as held:
        assert held is True
        assert first.get("count") == 5
        assert first.get("mine") == "x"


def test_lock_on_an_unloaded_store_loads_it(tmpdir):
    """lock() on a store that has not read the disk yet loads it."""
    seed = make_store(tmpdir, mode=PersistentStoreMode.FLUSH)
    assert seed.set("count", 3)

    store = make_store(tmpdir)
    with store.lock():
        assert store.get("count") == 3


def test_lock_keeps_a_counter_between_stores(tmpdir):
    """Stores taking turns under lock() never lose an update."""
    stores = [make_store(tmpdir) for _ in range(3)]

    for _ in range(5):
        for store in stores:
            with store.lock():
                store.set("count", store.get("count", 0) + 1)

    assert make_store(tmpdir).get("count") == 15


def test_lock_saves_on_exit_after_an_error(tmpdir):
    """Changes made under lock() are saved even when the block raises."""
    store = make_store(tmpdir)
    with pytest.raises(ValueError), store.lock():
        store.set("count", 1)
        raise ValueError()

    assert make_store(tmpdir).get("count") == 1

    # The lock was let go, so it can be taken again straight away
    with store.lock(timeout=0) as held:
        assert held is True


def test_lock_nested_saves_once_on_the_way_out(tmpdir):
    """A nested lock() leaves saving to the outermost one."""
    store = make_store(tmpdir)
    with store.lock() as outer:
        with store.lock() as inner:
            assert outer is True
            assert inner is True
            store.set("count", 1)

        # Still inside the outer block; nothing is saved yet
        assert not os.path.isfile(store.cache_file)

    assert make_store(tmpdir).get("count") == 1


def test_lock_lets_threads_take_turns(tmpdir):
    """Threads, each with a store of its own, never lose an update."""

    def count_up():
        store = make_store(tmpdir)
        for _ in range(20):
            with store.lock():
                store.set("count", store.get("count", 0) + 1)

    threads = [threading.Thread(target=count_up) for _ in range(6)]
    for thread in threads:
        thread.start()

    for thread in threads:
        thread.join()

    assert make_store(tmpdir).get("count") == 120


def test_memory_store_lock_lets_threads_take_turns():
    """A memory store shared by threads never loses an update."""
    store = PersistentStore(namespace="memory")
    assert store.mode == PersistentStoreMode.MEMORY

    def count_up():
        for _ in range(50):
            with store.lock() as held:
                assert held is True
                store.set("count", store.get("count", 0) + 1)

    threads = [threading.Thread(target=count_up) for _ in range(4)]
    for thread in threads:
        thread.start()

    for thread in threads:
        thread.join()

    assert store.get("count") == 200


def test_lock_keeps_a_counter_between_processes(tmpdir):
    """Separate processes counting under lock() never lose an update."""
    env = dict(os.environ)
    env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")

    # Four processes add 25 each, all at once
    procs = [
        subprocess.Popen(
            [sys.executable, "-c", COUNTER_SCRIPT, str(tmpdir), "25"],
            env=env,
        )
        for _ in range(4)
    ]
    for proc in procs:
        assert proc.wait(timeout=120) == 0

    assert make_store(tmpdir).get("count") == 100


@needs_fcntl
def test_lock_gives_up_on_a_busy_process_lock(tmpdir):
    """A lock another process holds past the timeout is skipped."""
    store = make_store(tmpdir)
    with store.lock():
        store.set("count", 1)

    # Another process holds the lock file
    fd = hold_elsewhere(lock_path(store))
    try:
        # The block still runs and saves; it just reports no lock
        with store.lock(timeout=0.05) as held:
            assert held is False
            store.set("count", 2)

        # A plain save waits too, then writes anyway
        with mock.patch.object(PersistentStore, "lock_timeout", 0.05):
            assert store.set("count", 3)
            assert store.flush()

    finally:
        os.close(fd)

    assert make_store(tmpdir).get("count") == 3


def test_lock_gives_up_on_a_busy_thread(tmpdir):
    """A lock another thread holds past the timeout is skipped."""
    store = make_store(tmpdir)
    entered = threading.Event()
    leave = threading.Event()

    def hold():
        with make_store(tmpdir).lock():
            entered.set()
            leave.wait(10)

    holder = threading.Thread(target=hold)
    holder.start()
    try:
        assert entered.wait(10)

        # lock() runs the block without the lock
        with store.lock(timeout=0.05) as held:
            assert held is False
            store.set("count", 1)

        # So does a plain save
        with mock.patch.object(PersistentStore, "lock_timeout", 0.05):
            assert store.set("count", 2)
            assert store.flush()

    finally:
        leave.set()
        holder.join()

    assert make_store(tmpdir).get("count") == 2


@needs_fcntl
def test_lock_works_where_file_locks_are_not_supported(tmpdir):
    """Storage that refuses file locks is still used, but not as held."""
    store = make_store(tmpdir)
    with (
        mock.patch.object(
            flock.fcntl,
            "flock",
            side_effect=OSError(errno.ENOLCK, "No locks available"),
        ),
        store.lock() as held,
    ):
        # Other processes are not held off
        assert held is False
        store.set("count", 1)

    assert make_store(tmpdir).get("count") == 1


def test_lock_works_when_lock_file_cannot_open(tmpdir):
    """A lock file that can't be opened leaves the store usable."""
    store = make_store(tmpdir)

    # A folder sits where the lock file belongs
    os.mkdir(lock_path(store))
    with store.lock() as held:
        assert held is False
        store.set("count", 1)

    assert make_store(tmpdir).get("count") == 1


def test_lock_waits_only_once_for_a_busy_thread(tmpdir):
    """The save on the way out does not wait a second full timeout."""
    store = make_store(tmpdir)
    entered = threading.Event()
    leave = threading.Event()

    def hold():
        with make_store(tmpdir).lock():
            entered.set()
            leave.wait(10)

    holder = threading.Thread(target=hold)
    holder.start()
    try:
        assert entered.wait(10)
        started = time.monotonic()
        with store.lock(timeout=1.0) as held:
            assert held is False
            store.set("count", 1)

        # One wait of about a second, not two
        assert time.monotonic() - started < 1.8

    finally:
        leave.set()
        holder.join()

    assert make_store(tmpdir).get("count") == 1


def test_disk_prune_removes_an_idle_lock_file(tmpdir):
    """Pruning an expired namespace removes its idle lock file too."""
    store = make_store(tmpdir)
    with store.lock():
        store.set("count", 1)

    assert os.path.isfile(lock_path(store))
    namespace = store.path
    del store

    # Everything is expired, so the whole namespace goes
    PersistentStore.disk_prune(path=str(tmpdir), expires=0, action=True)
    assert not os.path.exists(namespace)

    # A preview leaves the lock file alone
    store = make_store(tmpdir)
    with store.lock():
        store.set("count", 1)

    PersistentStore.disk_prune(path=str(tmpdir), expires=0, action=False)
    assert os.path.isfile(lock_path(store))


def test_disk_prune_skips_a_namespace_in_use(tmpdir):
    """A namespace being used right now keeps all of its files."""
    store = make_store(tmpdir)
    with store.lock():
        store.set("count", 1)

    # Held by this thread right now
    with store.lock():
        result = PersistentStore.disk_prune(
            path=str(tmpdir), expires=0, action=True
        )
        assert result == {"shared": []}
        assert os.path.isfile(store.cache_file)
        assert os.path.isfile(lock_path(store))

    # Held by another thread
    entered = threading.Event()
    leave = threading.Event()

    def hold():
        with make_store(tmpdir).lock():
            entered.set()
            leave.wait(10)

    holder = threading.Thread(target=hold)
    holder.start()
    try:
        assert entered.wait(10)
        result = PersistentStore.disk_prune(
            path=str(tmpdir), expires=0, action=True
        )
        assert result == {"shared": []}
        assert os.path.isfile(store.cache_file)

    finally:
        leave.set()
        holder.join()

    assert make_store(tmpdir).get("count") == 1

    # Other content beside the lock file keeps it in place
    os.mkdir(os.path.join(store.path, "other"))
    PersistentStore.disk_prune(path=str(tmpdir), expires=0, action=True)
    assert not os.path.isfile(store.cache_file)
    assert os.path.isfile(lock_path(store))


@needs_fcntl
def test_disk_prune_skips_a_namespace_another_process_holds(tmpdir):
    """A namespace another process holds keeps all of its files."""
    store = make_store(tmpdir)
    with store.lock():
        store.set("count", 1)

    fd = hold_elsewhere(lock_path(store))
    try:
        PersistentStore.disk_prune(path=str(tmpdir), expires=0, action=True)
        assert os.path.isfile(store.cache_file)
        assert os.path.isfile(lock_path(store))

    finally:
        os.close(fd)

    # Free again, so the next prune removes it
    PersistentStore.disk_prune(path=str(tmpdir), expires=0, action=True)
    assert not os.path.exists(store.path)


def test_disk_prune_works_where_file_locks_are_not_supported(tmpdir):
    """Pruning carries on without a lock where locks are not supported."""
    store = make_store(tmpdir)
    with store.lock():
        store.set("count", 1)

    with (
        mock.patch.object(flock, "fcntl", None),
        mock.patch.object(flock, "msvcrt", None),
    ):
        PersistentStore.disk_prune(path=str(tmpdir), expires=0, action=True)

    assert not os.path.exists(store.path)


def test_disk_prune_leaves_an_unreadable_namespace_folder(tmpdir):
    """An unreadable namespace folder keeps its lock file."""
    with mock.patch("os.listdir", side_effect=OSError()):
        assert (
            PersistentStore._PersistentStore__remove_idle_lock(str(tmpdir))
            is False
        )


def test_read_disk_reports_content_it_cannot_use(tmpdir):
    """Content on disk that isn't a cache map is treated as unreadable."""
    store = make_store(tmpdir)
    assert store.set("a", 1)
    assert store.flush()

    # A list where a map of entries belongs
    with gzip.open(store.cache_file, "wb") as f:
        f.write(b"[1, 2]")

    assert store._PersistentStore__read_disk() is None

    # An entry that fails its checksum is skipped; the rest is kept
    with gzip.open(store.cache_file, "wb") as f:
        f.write(b'{"bad": {"v": 1, "x": null, "c": "int", "!": "wrong"}}')

    assert store._PersistentStore__read_disk() == {}


def aside_path(store):
    """Return where ``store`` sets its damaged cache file aside."""
    return os.path.join(
        store.path,
        PersistentStore.temp_dir,
        os.path.basename(store.cache_file) + ".damaged",
    )


# Cache content that can't be used: JSON nested deeper than Python can read,
# and a file that is not compressed at all
DAMAGED_CACHES = (
    pytest.param(
        gzip.compress(b"[" * 100000 + b"]" * 100000), id="deeply-nested"
    ),
    pytest.param(b"not compressed", id="not-gzip"),
)


@pytest.mark.parametrize("damaged", DAMAGED_CACHES)
def test_a_damaged_cache_is_set_aside_when_loaded(tmpdir, damaged):
    """A cache that can't be read is moved aside; the store starts empty."""
    store = make_store(tmpdir)
    assert store.set("a", 1)
    assert store.flush()

    with open(store.cache_file, "wb") as f:
        f.write(damaged)

    store = make_store(tmpdir)
    assert store.get("a") is None

    # Kept for someone to look at, out of the way of the next save
    assert not os.path.exists(store.cache_file)
    with open(aside_path(store), "rb") as f:
        assert f.read() == damaged

    # The store carries on as normal
    assert store.set("b", 2)
    assert store.flush()
    assert make_store(tmpdir).get("b") == 2


@pytest.mark.parametrize("damaged", DAMAGED_CACHES)
def test_a_damaged_cache_is_set_aside_when_saving(tmpdir, damaged):
    """A save that finds the cache damaged moves it aside and writes anew."""
    store = make_store(tmpdir)
    assert store.set("a", 1)
    assert store.flush()

    # Damaged by something else after this store loaded it
    with open(store.cache_file, "wb") as f:
        f.write(damaged)

    assert store.set("b", 2)
    assert store.flush()

    with open(aside_path(store), "rb") as f:
        assert f.read() == damaged

    # Our own copy was saved in its place
    fresh = make_store(tmpdir)
    assert fresh.get("a") == 1
    assert fresh.get("b") == 2


def test_a_damaged_cache_that_cannot_be_set_aside_is_kept(tmpdir):
    """When the damaged cache can't be moved, nothing is loaded or lost."""
    store = make_store(tmpdir)
    assert store.set("a", 1)
    assert store.flush()

    with open(store.cache_file, "wb") as f:
        f.write(b"not compressed")

    store = make_store(tmpdir)
    with mock.patch("os.replace", side_effect=OSError(errno.EACCES, "no")):
        assert "a" not in store

    with open(store.cache_file, "rb") as f:
        assert f.read() == b"not compressed"


def test_a_cache_that_cannot_be_read_right_now_is_left_alone(tmpdir):
    """A read error that is not damage leaves the file where it is."""
    store = make_store(tmpdir)
    assert store.set("a", 1)
    assert store.flush()

    with mock.patch("gzip.open", side_effect=PermissionError()):
        assert store._PersistentStore__read_disk() is None

    assert os.path.exists(store.cache_file)
    assert not os.path.exists(aside_path(store))


def test_damaged_copies_are_pruned_with_temporary_files(tmpdir):
    """disk_prune() clears a damaged copy once it is old enough."""
    store = make_store(tmpdir)
    assert store.set("a", 1)
    assert store.flush()

    with open(store.cache_file, "wb") as f:
        f.write(b"not compressed")

    store = make_store(tmpdir)
    assert store.get("a") is None
    assert os.path.exists(aside_path(store))

    # Make it old
    os.utime(aside_path(store), (0, 0))
    PersistentStore.disk_prune(path=str(tmpdir), expires=60, action=True)
    assert not os.path.exists(aside_path(store))


def test_saves_put_the_cache_on_disk_and_keep_a_backup(tmpdir):
    """A save is synced to disk and the copy it replaces is kept."""
    store = make_store(tmpdir)
    assert store.set("a", 1)
    assert store.flush()

    with mock.patch("os.fsync", wraps=os.fsync) as fsync:
        assert store.set("a", 2)
        assert store.flush()

    # The new copy and the folder holding it
    assert fsync.call_count == 2

    # The copy it replaced is the backup
    backup = store.cache_file[: -len(".psdata")] + "._psbak"
    with gzip.open(backup, "rb") as f:
        assert b'"a"' in f.read()

    assert make_store(tmpdir).get("a") == 2

    # Nothing is left in the temporary folder
    assert os.listdir(os.path.join(store.path, PersistentStore.temp_dir)) == []


def test_saves_make_a_removed_temporary_folder_again(tmpdir):
    """A save after the temporary folder was removed still works."""
    store = make_store(tmpdir)
    assert store.set("a", 1)
    assert store.flush()

    shutil.rmtree(os.path.join(store.path, PersistentStore.temp_dir))

    assert store.set("a", 2)
    assert store.flush()
    assert store.write(b"data", key="file") is True
    assert make_store(tmpdir).get("a") == 2


def test_content_too_large_leaves_nothing_behind(tmpdir):
    """Content over the size limit is refused before anything is written."""
    store = make_store(tmpdir)
    with mock.patch.object(PersistentStore, "max_file_size", 16):
        assert store.write(os.urandom(64), compress=False) is False

    assert os.listdir(os.path.join(store.path, PersistentStore.temp_dir)) == []
    assert store.read() is None


@pytest.mark.parametrize("expiry", [float("nan"), 10**30, -(10**30)])
def test_an_entry_with_an_unusable_expiry_is_dropped(tmpdir, expiry):
    """Only the entry with a bad expiry is lost; the rest still loads."""
    store = make_store(tmpdir)
    assert store.set("good", 1)
    assert store.flush()

    # Add an entry whose expiry is not a usable time
    with gzip.open(store.cache_file, "rb") as f:
        content = json.loads(f.read())

    content["bad"] = dict(content["good"], x=expiry)
    with gzip.open(store.cache_file, "wb") as f:
        f.write(json.dumps(content).encode())

    # A first load and a later merge both keep the good entry
    reloaded = make_store(tmpdir)
    assert reloaded.get("good") == 1
    assert reloaded.get("bad") is None
    assert set(store._PersistentStore__read_disk()) == {"good"}


def test_delete_forgets_removals_waiting_to_be_saved(tmpdir):
    """A deleted cache never removes what another store saves afterwards."""
    first = make_store(tmpdir)
    assert first.set("k", 1)
    assert first.flush()

    # The last key is removed, then the whole cache deleted
    first.clear("k")
    assert first.delete(cache=True)

    # Another store saves the same key again
    second = make_store(tmpdir)
    assert second.set("k", 2)
    assert second.flush()

    # Our later save has nothing left to remove
    assert first.flush()
    assert make_store(tmpdir).get("k") == 2


def test_an_empty_save_leaves_the_store_clean(tmpdir):
    """Saving an empty cache leaves nothing waiting to be saved."""
    store = make_store(tmpdir)
    assert store.set("a", 1)
    assert store.flush()

    store.clear()
    assert store.flush()
    assert store._PersistentStore__dirty is False
    assert not os.path.isfile(store.cache_file)


def test_an_oversized_cache_is_never_read_in(tmpdir):
    """A cache that unpacks past the size limit is set aside unread."""
    store = make_store(tmpdir)
    assert store.set("a", "x" * 100)
    assert store.flush()

    with mock.patch.object(PersistentStore, "max_file_size", 64):
        # Too large to read on a first load, so it starts empty
        reloaded = make_store(tmpdir)
        assert reloaded.get("a") is None

    # Merging refuses it as well
    assert store.set("b", "y" * 100)
    assert store.flush()
    with mock.patch.object(PersistentStore, "max_file_size", 64):
        assert store._PersistentStore__read_disk() is None


def test_an_oversized_cache_is_never_saved(tmpdir):
    """A cache past the size limit is refused rather than written."""
    store = make_store(tmpdir)
    with mock.patch.object(PersistentStore, "max_file_size", 64):
        assert store.set("a", "x" * 100)
        assert store.flush() is False

    assert not os.path.isfile(store.cache_file)

    # Without a limit, any size is saved
    with mock.patch.object(PersistentStore, "max_file_size", 0):
        assert store.flush() is True
        assert make_store(tmpdir).get("a") == "x" * 100


def test_a_save_the_disk_could_not_keep_is_reported(tmpdir):
    """A save whose folder could not reach the disk is a failed save."""
    store = make_store(tmpdir)
    assert store.set("a", 1)
    with mock.patch(
        "apprise.utils.disk.sync_folder",
        side_effect=OSError(errno.EIO, "I/O"),
    ):
        assert store.flush() is False


def test_damaged_cache_entries_never_log_their_content():
    """A damaged entry is reported without the secret it may hold."""
    secret = "SECRET-123"
    text = CacheObject(secret).json()
    stamp = CacheObject(datetime.now()).json()
    blob = CacheObject(b"data").json()

    damaged = (
        # A missing field
        {"v": secret},
        # An expiry that is not a usable time
        dict(text, x=float("nan")),
        # A checksum that does not match
        dict(text, **{"!": "wrong"}),
        # A date that can't be read back
        dict(stamp, v=secret),
        # Bytes that can't be read back
        dict(blob, v=secret + "x"),
    )

    with (
        mock.patch.object(persistent_store.logger, "trace") as trace,
        mock.patch.object(persistent_store.logger, "debug") as debug,
    ):
        for content in damaged:
            assert CacheObject.instantiate(content) is None

    logged = str(trace.call_args_list) + str(debug.call_args_list)
    assert trace.called
    assert debug.called
    assert secret not in logged


def make_outside(tmpdir):
    """Return an old temporary file in a folder outside the storage path."""
    outside = os.path.join(str(tmpdir), "outside")
    os.makedirs(os.path.join(outside, "tmp"))
    victim = os.path.join(outside, "tmp", "keep.txt")
    with open(victim, "w") as f:
        f.write("keep")

    # Old enough for any prune to remove
    os.utime(victim, (0, 0))
    return outside, victim


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="Requires symlinks")
def test_disk_prune_never_follows_a_linked_namespace(tmpdir):
    """A link in place of a namespace, or of its folders, is left alone."""
    root = os.path.join(str(tmpdir), "store")
    outside, victim = make_outside(tmpdir)

    # A whole namespace that is a link
    os.makedirs(root)
    os.symlink(outside, os.path.join(root, "linked"))
    assert PersistentStore.disk_scan(root) == []
    PersistentStore.disk_prune(path=root, expires=0, action=True)
    assert os.path.isfile(victim)

    # A real namespace whose temporary folder is a link
    store = make_store(root, namespace="real")
    assert store.set("a", 1)
    assert store.flush()
    temp = os.path.join(store.path, PersistentStore.temp_dir)
    os.rmdir(temp)
    os.symlink(os.path.join(outside, "tmp"), temp)

    result = PersistentStore.disk_prune(path=root, expires=0, action=True)
    assert result == {"real": []}
    assert os.path.isfile(victim)
    assert os.path.isfile(store.cache_file)


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="Requires symlinks")
def test_disk_prune_notices_a_namespace_swapped_for_a_link(tmpdir):
    """A namespace replaced by a link while being pruned is left alone."""
    root = os.path.join(str(tmpdir), "store")
    outside, victim = make_outside(tmpdir)
    store = make_store(root)
    assert store.set("a", 1)
    assert store.flush()

    real_glob = persistent_store.glob.glob

    def swap(pattern, **kwargs):
        """Swap the namespace for a link before its temporary files."""
        found = real_glob(pattern, **kwargs)
        if os.path.basename(os.path.dirname(pattern)) == "var":
            os.rename(store.path, store.path + ".real")
            os.symlink(outside, store.path)

        return found

    with mock.patch.object(persistent_store.glob, "glob", side_effect=swap):
        PersistentStore.disk_prune(path=root, expires=0, action=True)

    assert os.path.isfile(victim)
    assert not os.path.exists(os.path.join(outside, ".lock"))


def test_disk_prune_skips_a_namespace_being_written(tmpdir):
    """A prune that runs mid-write never removes the file being written."""
    store = make_store(tmpdir)
    assert store.write(b"old", key="data") is True

    real_write = persistent_store.atomic_write

    @contextlib.contextmanager
    def prune_midway(*args, **kwargs):
        """Prune everything while the new content is being swapped in."""
        with real_write(*args, **kwargs) as f:
            yield f

        PersistentStore.disk_prune(path=str(tmpdir), expires=0, action=True)

    with mock.patch.object(
        persistent_store, "atomic_write", side_effect=prune_midway
    ):
        assert store.write(b"new", key="data") is True

    assert store.read(key="data") == b"new"
