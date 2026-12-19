"""CSS-like Domain-Specific Language (.wpatch) for URL-based site patches.

Grammar overview
----------------
Comments:
    /* block comments anywhere outside strings and regex literals */

Top-level constructs:
    @site <name> {
        match: /regex/[ims];          /* or match: "https://*.example.com/*"; (repeatable) */
        wait-delay: 2500ms;           /* optional recommended capture delay */
        skip-pure-formula: true;      /* optional pure-formula block filtering */
        transform: <builtin-name>;    /* optional built-in transform escape hatch */
    }

    <css-selector-list> {             /* implicitly phase: extract */
        dom: remove | unwrap;
        class-add: <cls1> [<cls2> ...];
        class-remove: <cls1> [<cls2> ...];
        attr-set: <name> "<value>";
        attr-remove: <name>;
        style-remove: <prop1> [<prop2> ...];
        extract: main | skip | block;
        inline: keep | unwrap;
    }

    @phase inject {
        <css-selector-list> { <dom-actions> }
    }

    @inject-css {
        /* raw CSS appended to #bilingual-reader-style */
    }
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import soupsieve
from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from .paths import PATCHES_DIR


class PatchSyntaxError(ValueError):
    """Raised when a .wpatch file contains invalid syntax, selectors, or options."""

    def __init__(self, message: str, source: str = "<wpatch>", line: int = 1, col: int = 1) -> None:
        self.source = source
        self.line = line
        self.col = col
        super().__init__(f"{source}:{line}:{col}: {message}")


@dataclass(frozen=True)
class DomAction:
    kind: str  # remove | unwrap | class_add | class_remove | attr_set | attr_remove | style_remove
    args: tuple[str, ...] = ()


@dataclass(frozen=True)
class DomRule:
    selector: str
    actions: tuple[DomAction, ...]
    phase: str = "extract"  # extract | inject
    line: int = 1


@dataclass(frozen=True)
class SitePatch:
    name: str
    source_path: str = "<memory>"
    url_patterns: tuple[re.Pattern[str], ...] = ()
    url_pattern_sources: tuple[str, ...] = ()
    wait_delay: int | None = None
    skip_pure_formula: bool = False
    transforms: tuple[str, ...] = ()
    dom_rules: tuple[DomRule, ...] = ()
    main_selectors: tuple[str, ...] = ()
    skip_block_selectors: tuple[str, ...] = ()
    extra_block_selectors: tuple[str, ...] = ()
    opaque_inline_selectors: tuple[str, ...] = ()
    unwrap_inline_selectors: tuple[str, ...] = ()
    inject_css: str = ""

    def matches(self, url: str) -> bool:
        if not url or not self.url_patterns:
            return False
        return any(pat.search(url) for pat in self.url_patterns)

    @property
    def content_selector(self) -> str | None:
        if not self.main_selectors:
            return None
        return ", ".join(self.main_selectors)


@dataclass
class ExtractPatchContext:
    """Aggregated directives from all SitePatches matched for an extraction run."""

    patches: list[SitePatch] = field(default_factory=list)
    content_selector: str | None = None
    skip_block_selectors: list[str] = field(default_factory=list)
    extra_block_selectors: list[str] = field(default_factory=list)
    opaque_inline_selectors: list[str] = field(default_factory=list)
    unwrap_inline_selectors: list[str] = field(default_factory=list)
    skip_pure_formula: bool = False
    stats: dict[str, dict[str, int]] = field(default_factory=dict)

    @property
    def patch_names(self) -> list[str]:
        return [p.name for p in self.patches]


# Optional escape-hatch registry for complex non-CSS transforms if ever needed.
BUILTIN_TRANSFORMS: dict[str, Callable[[BeautifulSoup, str], dict[str, int]]] = {}


def register_transform(name: str, fn: Callable[[BeautifulSoup, str], dict[str, int]]) -> None:
    """Register a named built-in DOM transform callable from `@site { transform: <name>; }`."""
    BUILTIN_TRANSFORMS[name] = fn


# ---------------------------------------------------------------------------
# Pure-formula / pure-symbol block detector
# ---------------------------------------------------------------------------

_PURE_FORMULA_SKIP_TAGS = {
    "math",
    "mjx-container",
    "svg",
    "img",
    "picture",
    "code",
    "pre",
    "script",
    "style",
    "noscript",
}

_PURE_FORMULA_SKIP_CLASSES = {
    "katex",
    "MathJax",
    "mjx-chtml",
    "mwe-math-element",
    "mwe-math-mathml-a11y",
    "mw-cite-backlink",
    "reference",
}

# Matches any natural-language word outside opaque math/code nodes:
# - 2+ consecutive Latin/European letters (catches English words like "is", "of", "Note",
#   while ignoring single-letter math variables like x, y, n, M, T, S, O(p(n)^2)), OR
# - any CJK / Kana / Hangul / Cyrillic / Arabic / Devanagari character.
_NATURAL_WORD_RE = re.compile(
    r"[A-Za-z\u00C0-\u024F]{2,}|"
    r"[\u3040-\u30FF\u3400-\u9FFF\uAC00-\uD7AF\u0400-\u04FF\u0600-\u06FF\u0900-\u097F]"
)


def extract_non_math_text(nodes: list[Any]) -> str:
    """Extract text from inline nodes while ignoring math, SVG, images, code, and citation chrome."""
    parts: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, Comment):
            return
        if isinstance(node, NavigableString):
            parts.append(str(node))
            return
        if not isinstance(node, Tag):
            return
        if node.name in _PURE_FORMULA_SKIP_TAGS:
            return
        classes = set(node.get("class") or [])
        if classes & _PURE_FORMULA_SKIP_CLASSES:
            return
        for child in node.children:
            walk(child)

    for n in nodes:
        walk(n)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def is_pure_formula_block(nodes: list[Any]) -> bool:
    """Return True if `nodes` contains no natural-language words outside math/code/symbols."""
    prose = extract_non_math_text(nodes)
    if not prose:
        return True
    return not bool(_NATURAL_WORD_RE.search(prose))


# ---------------------------------------------------------------------------
# .wpatch Recursive-Descent Parser
# ---------------------------------------------------------------------------

def _glob_to_regex(glob_pattern: str) -> re.Pattern[str]:
    """Convert a simple URL glob pattern (supporting `*` and `?`) to a compiled regex."""
    parts: list[str] = []
    for ch in glob_pattern:
        if ch == "*":
            parts.append(".*")
        elif ch == "?":
            parts.append(".")
        else:
            parts.append(re.escape(ch))
    return re.compile("^" + "".join(parts) + "$", re.IGNORECASE)


def _unquote(text: str, source: str, line: int, col: int) -> str:
    s = text.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in {'"', "'"}:
        quote = s[0]
        inner = s[1:-1]
        out: list[str] = []
        i = 0
        while i < len(inner):
            if inner[i] == "\\" and i + 1 < len(inner):
                nxt = inner[i + 1]
                escapes = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", quote: quote}
                out.append(escapes.get(nxt, nxt))
                i += 2
            else:
                out.append(inner[i])
                i += 1
        return "".join(out)
    raise PatchSyntaxError(f"Expected quoted string, got {text!r}", source, line, col)


def _parse_regex_literal(raw: str, source: str, line: int, col: int) -> re.Pattern[str]:
    s = raw.strip()
    if not s.startswith("/"):
        raise PatchSyntaxError(f"Expected /regex/ literal, got {raw!r}", source, line, col)
    in_class = False
    i = 1
    end_slash = -1
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s):
            i += 2
            continue
        if ch == "[" and not in_class:
            in_class = True
        elif ch == "]" and in_class:
            in_class = False
        elif ch == "/" and not in_class:
            end_slash = i
            break
        i += 1
    if end_slash == -1:
        raise PatchSyntaxError(f"Unterminated regex literal: {raw!r}", source, line, col)
    pattern = s[1:end_slash]
    flag_str = s[end_slash + 1 :].strip()
    flags = 0
    for fch in flag_str:
        if fch == "i":
            flags |= re.IGNORECASE
        elif fch == "m":
            flags |= re.MULTILINE
        elif fch == "s":
            flags |= re.DOTALL
        else:
            raise PatchSyntaxError(f"Unsupported regex flag {fch!r} in {raw!r}", source, line, col)
    try:
        return re.compile(pattern, flags)
    except re.error as exc:
        raise PatchSyntaxError(f"Invalid regex {raw!r}: {exc}", source, line, col) from exc


def _split_tokens(raw: str, source: str, line: int, col: int) -> list[str]:
    """Split whitespace-separated tokens while preserving quoted strings."""
    tokens: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        while i < n and raw[i].isspace():
            i += 1
        if i >= n:
            break
        if raw[i] in {'"', "'"}:
            q = raw[i]
            start = i
            i += 1
            while i < n:
                if raw[i] == "\\" and i + 1 < n:
                    i += 2
                    continue
                if raw[i] == q:
                    i += 1
                    break
                i += 1
            else:
                raise PatchSyntaxError("Unterminated string literal", source, line, col)
            tokens.append(raw[start:i])
        else:
            start = i
            while i < n and not raw[i].isspace():
                i += 1
            tokens.append(raw[start:i])
    return tokens


class _WpatchParser:
    def __init__(self, text: str, source: str = "<wpatch>") -> None:
        self.text = text
        self.n = len(text)
        self.pos = 0
        self.source = source

    def _line_col(self, pos: int | None = None) -> tuple[int, int]:
        p = self.pos if pos is None else pos
        line = self.text.count("\n", 0, p) + 1
        last_nl = self.text.rfind("\n", 0, p)
        col = p - last_nl
        return line, col

    def _error(self, message: str, pos: int | None = None) -> PatchSyntaxError:
        line, col = self._line_col(pos)
        return PatchSyntaxError(message, self.source, line, col)

    def _skip_ws_and_comments(self) -> None:
        while self.pos < self.n:
            ch = self.text[self.pos]
            if ch.isspace():
                self.pos += 1
            elif self.text.startswith("/*", self.pos):
                end = self.text.find("*/", self.pos + 2)
                if end == -1:
                    raise self._error("Unterminated /* comment")
                self.pos = end + 2
            else:
                break

    def _read_quoted_into(self, buf: list[str]) -> None:
        start = self.pos
        quote = self.text[self.pos]
        buf.append(quote)
        self.pos += 1
        while self.pos < self.n:
            ch = self.text[self.pos]
            buf.append(ch)
            self.pos += 1
            if ch == "\\" and self.pos < self.n:
                buf.append(self.text[self.pos])
                self.pos += 1
            elif ch == quote:
                return
        raise self._error("Unterminated string literal", start)

    def _read_regex_into(self, buf: list[str]) -> None:
        start = self.pos
        buf.append("/")
        self.pos += 1
        in_class = False
        while self.pos < self.n:
            ch = self.text[self.pos]
            buf.append(ch)
            self.pos += 1
            if ch == "\\" and self.pos < self.n:
                buf.append(self.text[self.pos])
                self.pos += 1
                continue
            if ch == "[" and not in_class:
                in_class = True
            elif ch == "]" and in_class:
                in_class = False
            elif ch == "/" and not in_class:
                while self.pos < self.n and self.text[self.pos].isalpha():
                    buf.append(self.text[self.pos])
                    self.pos += 1
                return
        raise self._error("Unterminated regex literal", start)

    def _read_until_open_brace(self) -> tuple[str, int]:
        start = self.pos
        buf: list[str] = []
        while self.pos < self.n:
            if self.text.startswith("/*", self.pos):
                end = self.text.find("*/", self.pos + 2)
                if end == -1:
                    raise self._error("Unterminated /* comment")
                buf.append(" ")
                self.pos = end + 2
                continue
            ch = self.text[self.pos]
            if ch in {'"', "'"}:
                self._read_quoted_into(buf)
                continue
            if ch == "{":
                self.pos += 1
                return re.sub(r"\s+", " ", "".join(buf)).strip(), start
            if ch == "}":
                raise self._error("Unexpected '}' while expecting rule selector or '{'")
            buf.append(ch)
            self.pos += 1
        raise self._error("Unexpected EOF while expecting '{'", start)

    def _read_balanced_raw_block(self) -> str:
        """Read raw CSS body after '{' up to its matching '}'."""
        start = self.pos
        depth = 1
        buf: list[str] = []
        while self.pos < self.n:
            if self.text.startswith("/*", self.pos):
                end = self.text.find("*/", self.pos + 2)
                if end == -1:
                    raise self._error("Unterminated /* comment inside @inject-css")
                buf.append(self.text[self.pos : end + 2])
                self.pos = end + 2
                continue
            ch = self.text[self.pos]
            if ch in {'"', "'"}:
                self._read_quoted_into(buf)
                continue
            if ch == "{":
                depth += 1
                buf.append(ch)
                self.pos += 1
                continue
            if ch == "}":
                depth -= 1
                self.pos += 1
                if depth == 0:
                    return textwrap.dedent("".join(buf)).strip()
                buf.append(ch)
                continue
            buf.append(ch)
            self.pos += 1
        raise self._error("Unterminated @inject-css block (missing '}')", start)

    def _parse_declarations_block(self) -> list[tuple[str, str, int]]:
        """Parse `key: value;` pairs after '{' until matching '}'."""
        decls: list[tuple[str, str, int]] = []
        while True:
            self._skip_ws_and_comments()
            if self.pos >= self.n:
                raise self._error("Unexpected EOF inside declaration block (missing '}')")
            if self.text[self.pos] == "}":
                self.pos += 1
                return decls
            if self.text[self.pos] == ";":
                self.pos += 1
                continue

            key_start = self.pos
            key_buf: list[str] = []
            while self.pos < self.n and self.text[self.pos] not in {":", ";", "}", "{"}:
                if self.text.startswith("/*", self.pos):
                    end = self.text.find("*/", self.pos + 2)
                    if end == -1:
                        raise self._error("Unterminated /* comment")
                    self.pos = end + 2
                    continue
                key_buf.append(self.text[self.pos])
                self.pos += 1
            if self.pos >= self.n or self.text[self.pos] != ":":
                raise self._error("Expected ':' in declaration", key_start)
            key = "".join(key_buf).strip().lower()
            if not key:
                raise self._error("Empty declaration key", key_start)
            self.pos += 1  # consume ':'

            self._skip_ws_and_comments()
            val_buf: list[str] = []
            while self.pos < self.n:
                if self.text.startswith("/*", self.pos):
                    end = self.text.find("*/", self.pos + 2)
                    if end == -1:
                        raise self._error("Unterminated /* comment")
                    val_buf.append(" ")
                    self.pos = end + 2
                    continue
                ch = self.text[self.pos]
                if ch in {'"', "'"}:
                    self._read_quoted_into(val_buf)
                    continue
                if ch == "/" and not "".join(val_buf).strip():
                    self._read_regex_into(val_buf)
                    continue
                if ch == ";":
                    self.pos += 1
                    break
                if ch == "}":
                    break
                val_buf.append(ch)
                self.pos += 1
            value = "".join(val_buf).strip()
            if not value:
                raise self._error(f"Empty value for declaration '{key}'", key_start)
            decls.append((key, value, key_start))

    def _validate_selector(self, selector: str, pos: int) -> None:
        if not selector:
            raise self._error("Empty CSS selector", pos)
        try:
            soupsieve.compile(selector)
        except Exception as exc:
            raise self._error(f"Invalid CSS selector {selector!r}: {exc}", pos) from exc

    def _parse_selector_rule(
        self,
        selector: str,
        sel_pos: int,
        phase: str,
        dom_rules: list[DomRule],
        main_selectors: list[str],
        skip_block_selectors: list[str],
        extra_block_selectors: list[str],
        opaque_inline_selectors: list[str],
        unwrap_inline_selectors: list[str],
    ) -> None:
        self._validate_selector(selector, sel_pos)
        decls = self._parse_declarations_block()
        actions: list[DomAction] = []

        for key, value, dpos in decls:
            line, col = self._line_col(dpos)
            if key == "dom":
                val = value.lower()
                if val not in {"remove", "unwrap"}:
                    raise self._error(f"Unsupported dom action {value!r} (expected remove | unwrap)", dpos)
                actions.append(DomAction(kind=val))
            elif key == "class-add":
                classes = _split_tokens(value, self.source, line, col)
                if not classes:
                    raise self._error("class-add requires at least one class name", dpos)
                actions.append(DomAction(kind="class_add", args=tuple(classes)))
            elif key == "class-remove":
                classes = _split_tokens(value, self.source, line, col)
                if not classes:
                    raise self._error("class-remove requires at least one class name", dpos)
                actions.append(DomAction(kind="class_remove", args=tuple(classes)))
            elif key == "attr-set":
                toks = _split_tokens(value, self.source, line, col)
                if len(toks) != 2:
                    raise self._error('attr-set expects: <attr-name> "<value>"', dpos)
                attr_name = toks[0]
                attr_val = _unquote(toks[1], self.source, line, col) if toks[1][0] in {'"', "'"} else toks[1]
                actions.append(DomAction(kind="attr_set", args=(attr_name, attr_val)))
            elif key == "attr-remove":
                attrs = _split_tokens(value, self.source, line, col)
                if not attrs:
                    raise self._error("attr-remove requires at least one attribute name", dpos)
                actions.append(DomAction(kind="attr_remove", args=tuple(attrs)))
            elif key == "style-remove":
                props = [p.lower() for p in _split_tokens(value, self.source, line, col)]
                if not props:
                    raise self._error("style-remove requires at least one CSS property name", dpos)
                actions.append(DomAction(kind="style_remove", args=tuple(props)))
            elif key == "extract":
                if phase != "extract":
                    raise self._error("'extract' directive is not valid inside @phase inject", dpos)
                val = value.lower()
                if val == "main":
                    main_selectors.append(selector)
                elif val == "skip":
                    skip_block_selectors.append(selector)
                elif val == "block":
                    extra_block_selectors.append(selector)
                else:
                    raise self._error(f"Unsupported extract directive {value!r} (expected main | skip | block)", dpos)
            elif key == "inline":
                if phase != "extract":
                    raise self._error("'inline' directive is not valid inside @phase inject", dpos)
                val = value.lower()
                if val == "keep":
                    opaque_inline_selectors.append(selector)
                elif val == "unwrap":
                    unwrap_inline_selectors.append(selector)
                else:
                    raise self._error(f"Unsupported inline directive {value!r} (expected keep | unwrap)", dpos)
            else:
                raise self._error(f"Unknown rule declaration '{key}'", dpos)

        if actions:
            line, _ = self._line_col(sel_pos)
            dom_rules.append(DomRule(selector=selector, actions=tuple(actions), phase=phase, line=line))

    def parse(self) -> SitePatch:
        site_name: str | None = None
        url_patterns: list[re.Pattern[str]] = []
        url_pattern_sources: list[str] = []
        wait_delay: int | None = None
        skip_pure_formula = False
        transforms: list[str] = []
        dom_rules: list[DomRule] = []
        main_selectors: list[str] = []
        skip_block_selectors: list[str] = []
        extra_block_selectors: list[str] = []
        opaque_inline_selectors: list[str] = []
        unwrap_inline_selectors: list[str] = []
        css_blocks: list[str] = []

        while True:
            self._skip_ws_and_comments()
            if self.pos >= self.n:
                break

            if self.text[self.pos] == "@":
                prelude, start = self._read_until_open_brace()
                parts = prelude.split()
                directive = parts[0].lower()
                if directive == "@site":
                    if len(parts) != 2:
                        raise self._error("@site requires a single site name (e.g. `@site wikipedia {`)", start)
                    if site_name is not None:
                        raise self._error("Duplicate @site block in single .wpatch file", start)
                    site_name = parts[1]
                    for key, value, dpos in self._parse_declarations_block():
                        line, col = self._line_col(dpos)
                        if key == "match":
                            if value.startswith("/"):
                                url_patterns.append(_parse_regex_literal(value, self.source, line, col))
                            else:
                                glob_str = _unquote(value, self.source, line, col)
                                url_patterns.append(_glob_to_regex(glob_str))
                            url_pattern_sources.append(value)
                        elif key == "wait-delay":
                            m = re.match(r"^(\d+)\s*(?:ms)?$", value, re.IGNORECASE)
                            if not m:
                                raise self._error(f"Invalid wait-delay value {value!r} (expected e.g. 2500ms)", dpos)
                            wait_delay = int(m.group(1))
                        elif key == "skip-pure-formula":
                            low = value.lower()
                            if low not in {"true", "false"}:
                                raise self._error("skip-pure-formula must be true or false", dpos)
                            skip_pure_formula = low == "true"
                        elif key == "transform":
                            tname = value.strip()
                            if tname not in BUILTIN_TRANSFORMS:
                                raise self._error(f"Unknown built-in transform {tname!r}", dpos)
                            transforms.append(tname)
                        else:
                            raise self._error(f"Unknown @site property '{key}'", dpos)
                elif directive == "@inject-css":
                    if len(parts) != 1:
                        raise self._error("@inject-css takes no arguments", start)
                    raw_css = self._read_balanced_raw_block()
                    if raw_css:
                        css_blocks.append(raw_css)
                elif directive == "@phase":
                    if len(parts) != 2 or parts[1].lower() not in {"extract", "inject"}:
                        raise self._error("@phase expects 'extract' or 'inject'", start)
                    phase_name = parts[1].lower()
                    while True:
                        self._skip_ws_and_comments()
                        if self.pos >= self.n:
                            raise self._error(f"Unterminated @phase {phase_name} block (missing '}}')", start)
                        if self.text[self.pos] == "}":
                            self.pos += 1
                            break
                        sel, sel_pos = self._read_until_open_brace()
                        self._parse_selector_rule(
                            sel,
                            sel_pos,
                            phase_name,
                            dom_rules,
                            main_selectors,
                            skip_block_selectors,
                            extra_block_selectors,
                            opaque_inline_selectors,
                            unwrap_inline_selectors,
                        )
                else:
                    raise self._error(f"Unknown @-rule '{directive}'", start)
            else:
                sel, sel_pos = self._read_until_open_brace()
                self._parse_selector_rule(
                    sel,
                    sel_pos,
                    "extract",
                    dom_rules,
                    main_selectors,
                    skip_block_selectors,
                    extra_block_selectors,
                    opaque_inline_selectors,
                    unwrap_inline_selectors,
                )

        if site_name is None:
            raise PatchSyntaxError("Missing required `@site <name> { ... }` header block", self.source, 1, 1)
        if not url_patterns:
            raise PatchSyntaxError(f"@site {site_name} must specify at least one `match:` rule", self.source, 1, 1)

        return SitePatch(
            name=site_name,
            source_path=self.source,
            url_patterns=tuple(url_patterns),
            url_pattern_sources=tuple(url_pattern_sources),
            wait_delay=wait_delay,
            skip_pure_formula=skip_pure_formula,
            transforms=tuple(transforms),
            dom_rules=tuple(dom_rules),
            main_selectors=tuple(main_selectors),
            skip_block_selectors=tuple(skip_block_selectors),
            extra_block_selectors=tuple(extra_block_selectors),
            opaque_inline_selectors=tuple(opaque_inline_selectors),
            unwrap_inline_selectors=tuple(unwrap_inline_selectors),
            inject_css="\n\n".join(css_blocks),
        )


def parse_wpatch(text: str, source: str = "<wpatch>") -> SitePatch:
    """Parse a `.wpatch` DSL string into a validated `SitePatch`."""
    return _WpatchParser(text, source=source).parse()


def load_wpatch_file(path: str | Path) -> SitePatch:
    """Read and parse a single `.wpatch` file."""
    p = Path(path).resolve()
    return parse_wpatch(p.read_text(encoding="utf-8"), source=str(p))


def load_patches(
    patches_dir: str | Path | None = None,
    extra_files: list[str] | tuple[str, ...] | None = None,
) -> list[SitePatch]:
    """Load all `.wpatch` files from `patches_dir` (default: repo `patches/`) plus any `extra_files`."""
    patches_by_name: dict[str, SitePatch] = {}
    target_dir = Path(patches_dir).resolve() if patches_dir is not None else PATCHES_DIR
    if target_dir.is_dir():
        for file_path in sorted(target_dir.glob("*.wpatch")):
            patch = load_wpatch_file(file_path)
            patches_by_name[patch.name] = patch
    for extra in extra_files or ():
        patch = load_wpatch_file(extra)
        patches_by_name[patch.name] = patch
    return list(patches_by_name.values())


def match_patches(
    url: str,
    patches: list[SitePatch] | None = None,
    *,
    patches_dir: str | Path | None = None,
    extra_files: list[str] | tuple[str, ...] | None = None,
) -> list[SitePatch]:
    """Return all loaded `SitePatch` objects matching `url`."""
    if not url:
        return []
    pool = patches if patches is not None else load_patches(patches_dir=patches_dir, extra_files=extra_files)
    return [p for p in pool if p.matches(url)]


# ---------------------------------------------------------------------------
# Runtime DOM & Pipeline Execution
# ---------------------------------------------------------------------------

def _strip_style_properties(style: str, props: tuple[str, ...]) -> str:
    prop_set = {p.lower() for p in props}
    kept: list[str] = []
    for chunk in style.split(";"):
        piece = chunk.strip()
        if not piece:
            continue
        if ":" in piece:
            prop_name = piece.split(":", 1)[0].strip().lower()
            if prop_name in prop_set:
                continue
        kept.append(piece)
    return "; ".join(kept)


def apply_dom_rules(
    soup: BeautifulSoup,
    rules: tuple[DomRule, ...] | list[DomRule],
    *,
    phase: str,
    skip_remove: bool = False,
) -> dict[str, int]:
    """Execute DOM rules for `phase` in deterministic top-to-bottom order."""
    counters: dict[str, int] = {}
    for rule in rules:
        if rule.phase != phase:
            continue
        matched = list(soup.select(rule.selector))
        for el in matched:
            if el.parent is None:
                continue  # Already removed/unwrapped by an earlier action in this rule
            for action in rule.actions:
                if action.kind == "remove":
                    if skip_remove:
                        continue
                    el.decompose()
                    counters["removed"] = counters.get("removed", 0) + 1
                    break
                elif action.kind == "unwrap":
                    el.unwrap()
                    counters["unwrapped"] = counters.get("unwrapped", 0) + 1
                    break
                elif action.kind == "class_add":
                    existing = list(el.get("class") or [])
                    changed = False
                    for cls in action.args:
                        if cls not in existing:
                            existing.append(cls)
                            changed = True
                    if changed:
                        el["class"] = existing
                        counters["class_added"] = counters.get("class_added", 0) + 1
                elif action.kind == "class_remove":
                    existing = list(el.get("class") or [])
                    filtered = [c for c in existing if c not in action.args]
                    if len(filtered) != len(existing):
                        if filtered:
                            el["class"] = filtered
                        elif el.has_attr("class"):
                            del el["class"]
                        counters["class_removed"] = counters.get("class_removed", 0) + 1
                elif action.kind == "attr_set":
                    attr_name, attr_val = action.args
                    el[attr_name] = attr_val
                    counters["attr_set"] = counters.get("attr_set", 0) + 1
                elif action.kind == "attr_remove":
                    for attr_name in action.args:
                        if el.has_attr(attr_name):
                            del el[attr_name]
                            counters["attr_removed"] = counters.get("attr_removed", 0) + 1
                elif action.kind == "style_remove":
                    if el.has_attr("style"):
                        cleaned = _strip_style_properties(str(el["style"]), action.args)
                        if cleaned != str(el["style"]):
                            if cleaned:
                                el["style"] = cleaned
                            else:
                                del el["style"]
                            counters["style_cleaned"] = counters.get("style_cleaned", 0) + 1
    return counters


def run_extract_patches(
    soup: BeautifulSoup,
    source_url: str,
    patches: list[SitePatch],
) -> ExtractPatchContext:
    """Apply extract-phase DOM rules & transforms and aggregate extraction directives."""
    ctx = ExtractPatchContext(patches=list(patches))
    main_sels: list[str] = []

    for patch in patches:
        p_stats = apply_dom_rules(soup, patch.dom_rules, phase="extract")
        for tname in patch.transforms:
            t_stats = BUILTIN_TRANSFORMS[tname](soup, source_url)
            for k, v in (t_stats or {}).items():
                p_stats[k] = p_stats.get(k, 0) + v
        if p_stats:
            ctx.stats[patch.name] = p_stats
        main_sels.extend(patch.main_selectors)
        ctx.skip_block_selectors.extend(patch.skip_block_selectors)
        ctx.extra_block_selectors.extend(patch.extra_block_selectors)
        ctx.opaque_inline_selectors.extend(patch.opaque_inline_selectors)
        ctx.unwrap_inline_selectors.extend(patch.unwrap_inline_selectors)
        if patch.skip_pure_formula:
            ctx.skip_pure_formula = True

    if main_sels:
        ctx.content_selector = ", ".join(main_sels)

    if patches:
        names = ", ".join(p.name for p in patches)
        print(f"[wpatch] Applied extract patch(es): {names} ({ctx.stats})", file=sys.stderr)
    return ctx


def run_inject_patches(
    soup: BeautifulSoup,
    source_url: str,
    patches: list[SitePatch],
    *,
    keep_popups: bool = False,
) -> tuple[str, dict[str, dict[str, int]]]:
    """Apply inject-phase DOM rules and collect extra CSS from matched patches."""
    stats: dict[str, dict[str, int]] = {}
    css_parts: list[str] = []
    for patch in patches:
        p_stats = apply_dom_rules(soup, patch.dom_rules, phase="inject", skip_remove=keep_popups)
        if p_stats:
            stats[patch.name] = p_stats
        if patch.inject_css.strip():
            css_parts.append(patch.inject_css.strip())
    if patches:
        names = ", ".join(p.name for p in patches)
        print(f"[wpatch] Applied inject patch(es): {names}", file=sys.stderr)
    return "\n\n".join(css_parts), stats


def cmd_patches(args: argparse.Namespace) -> None:
    """CLI subcommand: list/validate `.wpatch` files or test which patches match a URL."""
    patches = load_patches(
        patches_dir=getattr(args, "patches_dir", None),
        extra_files=getattr(args, "patch", None),
    )
    url = getattr(args, "url", None) or ""
    if url:
        patches = [p for p in patches if p.matches(url)]

    payload = {
        "url": url or None,
        "count": len(patches),
        "patches": [
            {
                "name": p.name,
                "source_path": p.source_path,
                "match": list(p.url_pattern_sources),
                "wait_delay": p.wait_delay,
                "skip_pure_formula": p.skip_pure_formula,
                "content_selector": p.content_selector,
                "dom_rule_count": len(p.dom_rules),
                "skip_block_selectors": len(p.skip_block_selectors),
                "extra_block_selectors": len(p.extra_block_selectors),
                "opaque_inline_selectors": len(p.opaque_inline_selectors),
                "unwrap_inline_selectors": len(p.unwrap_inline_selectors),
                "has_inject_css": bool(p.inject_css.strip()),
            }
            for p in patches
        ],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
