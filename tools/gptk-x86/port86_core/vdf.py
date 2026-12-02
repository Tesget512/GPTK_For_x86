from __future__ import annotations

from typing import Dict, List, Tuple


class VDFError(ValueError):
    """Raised when a Valve KeyValues document is malformed."""


Token = Tuple[str, str]


def _tokens(text: str) -> List[Token]:
    result: List[Token] = []
    i = 0
    length = len(text)
    while i < length:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "/" and i + 1 < length and text[i + 1] == "/":
            j = text.find("\n", i + 2)
            i = length if j < 0 else j + 1
            continue
        if ch in "{}":
            result.append((ch, ch))
            i += 1
            continue
        if ch == '"':
            i += 1
            value: List[str] = []
            while i < length:
                ch = text[i]
                if ch == '"':
                    i += 1
                    result.append(("string", "".join(value)))
                    break
                if ch == "\\":
                    if i + 1 >= length:
                        raise VDFError("unterminated escape")
                    nxt = text[i + 1]
                    escapes = {
                        "n": "\n",
                        "r": "\r",
                        "t": "\t",
                        '"': '"',
                        "\\": "\\",
                    }
                    value.append(escapes.get(nxt, nxt))
                    i += 2
                    continue
                value.append(ch)
                i += 1
            else:
                raise VDFError("unterminated quoted string")
            continue
        start = i
        while i < length and not text[i].isspace() and text[i] not in '{}"':
            i += 1
        if start == i:
            raise VDFError(f"unexpected character at offset {i}")
        result.append(("string", text[start:i]))
    return result


class _Parser:
    def __init__(self, tokens: List[Token]) -> None:
        self.tokens = tokens
        self.index = 0

    def _peek(self) -> Token | None:
        return self.tokens[self.index] if self.index < len(self.tokens) else None

    def _take(self, expected: str | None = None) -> Token:
        token = self._peek()
        if token is None:
            raise VDFError("unexpected end of document")
        if expected is not None and token[0] != expected:
            raise VDFError(f"expected {expected}, got {token[0]}")
        self.index += 1
        return token

    def parse_root(self) -> Dict[str, object]:
        key = self._take("string")[1]
        value = self._parse_value()
        if self._peek() is not None:
            raise VDFError("trailing tokens after root value")
        return {key: value}

    def _parse_value(self) -> object:
        token = self._peek()
        if token is None:
            raise VDFError("missing value")
        if token[0] == "{":
            self.index += 1
            values: Dict[str, object] = {}
            while True:
                nxt = self._peek()
                if nxt is None:
                    raise VDFError("unbalanced object")
                if nxt[0] == "}":
                    self.index += 1
                    return values
                key = self._take("string")[1]
                values[key] = self._parse_value()
        if token[0] == "}":
            raise VDFError("unexpected closing brace")
        return self._take("string")[1]


def parse_vdf(text: str) -> Dict[str, object]:
    if not isinstance(text, str) or not text.strip():
        raise VDFError("empty VDF document")
    return _Parser(_tokens(text)).parse_root()
