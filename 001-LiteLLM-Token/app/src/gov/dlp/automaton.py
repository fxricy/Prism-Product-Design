"""Aho-Corasick 关键词自动机（一次扫描命中全部关键词，无外部依赖）。"""

from __future__ import annotations

from collections import deque


class AhoCorasick:
    def __init__(self) -> None:
        self._goto: list[dict[str, int]] = [{}]
        self._fail: list[int] = [0]
        self._out: list[list[tuple[int, str]]] = [[]]
        self._built = False

    def add(self, word: str, payload: tuple[int, str]) -> None:
        if not word:
            return
        state = 0
        for char in word:
            nxt = self._goto[state].get(char)
            if nxt is None:
                self._goto.append({})
                self._fail.append(0)
                self._out.append([])
                nxt = len(self._goto) - 1
                self._goto[state][char] = nxt
            state = nxt
        self._out[state].append(payload)
        self._built = False

    def build(self) -> None:
        queue: deque[int] = deque()
        for child in self._goto[0].values():
            self._fail[child] = 0
            queue.append(child)
        while queue:
            state = queue.popleft()
            for char, child in self._goto[state].items():
                queue.append(child)
                fail = self._fail[state]
                while fail and char not in self._goto[fail]:
                    fail = self._fail[fail]
                target = self._goto[fail].get(char, 0)
                if target == child:
                    target = 0
                self._fail[child] = target
                self._out[child].extend(self._out[target])
        self._built = True

    def iter_matches(self, text: str) -> list[tuple[int, int, tuple[int, str]]]:
        """返回 (start, end, payload) 列表。"""
        if not self._built:
            self.build()
        hits: list[tuple[int, int, tuple[int, str]]] = []
        state = 0
        for index, char in enumerate(text):
            while state and char not in self._goto[state]:
                state = self._fail[state]
            state = self._goto[state].get(char, 0)
            if self._out[state]:
                for payload in self._out[state]:
                    word = payload[1]
                    hits.append((index - len(word) + 1, index + 1, payload))
        return hits

    def __len__(self) -> int:
        return len(self._goto)
