from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import pytest
from adalflow.utils.cache import CachedEngine, _MAX_CACHE_ENTRIES


def test_vulnerable_diskcache_distribution_is_absent():
    with pytest.raises(PackageNotFoundError):
        version("diskcache")


def test_response_cache_stays_in_memory(tmp_path: Path):
    cache_path = tmp_path / "cache" / "model.db"
    cache = CachedEngine(cache_path)

    for index in range(_MAX_CACHE_ENTRIES):
        cache._save_cache(str(index), {"index": index})
    assert cache._check_cache("0") == {"index": 0}

    cache._save_cache("new", {"index": _MAX_CACHE_ENTRIES})
    assert cache._check_cache("0") == {"index": 0}
    assert cache._check_cache("1") is None
    assert len(cache.cache) == _MAX_CACHE_ENTRIES
    assert not cache_path.parent.exists()

    restored = CachedEngine.__new__(CachedEngine)
    restored.__setstate__(cache.__getstate__())
    assert restored._check_cache("0") is None
    assert restored.cache_path == cache_path


def test_existing_cache_file_is_ignored(tmp_path: Path):
    cache_path = tmp_path / "cache.db"
    legacy_data = b"old cache data"
    cache_path.write_bytes(legacy_data)

    cache = CachedEngine(cache_path)
    assert cache._check_cache("previous") is None
    cache._save_cache("new", {"response": "in memory"})
    assert cache._check_cache("new") == {"response": "in memory"}
    assert cache_path.read_bytes() == legacy_data
