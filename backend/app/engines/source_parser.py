"""C/C++ source analysis. Tree-sitter is used for structure (calls, includes, function definitions,
volatile address casts). A comment/string-masked regex pass supplements it for macro-style constructs
that parse poorly (ISR(), IRAM_ATTR, register names, inline asm). Falls back to regex-only if
tree-sitter is not importable (reported in ``parser``)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

try:  # pragma: no cover - import guard
    import tree_sitter_c
    import tree_sitter_cpp
    from tree_sitter import Language, Parser
    _C = Language(tree_sitter_c.language())
    _CPP = Language(tree_sitter_cpp.language())
    HAVE_TS = True
except Exception:  # noqa: BLE001
    HAVE_TS = False


def is_cpp(filename: str) -> bool:
    return filename.lower().endswith((".cpp", ".cc", ".cxx", ".hpp", ".ino", ".h++"))


def mask_comments_strings(src: str) -> str:
    """Replace comments and string/char literal contents with spaces, preserving offsets and newlines."""
    out = list(src)
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c == "/" and i + 1 < n and src[i + 1] == "/":
            while i < n and src[i] != "\n":
                out[i] = " "; i += 1
        elif c == "/" and i + 1 < n and src[i + 1] == "*":
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if src[k] != "\n":
                    out[k] = " "
            i = j
        elif c in "\"'":
            q = c; i += 1
            while i < n and src[i] != q and src[i] != "\n":
                if src[i] == "\\" and i + 1 < n:
                    out[i] = " "; i += 1
                out[i] = " "; i += 1
            i += 1
        else:
            i += 1
    return "".join(out)


@dataclass
class Extracted:
    parser: str
    includes: list[dict] = field(default_factory=list)
    calls: list[dict] = field(default_factory=list)
    functions: list[dict] = field(default_factory=list)
    macros: list[dict] = field(default_factory=list)       # regex-detected constructs
    volatile_casts: list[dict] = field(default_factory=list)
    defines: dict[str, str] = field(default_factory=dict)
    idents: list[dict] = field(default_factory=list)       # occurrences of identifiers named in rules
    parse_errors: int = 0

    def asdict(self) -> dict[str, Any]:
        return self.__dict__.copy()


_REG_PATTERNS: list[tuple[str, re.Pattern, str]] = [
    ("avr_register", re.compile(r"\b(?:PORT|DDR|PIN)[A-G]\b|\bTCCR[0-5][A-C]\b|\bTIMSK[0-5]\b|\bUCSR0[A-C]\b|\bUBRR0[HL]?\b|\bADMUX\b|\bADCSR[AB]\b|\bSREG\b|\bOCR[0-5][A-C]\b|\bTCNT[0-5]\b"), "AVR peripheral register"),
    ("stm32_register", re.compile(r"\b(?:GPIO[A-K]|RCC|USART\d|TIM\d+|SPI\d|I2C\d|ADC\d|DMA\d)\s*->\s*\w+"), "MCU memory-mapped peripheral register (STM32-style)"),
    ("esp_register", re.compile(r"\b(?:REG_WRITE|REG_READ|REG_SET_BIT|REG_CLR_BIT|WRITE_PERI_REG|READ_PERI_REG)\s*\("), "ESP32 direct register macro"),
    ("volatile_address", re.compile(r"\*\s*\(\s*(?:volatile\s+)?[A-Za-z_][\w\s]*\*?\s*\)\s*\(?\s*0x[0-9A-Fa-f]+"), "Dereference of a fixed hardware address"),
    ("isr", re.compile(r"\bISR\s*\(\s*\w+\s*\)|\bIRAM_ATTR\b|\b__interrupt\b|\b__attribute__\s*\(\(\s*interrupt"), "Interrupt service routine definition"),
    ("inline_asm", re.compile(r"\b(?:__asm__|__asm|asm)\s*(?:volatile\s*)?\("), "Inline assembly (architecture-specific)"),
    ("progmem", re.compile(r"\bpgm_read_\w+|\bPROGMEM\b"), "AVR flash-resident data access"),
]


def _regex_calls(masked: str) -> list[dict]:
    out = []
    for m in re.finditer(r"(?<![\w.>:])((?:[A-Za-z_]\w*\s*(?:\.|->|::)\s*)?[A-Za-z_]\w*)\s*\(", masked):
        name = re.sub(r"\s+", "", m.group(1))
        out.append({"name": name, "start": m.start(1), "end": m.end(1), "func_start": m.start(1), "func_end": m.end(1)})
    return out


def _line_starts(src: str) -> list[int]:
    ls = [0]
    for m in re.finditer("\n", src):
        ls.append(m.end())
    return ls


def _pos(ls: list[int], off: int) -> tuple[int, int]:
    import bisect
    i = bisect.bisect_right(ls, off) - 1
    return i + 1, off - ls[i] + 1


def extract(source: str, filename: str = "x.c", idents: set[str] | None = None) -> Extracted:
    masked = mask_comments_strings(source)
    ex = Extracted(parser="tree-sitter" if HAVE_TS else "regex")
    ls = _line_starts(source)
    data = source.encode("utf-8")
    # byte offset -> char offset map is only needed when non-ASCII is present.
    ascii_only = len(data) == len(source)

    def c2b(off: int) -> int:
        return off if ascii_only else len(source[:off].encode("utf-8"))

    def b2c(off: int) -> int:
        return off if ascii_only else len(data[:off].decode("utf-8", "ignore"))

    # includes: matched on the raw text, but only where the '#' survives comment masking
    for m in re.finditer(r'^[ \t]*#[ \t]*include[ \t]*([<"])([^>"\n]+)[>"][^\n]*', source, re.M):
        if "#" not in masked[m.start():m.start() + m.group(0).index("include")]:
            continue  # inside a comment
        line, col = _pos(ls, m.start())
        ex.includes.append({"path": m.group(2).strip(), "system": m.group(1) == "<", "line": line, "col": col,
                            "start": m.start(), "end": m.end()})
    for m in re.finditer(r"^[ \t]*#[ \t]*define[ \t]+(\w+)[ \t]+([^\n]*)", masked, re.M):
        ex.defines[m.group(1)] = source[m.start(2):m.end(2)].strip()

    if HAVE_TS:
        parser = Parser(_CPP if is_cpp(filename) else _C)
        tree = parser.parse(data)
        stack = [tree.root_node]
        while stack:
            node = stack.pop()
            if node.type == "ERROR" or node.is_missing:
                ex.parse_errors += 1
            t = node.type
            if t == "call_expression":
                fn = node.child_by_field_name("function")
                if fn is not None:
                    name = re.sub(r"\s+", "", data[fn.start_byte:fn.end_byte].decode("utf-8", "ignore"))
                    fs, fe = b2c(fn.start_byte), b2c(fn.end_byte)
                    # for a method call keep the member name range separate (obj.method)
                    ex.calls.append({"name": name, "start": b2c(node.start_byte), "end": b2c(node.end_byte),
                                     "func_start": fs, "func_end": fe, "line": fn.start_point[0] + 1, "col": fn.start_point[1] + 1})
            elif t == "function_definition":
                decl = node.child_by_field_name("declarator")
                body = node.child_by_field_name("body")
                if decl is not None and body is not None:
                    dtxt = data[decl.start_byte:decl.end_byte].decode("utf-8", "ignore")
                    m = re.match(r"\s*\(?\s*\*?\s*([A-Za-z_]\w*(?:::\w+)?)\s*\(", dtxt)
                    # prototype text = everything before the body
                    proto = data[node.start_byte:body.start_byte].decode("utf-8", "ignore").strip()
                    if m:
                        ex.functions.append({"name": m.group(1), "start": b2c(node.start_byte), "end": b2c(node.end_byte),
                                             "line": node.start_point[0] + 1, "proto": proto,
                                             "static": proto.startswith("static"), "top_level": node.parent is not None and node.parent.type == "translation_unit"})
            elif t == "cast_expression":
                ty = node.child_by_field_name("type")
                if ty is not None and b"volatile" in data[ty.start_byte:ty.end_byte]:
                    ex.volatile_casts.append({"line": node.start_point[0] + 1, "col": node.start_point[1] + 1, "start": b2c(node.start_byte)})
            stack.extend(reversed(node.children))
        ex.calls.sort(key=lambda c: c["func_start"])
    else:
        for c in _regex_calls(masked):
            c["line"], c["col"] = _pos(ls, c["start"])
            ex.calls.append(c)
        for m in re.finditer(r"^[A-Za-z_][\w\s\*]*?\b([A-Za-z_]\w*)\s*\(([^;{)]*)\)\s*\{", masked, re.M):
            line, _ = _pos(ls, m.start(1))
            ex.functions.append({"name": m.group(1), "start": m.start(), "end": m.start(), "line": line, "proto": source[m.start():m.end() - 1].strip(),
                                 "static": False, "top_level": True})

    if idents:
        for m in re.finditer(r"\b[A-Za-z_]\w*\b", masked):
            if m.group(0) in idents:
                line, col = _pos(ls, m.start())
                ex.idents.append({"name": m.group(0), "start": m.start(), "end": m.end(), "line": line, "col": col})
    for kind, rx, desc in _REG_PATTERNS:
        for m in rx.finditer(masked):
            line, col = _pos(ls, m.start())
            ex.macros.append({"kind": kind, "text": source[m.start():m.end()].strip(), "line": line, "col": col, "start": m.start(), "description": desc})
    return ex
