from __future__ import annotations

from typing import Any, List, Optional, Tuple

# trie
class TrieNode:
    def __init__(self) -> None:
        self.children: List[List[Any]] = []  # sorted [char, TrieNode] pairs
        self.is_end: bool = False
        self.display_name: Optional[str] = None
        self.item_ids: List[str] = []


class Trie:
    def __init__(self) -> None:
        self.root: TrieNode = TrieNode()
        self.word_count: int = 0

    def _validate(self, text: str, label: str = "Word") -> str:
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{label} must be a non-empty string.")
        return text.strip()

    def _get_or_add_child(self, node: TrieNode, char: str) -> TrieNode:
        for i, (ch, child) in enumerate(node.children):
            if ch == char:
                return child
            if ch > char:
                new_node = TrieNode()
                node.children.insert(i, [char, new_node])
                return new_node
        new_node = TrieNode()
        node.children.append([char, new_node])
        return new_node

    def _find_child(self, node: TrieNode, char: str) -> Optional[TrieNode]:
        for ch, child in node.children:
            if ch == char:
                return child
        return None

    def insert(self, word: str, item_id: Optional[str] = None) -> None:
        display = self._validate(word, "Equipment name")
        curr = self.root
        for ch in display.lower():
            curr = self._get_or_add_child(curr, ch)

        if not curr.is_end:
            curr.is_end = True
            self.word_count += 1
        curr.display_name = display

        if item_id is not None:
            clean_id = self._validate(item_id, "Item ID")
            if clean_id not in curr.item_ids:
                curr.item_ids.append(clean_id)

    def _collect(
        self,
        node: TrieNode,
        results: List[Tuple[str, List[str]]],
        limit: Optional[int],
    ) -> None:
        if limit is not None and len(results) >= limit:
            return
        if node.is_end and node.display_name is not None:
            results.append((node.display_name, list(node.item_ids)))
        for _, child in node.children:
            if limit is not None and len(results) >= limit:
                return
            self._collect(child, results, limit)

    def search_prefix(self, prefix: str, limit: Optional[int] = None) -> List[str]:
        return [name for name, _ in self.search_prefix_with_ids(prefix, limit=limit)]

    def search_prefix_with_ids(
        self,
        prefix: str,
        limit: Optional[int] = None,
    ) -> List[Tuple[str, List[str]]]:
        if not isinstance(prefix, str):
            raise ValueError("Prefix must be a string.")
        if limit is not None and limit <= 0:
            raise ValueError("Limit must be a positive integer.")

        curr: Optional[TrieNode] = self.root
        for ch in prefix.strip().lower():
            curr = self._find_child(curr, ch)  # type: ignore[arg-type]
            if curr is None:
                return []

        results: List[Tuple[str, List[str]]] = []
        self._collect(curr, results, limit)  # type: ignore[arg-type]
        return results

    def _remove_helper(
        self,
        node: TrieNode,
        word: str,
        depth: int,
        item_id: Optional[str],
    ) -> bool:
        if depth == len(word):
            if not node.is_end:
                raise KeyError(f"Word not found: '{word}'")
            if item_id is not None:
                if item_id not in node.item_ids:
                    raise KeyError(f"Item ID '{item_id}' not found for '{word}'")
                node.item_ids.remove(item_id)
                if node.item_ids:
                    return False
            node.is_end = False
            node.display_name = None
            node.item_ids = []
            self.word_count -= 1
            return len(node.children) == 0

        ch = word[depth]
        for i, (child_ch, child) in enumerate(node.children):
            if child_ch == ch:
                if self._remove_helper(child, word, depth + 1, item_id):
                    node.children.pop(i)
                return (not node.is_end) and (len(node.children) == 0)
        raise KeyError(f"Word not found: '{word}'")

    def remove(self, word: str, item_id: Optional[str] = None) -> bool:
        clean_word = self._validate(word, "Equipment name")
        clean_id = self._validate(item_id, "Item ID") if item_id is not None else None
        self._remove_helper(self.root, clean_word.lower(), 0, clean_id)
        return True

    def contains(self, word: str) -> bool:
        clean_word = self._validate(word, "Equipment name")
        curr: Optional[TrieNode] = self.root
        for ch in clean_word.lower():
            curr = self._find_child(curr, ch)
            if curr is None:
                return False
        return bool(curr and curr.is_end)

    def clear(self) -> None:
        self.root = TrieNode()
        self.word_count = 0

    def __len__(self) -> int:
        return self.word_count

    def __contains__(self, word: str) -> bool:
        return self.contains(word)