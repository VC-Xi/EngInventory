from __future__ import annotations

from typing import Any, List, Optional

#hash table
class HashTable:
    def __init__(self, capacity: int = 16) -> None:
        if capacity <= 0:
            raise ValueError("Capacity must be a positive integer.")
        self.capacity: int = capacity
        self.buckets: List[List[List[Any]]] = [[] for _ in range(capacity)]
        self.size: int = 0

    def _validate(self, key: str) -> str:
        if not isinstance(key, str) or not key.strip():
            raise ValueError("Key must be a non-empty string.")
        return key.strip()

    def _hash(self, key: str, cap: int) -> int:
        h = 0
        for ch in key:
            h = (h * 31 + ord(ch)) % cap
        return h

    def _resize(self) -> None:
        old_buckets = self.buckets
        self.capacity *= 2
        self.buckets = [[] for _ in range(self.capacity)]
        for bucket in old_buckets:
            for k, v in bucket:
                self.buckets[self._hash(k, self.capacity)].append([k, v])

    def insert(self, key: str, value: Any) -> None:
        k = self._validate(key)
        bucket = self.buckets[self._hash(k, self.capacity)]
        for pair in bucket:
            if pair[0] == k:
                pair[1] = value
                return
        bucket.append([k, value])
        self.size += 1
        if self.size / self.capacity > 0.75:
            self._resize()

    def get(self, key: str, default: Any = None) -> Any:
        k = self._validate(key)
        for item_key, val in self.buckets[self._hash(k, self.capacity)]:
            if item_key == k:
                return val
        return default

    def delete(self, key: str) -> bool:
        k = self._validate(key)
        bucket = self.buckets[self._hash(k, self.capacity)]
        for i, (item_key, _) in enumerate(bucket):
            if item_key == k:
                bucket.pop(i)
                self.size -= 1
                return True
        raise KeyError(f"Key not found: '{k}'")

    def contains(self, key: str) -> bool:
        k = self._validate(key)
        return any(item_key == k for item_key, _ in self.buckets[self._hash(k, self.capacity)])

    def clear(self) -> None:
        self.buckets = [[] for _ in range(self.capacity)]
        self.size = 0

    def __len__(self) -> int:
        return self.size

    def __contains__(self, key: str) -> bool:
        return self.contains(key)

    def __getitem__(self, key: str) -> Any:
        k = self._validate(key)
        for item_key, val in self.buckets[self._hash(k, self.capacity)]:
            if item_key == k:
                return val
        raise KeyError(f"Key not found: '{k}'")