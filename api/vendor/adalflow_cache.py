"""AdalFlow 1.1.4 cache API with a bounded, process-local response cache."""

from collections import OrderedDict
import hashlib
from pathlib import Path
from threading import RLock
from typing import Any, Union


_MAX_CACHE_ENTRIES = 128


def hash_text(text: str):
    return hashlib.sha256(f"{text}".encode()).hexdigest()


def hash_text_sha1(text: str):
    return hashlib.sha1(text.encode()).hexdigest()


def direct(text: str):
    return text


class CachedEngine:
    def __init__(self, cache_path: Union[str, Path]):
        super().__init__()
        # Retain the path for AdalFlow's Generator API, without opening it.
        self.cache_path = Path(cache_path)
        self._init_cache()

    def _init_cache(self):
        self.cache: OrderedDict[str, Any] = OrderedDict()
        self._cache_lock = RLock()

    def _check_cache(self, prompt: str):
        hash_key = hash_text(prompt)
        with self._cache_lock:
            response = self.cache.get(hash_key)
            if hash_key in self.cache:
                self.cache.move_to_end(hash_key)
            return response

    def _save_cache(self, prompt: str, response: Any):
        hash_key = hash_text(prompt)
        with self._cache_lock:
            self.cache[hash_key] = response
            self.cache.move_to_end(hash_key)
            if len(self.cache) > _MAX_CACHE_ENTRIES:
                self.cache.popitem(last=False)

    def __getstate__(self):
        state = self.__dict__.copy()
        del state["cache"]
        del state["_cache_lock"]
        return state

    def __setstate__(self, state):
        self.__dict__.update(state)
        self._init_cache()
