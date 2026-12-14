"""Decode and inspect the React Server Components (RSC) "flight" data that the
new PDDIKTI website embeds in every server-rendered page.

The site is a Next.js App Router application. Each page streams a flight payload
inside ``self.__next_f.push([1, "..."])`` script tags. The payload contains the
rendered React tree and, importantly for us, the raw props used by the client
components (tables, tabs, teaching groups, ...). Parsing that payload is much
more reliable than trying to scrape the final markup.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, Iterator, List, Optional

_PUSH_RE = re.compile(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)')
_ROW_RE = re.compile(r"^([0-9a-f]+):(.*)$", re.S)
_JSON_START = ("[", "{", '"')


def decode_flight(html: str) -> str:
    """Concatenate every ``self.__next_f.push([1, ...])`` chunk in *html*."""
    parts: List[str] = []
    for match in _PUSH_RE.finditer(html):
        try:
            parts.append(json.loads('"' + match.group(1) + '"'))
        except ValueError:
            continue
    return "".join(parts)


def parse_rows(flight: str) -> Dict[str, Any]:
    """Split the flight stream into ``id -> value`` rows.

    Values are usually JSON, but the protocol also has ``T`` (text) rows and
    opaque rows (``I[...]``, ``o...``, ``:HL[...]``) which are skipped. Later
    rows wins, which mirrors how the client applies streamed patches.
    """
    rows: Dict[str, Any] = {}
    for line in flight.splitlines():
        match = _ROW_RE.match(line)
        if not match:
            continue
        key, raw = match.group(1), match.group(2)
        if not raw:
            continue
        if raw.startswith("T"):
            # Text row: T<hex-length>,<text>
            comma = raw.find(",")
            if comma >= 0:
                rows[key] = raw[comma + 1 :]
            continue
        if not raw.startswith(_JSON_START):
            continue
        try:
            rows[key] = json.loads(raw)
        except ValueError:
            continue
    return rows


def _element_tag(node: Any) -> Optional[str]:
    if isinstance(node, list) and len(node) >= 3 and node[0] == "$":
        return node[1] if isinstance(node[1], str) else None
    return None


def _element_props(node: Any) -> Dict[str, Any]:
    if isinstance(node, list) and len(node) >= 4 and isinstance(node[3], dict):
        return node[3]
    return {}


def _children(node: Any) -> Any:
    return _element_props(node).get("children")


def text_of(node: Any, *, skip_tooltips: bool = True) -> str:
    """Best-effort visible text of a React element tree node."""
    if node is None or node is False or node is True:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, (int, float)):
        return str(node)
    if isinstance(node, list):
        if node and node[0] == "$":
            tag = _element_tag(node)
            props = _element_props(node)
            if skip_tooltips and (
                props.get("role") == "tooltip"
                or "pointer-events-none" in str(props.get("className", ""))
            ):
                return ""
            if tag in ("script", "style"):
                return ""
            return text_of(props.get("children"), skip_tooltips=skip_tooltips)
        return "".join(text_of(item, skip_tooltips=skip_tooltips) for item in node)
    if isinstance(node, dict):
        return text_of(node.get("children"), skip_tooltips=skip_tooltips)
    return ""


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def iter_elements(node: Any) -> Iterator[Any]:
    """Yield every React element contained in *node*."""
    if isinstance(node, list):
        if node and node[0] == "$":
            yield node
            props = _element_props(node)
            for value in props.values():
                yield from iter_elements(value)
        else:
            for item in node:
                yield from iter_elements(item)
    elif isinstance(node, dict):
        for value in node.values():
            yield from iter_elements(value)


def find_href(node: Any) -> Optional[str]:
    """Return the first ``href`` prop found in *node*."""
    for element in iter_elements(node):
        href = _element_props(element).get("href")
        if isinstance(href, str) and href:
            return href
    return None


def _direct_p_children(children: Any) -> List[Any]:
    """Return the directly nested ``p`` elements in a children value."""
    if not isinstance(children, list):
        return []
    result = []
    for child in children:
        if _element_tag(child) == "p":
            result.append(child)
        elif isinstance(child, list) and child and child[0] == "$" and _element_tag(child) is None:
            result.extend(_direct_p_children(_children(child)))
    return result


def _walk_children_lists(node: Any) -> Iterator[List[Any]]:
    """Yield every direct ``children`` list in the tree."""
    if isinstance(node, list):
        if node and node[0] == "$":
            children = _children(node)
            if isinstance(children, list):
                yield children
            for value in _element_props(node).values():
                yield from _walk_children_lists(value)
        else:
            yield node
            for item in node:
                yield from _walk_children_lists(item)
    elif isinstance(node, dict):
        for value in node.values():
            yield from _walk_children_lists(value)


class FlightPage:
    """A server-rendered page plus helpers to query its flight payload."""

    def __init__(self, html: str, endpoint: str = "") -> None:
        self.html = html
        self.endpoint = endpoint
        self.flight = decode_flight(html)
        self.rows = parse_rows(self.flight)

    # -- payload access -----------------------------------------------------
    def has(self, needle: str) -> bool:
        return needle in self.flight

    def json_after(self, marker: str) -> Any:
        """Find *marker* in the flight string and JSON-decode the value after it."""
        index = self.flight.find(marker)
        if index < 0:
            return None
        raw = self.flight[index + len(marker) :].lstrip()
        try:
            value, _ = json.JSONDecoder().raw_decode(raw)
            return value
        except ValueError:
            return None

    def find_props(self, key: str, value: Any = None) -> List[Dict[str, Any]]:
        """Collect every props dict in the flight that contains *key*."""
        result: List[Dict[str, Any]] = []

        def visit(node: Any) -> None:
            if isinstance(node, dict):
                if key in node and (value is None or node.get(key) == value):
                    result.append(node)
                for child in node.values():
                    visit(child)
            elif isinstance(node, list):
                if node and node[0] == "$" and len(node) >= 4 and isinstance(node[3], dict):
                    props = node[3]
                    if key in props and (value is None or props.get(key) == value):
                        result.append(props)
                    for child in props.values():
                        visit(child)
                else:
                    for child in node:
                        visit(child)

        for row in self.rows.values():
            visit(row)
        return result

    def find_dicts_with(self, *keys: str) -> List[Dict[str, Any]]:
        result: List[Dict[str, Any]] = []

        def visit(node: Any) -> None:
            if isinstance(node, dict):
                if all(key in node for key in keys):
                    result.append(node)
                for child in node.values():
                    visit(child)
            elif isinstance(node, list):
                for child in node:
                    visit(child)

        for row in self.rows.values():
            visit(row)
        return result

    def elements(self) -> Iterator[Any]:
        for row in self.rows.values():
            yield from iter_elements(row)

    def text(self) -> str:
        """All visible text in the payload, normalised into one string."""
        chunks: List[str] = []
        for row in self.rows.values():
            chunks.append(text_of(row))
        return _normalise(" ".join(chunks))

    # -- diagnostics --------------------------------------------------------
    def is_not_found(self) -> bool:
        title = re.search(r"<title>(.*?)</title>", self.html, re.I | re.S)
        return bool(title and "404" in title.group(1))

    def looks_like_skeleton(self) -> bool:
        return (
            'data-slot="skeleton"' in self.flight
            or 'aria-label="Memuat data' in self.flight
            or "Memuat data" in self.flight
        )

    # -- structured extraction ---------------------------------------------
    def label_values(self) -> Dict[str, str]:
        """Extract adjacent ``<p>label</p><element>value</element>`` pairs."""
        result: Dict[str, str] = {}

        def value_text(value_node: Any) -> str:
            if isinstance(value_node, str) and value_node.startswith("$L"):
                resolved = self.rows.get(value_node[2:])
                if resolved is not None:
                    return _normalise(text_of(resolved))
            return _normalise(text_of(value_node))

        def visit_children(children: Any) -> None:
            if not isinstance(children, list):
                return
            for index, child in enumerate(children):
                if _element_tag(child) != "p":
                    continue
                label = _normalise(text_of(child))
                if not label or len(label) > 80 or index + 1 >= len(children):
                    continue
                value = value_text(children[index + 1])
                if value and label not in result:
                    result[label] = value

        for row in self.rows.values():
            for children in _walk_children_lists(row):
                visit_children(children)
        return result

    def section_text(self, heading: str) -> str:
        """Return the text of the sibling following a heading element."""
        # Locate the heading in every container and use the next sibling
        # element's text.
        def visit(node: Any) -> Optional[str]:
            if isinstance(node, list):
                if node and node[0] == "$":
                    children = _children(node)
                    if isinstance(children, list):
                        for index, child in enumerate(children):
                            if _normalise(text_of(child)) == heading and index + 1 < len(children):
                                sibling = _normalise(text_of(children[index + 1]))
                                if sibling:
                                    return sibling
                    for value in _element_props(node).values():
                        found = visit(value)
                        if found:
                            return found
                else:
                    for child in node:
                        found = visit(child)
                        if found:
                            return found
            elif isinstance(node, dict):
                for value in node.values():
                    found = visit(value)
                    if found:
                        return found
            return None

        for row in self.rows.values():
            found = visit(row)
            if found:
                return found
        return ""

    def tables(self) -> List[Dict[str, Any]]:
        """Extract every ``<table>`` as ``{caption, headers, rows}``."""
        tables: List[Dict[str, Any]] = []
        seen: set = set()
        for element in self.elements():
            if _element_tag(element) != "table":
                continue
            caption = ""
            headers: List[str] = []
            rows: List[List[str]] = []
            for descendant in iter_elements(element):
                tag = _element_tag(descendant)
                props = _element_props(descendant)
                if tag == "caption":
                    caption = _normalise(text_of(descendant))
                elif tag == "th":
                    headers.append(_normalise(text_of(descendant)))
                elif tag == "tr":
                    cells = [
                        _normalise(text_of(child))
                        for child in (props.get("children") or [])
                        if _element_tag(child) == "td"
                    ]
                    if cells:
                        rows.append(cells)
            signature = (caption, tuple(headers), tuple(tuple(row) for row in rows))
            if signature in seen:
                continue
            seen.add(signature)
            if not caption and not headers and not rows:
                continue
            tables.append({"caption": caption, "headers": headers, "rows": rows})
        return tables

    def table_by_caption(self, needle: str) -> Optional[Dict[str, Any]]:
        for table in self.tables():
            if needle.lower() in table["caption"].lower():
                return table
        return None

    def table_by_headers(self, headers: Iterable[str]) -> Optional[Dict[str, Any]]:
        wanted = [header.lower() for header in headers]
        for table in self.tables():
            present = [header.lower() for header in table["headers"]]
            if all(header in present for header in wanted):
                return table
        return None

    def images_with_src(self, needle: str) -> List[Dict[str, str]]:
        result = []
        for element in self.elements():
            props = _element_props(element)
            src = props.get("src")
            if isinstance(src, str) and needle in src:
                result.append({"src": src, "alt": _normalise(str(props.get("alt", "")))})
        # Deduplicate by src while keeping order.
        seen: set = set()
        unique = []
        for item in result:
            if item["src"] in seen:
                continue
            seen.add(item["src"])
            unique.append(item)
        return unique

    def visible_texts(self, node: Any) -> List[str]:
        """Return the visible text nodes of *node* in document order."""
        result: List[str] = []

        def visit(value: Any) -> None:
            if isinstance(value, str):
                if value == "$undefined":
                    return
                if value.startswith("$L"):
                    resolved = self.rows.get(value[2:])
                    if resolved is not None:
                        visit(resolved)
                    return
                text = _normalise(value)
                if text:
                    result.append(text)
                return
            if isinstance(value, (int, float)):
                result.append(str(value))
                return
            if isinstance(value, list):
                if value and value[0] == "$":
                    props = _element_props(value)
                    if props.get("role") == "tooltip" or "pointer-events-none" in str(
                        props.get("className", "")
                    ):
                        return
                    if _element_tag(value) in ("script", "style"):
                        return
                    visit(props.get("children"))
                else:
                    for item in value:
                        visit(item)
                return
            if isinstance(value, dict):
                visit(value.get("children"))

        visit(node)
        return result

    def value_after_label(self, label: str, pattern: "re.Pattern[str]") -> Optional[str]:
        """Find a value matching *pattern* that follows *label* in a subtree."""
        for element in self.elements():
            texts = self.visible_texts(element)
            if label not in texts:
                continue
            index = texts.index(label)
            for candidate in texts[index + 1 : index + 6]:
                if pattern.fullmatch(candidate.strip()):
                    return candidate.strip()

        # Fallback for values streamed into a different component/row: scan the
        # flight string for the first matching ``children`` value after the label.
        index = self.flight.find(label)
        while index >= 0:
            window = self.flight[index : index + 3000]
            for match in re.finditer(r'"children":"?([\d.,:]+)"?', window):
                candidate = _normalise(match.group(1))
                if pattern.fullmatch(candidate):
                    return candidate
            index = self.flight.find(label, index + 1)
        return None
