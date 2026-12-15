#!/usr/bin/env python3
"""Normalize a PRD into clean Markdown-flavoured plain text plus a JSON summary.

Supported inputs
  .md .markdown .mdx .txt     normalized as text
  .docx                       Word (stdlib zipfile + ElementTree; --parser python-docx optional)
  .html .htm .xhtml           HTML, including Confluence storage-format XHTML
  .mht .mhtml, Confluence .doc MHTML/HTML exports ("Export to Word")
  .json                       Confluence REST/MCP page JSON (storage, view, atlas_doc_format) or raw ADF
  -                           read from stdin (format sniffed)

Output
  Normalized text goes to stdout, to -o FILE, or to --out-dir DIR as DIR/<slug>-prd.txt.
  A JSON summary (title, slug, size, outline with line numbers, requirement IDs,
  open markers, vague terms) is always printed to stderr.

Exit codes
  0  success
  2  usage error, input not found, or output would overwrite the input
  3  unsupported format (PDF, binary .doc, RTF, other Office files) or missing optional parser
  4  parse failure or no text extracted
"""
from __future__ import annotations

import argparse
import datetime as _dt
import email
import email.policy
import io
import json
import posixpath
import re
import sys
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

DEFAULT_ID_PATTERN = r"\b(?:FR|NFR|REQ|US|UC|BR|AC|FEAT|EPIC|STORY)[-_]?\d{1,4}(?:\.\d{1,3})*\b"

VAGUE_TERMS = [
    "fast", "quick", "quickly", "slow", "easy", "easily", "simple", "simply", "intuitive",
    "user-friendly", "user friendly", "seamless", "seamlessly", "flexible", "robust", "scalable",
    "efficient", "efficiently", "appropriate", "appropriately", "adequate", "reasonable",
    "as needed", "as required", "as appropriate", "if possible", "where possible", "when possible",
    "etc", "and/or", "minimal", "optimal", "optimize", "real-time", "real time", "near real-time",
    "secure", "securely", "reliable", "high performance", "responsive", "normally", "usually",
    "typically", "generally", "best practice", "best practices", "industry standard",
    "state of the art", "state-of-the-art", "instant", "instantly", "promptly", "timely",
    "smooth", "smoothly", "convenient", "as soon as possible", "asap",
]
OPEN_MARKER_RE = re.compile(
    r"\bTBD\b|\bTBC\b|\bTODO\b|\bFIXME\b"
    r"|(?i:\bto be (?:decided|determined|confirmed|defined)\b)"
    r"|(?i:\bopen questions?\b)|(?i:\bpending (?:decision|confirmation)\b)|\?{2,}"
)
VAGUE_RE = re.compile(
    r"(?<![\w-])(" + "|".join(re.escape(t) for t in sorted(VAGUE_TERMS, key=len, reverse=True)) + r")(?![\w-])",
    re.IGNORECASE,
)

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
V_NS = "urn:schemas-microsoft-com:vml"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
DC_NS = "http://purl.org/dc/elements/1.1/"


def w(tag: str) -> str:
    return f"{{{W_NS}}}{tag}"


class ExtractError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------- helpers

def _int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def clean_inline(text: str) -> str:
    """Collapse runs of spaces per line and drop blank lines inside one block."""
    lines = []
    for line in text.replace("\t", " ").split("\n"):
        line = re.sub(r"[ \u00a0]{2,}", " ", line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s")


def join_blocks(blocks) -> str:
    """Join blocks with blank lines, keeping consecutive list items tight."""
    out = []
    prev_list = False
    for block in blocks:
        if block is None or not block.strip():
            continue
        is_list = bool(LIST_ITEM_RE.match(block))
        if out:
            out.append("\n" if (is_list and prev_list) else "\n\n")
        out.append(block)
        prev_list = is_list
    return "".join(out)


def render_md_table(rows) -> str:
    """Render a list of rows (lists of cell strings) as a GitHub-flavoured Markdown table."""
    rows = [list(r) for r in rows if any((c or "").strip() for c in r)]
    if not rows:
        return ""
    ncols = max(len(r) for r in rows)
    rows = [r + [""] * (ncols - len(r)) for r in rows]
    keep = [i for i in range(ncols) if any(r[i].strip() for r in rows)]
    rows = [[r[i] for i in keep] for r in rows]

    def esc(cell: str) -> str:
        cell = cell.strip().replace("|", "\\|")
        return re.sub(r"\s*\n\s*", "<br>", cell)

    if len(keep) == 1:  # single-column tables are usually callout boxes
        parts = []
        for r in rows:
            parts.extend("> " + line for line in r[0].strip().split("\n") if line.strip())
        return "\n".join(parts)
    header = [esc(c) or f"Column {i + 1}" for i, c in enumerate(rows[0])]
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * len(header)) + "|"]
    for r in rows[1:]:
        lines.append("| " + " | ".join(esc(c) for c in r) + " |")
    return "\n".join(lines)


def slugify(text: str, max_len: int = 50, strip_words: bool = True) -> str:
    s = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    if strip_words:
        s = re.sub(
            r"\b(?:product\s+requirements?(?:\s+(?:document|doc|spec(?:ification)?))?"
            r"|requirements?\s+(?:document|doc|spec(?:ification)?)|prd|brd|specification|spec"
            r"|draft|final|template)\b",
            " ",
            s,
        )
        s = re.sub(r"\bv?\d+(?:\.\d+)+\b|\bv\d+\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    if len(s) > max_len:
        s = s[:max_len].rsplit("-", 1)[0] or s[:max_len]
    return s


def _safe_xml(data: bytes, part: str):
    if b"<!DOCTYPE" in data[:2048] or b"<!ENTITY" in data[:4096]:
        raise ExtractError(4, f"refusing to parse {part}: DTD/entity declarations are not allowed in .docx parts")
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise ExtractError(4, f"malformed XML in {part}: {exc}") from exc


# --------------------------------------------------------------------------- DOCX

SKIP_INLINE = {
    w("delText"), w("instrText"), w("del"), w("moveFrom"), w("pPr"), w("rPr"), w("sdtPr"),
    w("footnoteReference"), w("endnoteReference"), w("fldData"), w("commentRangeStart"),
    w("commentRangeEnd"), w("bookmarkStart"), w("bookmarkEnd"), w("proofErr"),
    w("lastRenderedPageBreak"), w("softHyphen"), w("sym"), f"{{{MC_NS}}}Fallback",
}


class DocxRenderer:
    """Render WordprocessingML (ElementTree or lxml elements) to Markdown-flavoured text."""

    def __init__(self, document_root, styles_root=None, numbering_root=None, rels=None,
                 comments_root=None, include_comments=True):
        self.body = document_root.find(w("body"))
        if self.body is None:
            raise ExtractError(4, "document.xml has no <w:body>")
        self.styles = self._parse_styles(styles_root)
        self.numbering = self._parse_numbering(numbering_root)
        self.rels = rels or {}
        self.comments_root = comments_root if include_comments else None

    # ---- styles & numbering
    @staticmethod
    def _numpr(el):
        if el is None:
            return None
        nid = el.find(w("numId"))
        ilvl = el.find(w("ilvl"))
        return (nid.get(w("val")) if nid is not None else None,
                _int(ilvl.get(w("val")), 0) if ilvl is not None else 0)

    def _parse_styles(self, root):
        styles = {}
        if root is None:
            return styles
        for st in root.findall(w("style")):
            sid = st.get(w("styleId"))
            if not sid:
                continue
            name_el = st.find(w("name"))
            name = (name_el.get(w("val")) if name_el is not None else None) or sid
            based = st.find(w("basedOn"))
            ppr = st.find(w("pPr"))
            outline = num = None
            if ppr is not None:
                ol = ppr.find(w("outlineLvl"))
                outline = _int(ol.get(w("val"))) if ol is not None else None
                num = self._numpr(ppr.find(w("numPr")))
            styles[sid] = {
                "name": name.strip().lower(),
                "outline": outline,
                "based_on": based.get(w("val")) if based is not None else None,
                "num": num,
            }
        return styles

    @staticmethod
    def _parse_numbering(root):
        result = {}
        if root is None:
            return result
        abstract = {}
        for an in root.findall(w("abstractNum")):
            levels = {}
            for lvl in an.findall(w("lvl")):
                fmt = lvl.find(w("numFmt"))
                levels[_int(lvl.get(w("ilvl")), 0)] = fmt.get(w("val")) if fmt is not None else "decimal"
            abstract[an.get(w("abstractNumId"))] = levels
        for num in root.findall(w("num")):
            ref = num.find(w("abstractNumId"))
            if ref is None:
                continue
            levels = dict(abstract.get(ref.get(w("val")), {}))
            for override in num.findall(w("lvlOverride")):
                lvl = override.find(w("lvl"))
                fmt = lvl.find(w("numFmt")) if lvl is not None else None
                if fmt is not None:
                    levels[_int(override.get(w("ilvl")), 0)] = fmt.get(w("val"))
            result[num.get(w("numId"))] = levels
        return result

    def _chain(self, sid):
        seen = set()
        while sid and sid in self.styles and sid not in seen:
            seen.add(sid)
            yield self.styles[sid]
            sid = self.styles[sid]["based_on"]

    def _heading_level(self, sid, para_outline):
        if para_outline is not None and para_outline < 9:
            return min(para_outline + 1, 6)
        chain = list(self._chain(sid)) or [{"name": (sid or "").lower(), "outline": None}]
        for st in chain:
            if st["name"] == "title":
                return 1
            m = re.match(r"heading\s*(\d)$", st["name"])
            if m:
                return min(max(int(m.group(1)), 1), 6)
            if st["outline"] is not None and st["outline"] < 9:
                return min(st["outline"] + 1, 6)
        return 0

    def _style_names(self, sid):
        return [st["name"] for st in self._chain(sid)] or [(sid or "").lower()]

    def _numbering_for(self, sid, numpr):
        chain = list(self._chain(sid))
        if numpr is not None:
            nid, ilvl = numpr
            if nid == "0":
                return None
            if nid is None:
                nid = next((st["num"][0] for st in chain if st["num"] and st["num"][0]), None)
            return (nid, ilvl) if nid and nid != "0" else None
        for st in chain:
            if st["num"] and st["num"][0] and st["num"][0] != "0":
                return st["num"]
            if st["name"].startswith("list bullet"):
                return ("__bullet__", 0)
            if st["name"].startswith("list number"):
                return ("__number__", 0)
        return None

    def _marker(self, nid, ilvl):
        if nid == "__bullet__":
            return "-"
        if nid == "__number__":
            return "1."
        fmt = self.numbering.get(nid, {}).get(ilvl)
        if fmt is None or fmt == "bullet":
            return "-"
        if fmt == "none":
            return ""
        return "1."

    # ---- inline content
    def _collect(self, el, out):
        for child in el:
            tag = child.tag
            if not isinstance(tag, str) or tag in SKIP_INLINE:
                continue
            if tag == w("t"):
                out.append(child.text or "")
            elif tag in (w("tab"), w("ptab")):
                out.append(" ")
            elif tag in (w("br"), w("cr")):
                out.append("\n")
            elif tag == w("noBreakHyphen"):
                out.append("-")
            elif tag == w("hyperlink"):
                inner = []
                self._collect(child, inner)
                text = "".join(inner)
                target = self.rels.get(child.get(f"{{{R_NS}}}id"))
                if target and text.strip() and target.strip() != text.strip():
                    out.append(f"[{text.strip()}]({target})")
                else:
                    out.append(text)
            elif tag == w("drawing"):
                out.append(self._drawing_label(child))
                out.append(self._textbox_text(child))
            elif tag == w("pict"):
                if child.find(f".//{{{V_NS}}}imagedata") is not None:
                    out.append(" [Image] ")
                out.append(self._textbox_text(child))
            elif tag == w("commentReference"):
                out.append(f" [comment {child.get(w('id'))}]")
            else:
                self._collect(child, out)

    @staticmethod
    def _drawing_label(drawing) -> str:
        gd = drawing.find(f".//{{{A_NS}}}graphicData")
        uri = (gd.get("uri") or "") if gd is not None else ""
        kind = "Image" if uri.endswith("/picture") else "Chart" if uri.endswith("/chart") \
            else "Diagram" if uri.endswith("/diagram") else ""
        if not kind:
            return ""
        docpr = drawing.find(f".//{{{WP_NS}}}docPr")
        label = ""
        if docpr is not None:
            label = (docpr.get("descr") or docpr.get("title") or "").strip()
        return f" [{kind}: {label}] " if label else f" [{kind}] "

    def _textbox_text(self, el) -> str:
        texts = []
        for box in el.iter(w("txbxContent")):
            for p in box.iter(w("p")):
                parts = []
                self._collect(p, parts)
                t = clean_inline("".join(parts))
                if t:
                    texts.append(t.replace("\n", " "))
        return (" " + " ".join(texts) + " ") if texts else ""

    # ---- blocks
    def render_paragraph(self, p, in_table=False):
        ppr = p.find(w("pPr"))
        sid = para_outline = numpr = None
        if ppr is not None:
            ps = ppr.find(w("pStyle"))
            sid = ps.get(w("val")) if ps is not None else None
            ol = ppr.find(w("outlineLvl"))
            para_outline = _int(ol.get(w("val"))) if ol is not None else None
            numpr = self._numpr(ppr.find(w("numPr")))
        names = self._style_names(sid)
        if any(n.startswith("toc") for n in names):
            return None
        parts = []
        self._collect(p, parts)
        text = clean_inline("".join(parts))
        if not text:
            return ""
        numbering = self._numbering_for(sid, numpr)
        if in_table:
            return ("• " + text) if numbering else text
        level = self._heading_level(sid, para_outline)
        if level:
            return "#" * level + " " + " ".join(text.split("\n"))
        if numbering:
            marker = self._marker(*numbering)
            if marker:
                depth = numbering[1]
                if depth == 0:  # "List Bullet 2"-style names carry the level in the style name
                    m = next((re.match(r"list (?:bullet|number|continue)\s*(\d)$", n) for n in names
                              if re.match(r"list (?:bullet|number|continue)\s*(\d)$", n)), None)
                    depth = int(m.group(1)) - 1 if m else 0
                indent = "  " * depth
                lines = text.split("\n")
                return indent + marker + " " + lines[0] + "".join(
                    "\n" + indent + "  " + line for line in lines[1:])
        if any(n in ("quote", "intense quote") for n in names):
            return "\n".join("> " + line for line in text.split("\n"))
        return text

    @staticmethod
    def _unwrap(container, wanted):
        for child in container:
            tag = child.tag
            if tag == wanted:
                yield child
            elif tag in (w("sdt"), w("customXml")):
                inner = child.find(w("sdtContent")) if tag == w("sdt") else child
                if inner is not None:
                    yield from DocxRenderer._unwrap(inner, wanted)

    def _cell_text(self, tc) -> str:
        parts = []
        for child in tc:
            tag = child.tag
            if tag == w("p"):
                r = self.render_paragraph(child, in_table=True)
                if r:
                    parts.append(r)
            elif tag == w("tbl"):
                rows = []
                for tr in self._unwrap(child, w("tr")):
                    cells = [self._cell_text(c).replace("\n", " ") for c in self._unwrap(tr, w("tc"))]
                    cells = [c for c in cells if c]
                    if cells:
                        rows.append(" ; ".join(cells))
                if rows:
                    parts.append(" / ".join(rows))
            elif tag == w("sdt"):
                inner = child.find(w("sdtContent"))
                if inner is not None:
                    t = self._cell_text(inner)
                    if t:
                        parts.append(t)
        return "\n".join(parts)

    def render_table(self, tbl) -> str:
        rows = []
        prev = {}
        for tr in self._unwrap(tbl, w("tr")):
            cells, current, col = [], {}, 0
            trpr = tr.find(w("trPr"))
            before = trpr.find(w("gridBefore")) if trpr is not None else None
            for _ in range(_int(before.get(w("val")), 0) if before is not None else 0):
                cells.append("")
                col += 1
            for tc in self._unwrap(tr, w("tc")):
                tcpr = tc.find(w("tcPr"))
                span, continued = 1, False
                if tcpr is not None:
                    gs = tcpr.find(w("gridSpan"))
                    span = max(1, _int(gs.get(w("val")), 1)) if gs is not None else 1
                    vm = tcpr.find(w("vMerge"))
                    continued = vm is not None and vm.get(w("val")) != "restart"
                text = prev.get(col, "") if continued else self._cell_text(tc)
                cells.append(text)
                cells.extend([""] * (span - 1))
                current[col] = text
                col += span
            prev = current
            rows.append(cells)
        return render_md_table(rows)

    def _is_toc_sdt(self, sdt) -> bool:
        pr = sdt.find(w("sdtPr"))
        if pr is None:
            return False
        gallery = pr.find(f"{w('docPartObj')}/{w('docPartGallery')}")
        return gallery is not None and "table of contents" in (gallery.get(w("val")) or "").lower()

    def render_blocks(self, container, blocks):
        for child in container:
            tag = child.tag
            if tag == w("p"):
                blocks.append(self.render_paragraph(child))
            elif tag == w("tbl"):
                blocks.append(self.render_table(child))
            elif tag == w("sdt"):
                if self._is_toc_sdt(child):
                    continue
                inner = child.find(w("sdtContent"))
                if inner is not None:
                    self.render_blocks(inner, blocks)
            elif tag == w("customXml"):
                self.render_blocks(child, blocks)
            elif tag == f"{{{MC_NS}}}AlternateContent":
                choice = child.find(f"{{{MC_NS}}}Choice")
                if choice is not None:
                    self.render_blocks(choice, blocks)

    def render_comments(self):
        if self.comments_root is None:
            return None
        items = []
        for c in self.comments_root.findall(w("comment")):
            paras = []
            for p in c.iter(w("p")):
                parts = []
                self._collect(p, parts)
                t = clean_inline("".join(parts)).replace("\n", " ")
                if t:
                    paras.append(t)
            if not paras:
                continue
            author = c.get(w("author")) or "Unknown"
            date = (c.get(w("date")) or "")[:10]
            when = f" ({date})" if date else ""
            items.append(f"- [comment {c.get(w('id'))}] {author}{when}: {' '.join(paras)}")
        if not items:
            return None
        return "## Document Comments (extracted)\n\n" + "\n".join(items)

    def render(self) -> str:
        blocks = []
        self.render_blocks(self.body, blocks)
        comments = self.render_comments()
        if comments:
            blocks.append(comments)
        return join_blocks(blocks)


def _resolve_part(base_dir: str, target: str) -> str:
    if target.startswith("/"):
        return target.lstrip("/")
    return posixpath.normpath(posixpath.join(base_dir, target))


def docx_stdlib(data: bytes, include_comments: bool) -> str:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ExtractError(4, f"not a valid .docx (zip) file: {exc}") from exc
    with zf:
        names = set(zf.namelist())
        for info in zf.infolist():
            if info.file_size > 200 * 1024 * 1024:
                raise ExtractError(4, f"part {info.filename} is larger than 200 MB; refusing to parse")

        def read(part):
            return zf.read(part) if part in names else None

        main = "word/document.xml"
        root_rels = read("_rels/.rels")
        if root_rels:
            for rel in _safe_xml(root_rels, "_rels/.rels").findall(f"{{{PKG_REL_NS}}}Relationship"):
                if (rel.get("Type") or "").endswith("/officeDocument"):
                    main = _resolve_part("", rel.get("Target") or main)
        doc_bytes = read(main)
        if doc_bytes is None:
            raise ExtractError(4, "no main document part found in .docx")
        base_dir = posixpath.dirname(main)
        rels, parts = {}, {}
        rel_bytes = read(posixpath.join(base_dir, "_rels", posixpath.basename(main) + ".rels"))
        if rel_bytes:
            for rel in _safe_xml(rel_bytes, "document rels").findall(f"{{{PKG_REL_NS}}}Relationship"):
                rtype = (rel.get("Type") or "").rsplit("/", 1)[-1]
                target = rel.get("Target") or ""
                if rel.get("TargetMode") == "External":
                    rels[rel.get("Id")] = target
                elif rtype in ("styles", "numbering", "comments"):
                    parts[rtype] = _resolve_part(base_dir, target)

        def load(kind):
            part = parts.get(kind)
            blob = read(part) if part else None
            return _safe_xml(blob, part) if blob else None

        renderer = DocxRenderer(
            _safe_xml(doc_bytes, main), load("styles"), load("numbering"), rels,
            load("comments"), include_comments,
        )
        return renderer.render()


def docx_python_docx(data: bytes, include_comments: bool) -> str:
    try:
        import docx  # type: ignore
    except ImportError as exc:
        raise ExtractError(3, "python-docx is not installed (pip install python-docx); "
                              "omit --parser to use the built-in stdlib parser") from exc
    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:  # python-docx raises several exception types
        raise ExtractError(4, f"python-docx could not open the file: {exc}") from exc
    part = document.part
    rels = {rid: rel.target_ref for rid, rel in part.rels.items() if rel.is_external}
    styles_root = numbering_root = comments_root = None
    for rel in part.rels.values():
        if rel.is_external:
            continue
        kind = rel.reltype.rsplit("/", 1)[-1]
        if kind == "styles":
            styles_root = _safe_xml(rel.target_part.blob, "styles")
        elif kind == "numbering":
            numbering_root = _safe_xml(rel.target_part.blob, "numbering")
        elif kind == "comments":
            comments_root = _safe_xml(rel.target_part.blob, "comments")
    renderer = DocxRenderer(document.element, styles_root, numbering_root, rels,
                            comments_root, include_comments)
    return renderer.render()


# --------------------------------------------------------------------------- HTML

class HTMLToMarkdown(HTMLParser):
    BLOCK = {
        "p", "div", "section", "article", "header", "footer", "main", "aside", "nav", "figure",
        "figcaption", "form", "fieldset", "details", "summary", "address", "dl", "dt", "dd",
        "center", "blockquote", "ac:layout", "ac:layout-section", "ac:layout-cell",
        "ac:rich-text-body", "ac:structured-macro", "ac:task-body", "ac:task-list",
    }
    SKIP = {"script", "style", "noscript", "template", "svg", "iframe", "object",
            "ac:parameter", "ac:task-id", "ac:task-status", "ac:placeholder"}
    HEADINGS = {f"h{i}": i for i in range(1, 7)}
    PRE = {"pre", "ac:plain-text-body"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self.bufs = [[]]
        self.skip_depth = 0
        self.list_stack = []
        self.li_prefix = None
        self.tables = []
        self.links = []
        self.aclinks = []
        self.last_ri = ""
        self.heading = 0
        self.pre_depth = 0
        self.in_title = False
        self.title_parts = []

    # ---- buffer helpers
    def _cur(self):
        return self.bufs[-1]

    def _in_cell(self):
        return bool(self.tables) and self.tables[-1]["cell"] is not None

    def _cell_break(self):
        self._cur().append("\n")

    def _flush(self):
        if len(self.bufs) > 1:
            return
        text = clean_inline("".join(self.bufs[0]))
        self.bufs[0] = []
        if not text:
            return
        if self.heading:
            self.blocks.append("#" * self.heading + " " + " ".join(text.split("\n")))
            self.heading = 0
        elif self.li_prefix is not None:
            lines = text.split("\n")
            pad = " " * len(self.li_prefix)
            self.blocks.append(self.li_prefix + lines[0] + "".join("\n" + pad + l for l in lines[1:]))
        else:
            self.blocks.append(text)

    # ---- parser callbacks
    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        a = dict(attrs)
        if tag in self.SKIP:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        in_cell = self._in_cell()
        if tag == "title":
            self.in_title = True
        elif tag in self.HEADINGS:
            if in_cell:
                self._cell_break()
            else:
                self._flush()
                self.heading = self.HEADINGS[tag]
        elif tag in ("ul", "ol"):
            if not in_cell:
                self._flush()
            self.list_stack.append(tag)
        elif tag in ("li", "ac:task"):
            if in_cell:
                self._cell_break()
                self._cur().append("• ")
            else:
                self._flush()
                depth = max(len(self.list_stack) - 1, 0)
                marker = "- [ ]" if tag == "ac:task" else (
                    "1." if self.list_stack and self.list_stack[-1] == "ol" else "-")
                self.li_prefix = "  " * depth + marker + " "
        elif tag == "br":
            self._cur().append("\n")
        elif tag == "hr":
            if not in_cell:
                self._flush()
                self.blocks.append("---")
        elif tag in self.PRE:
            if not in_cell:
                self._flush()
            self.pre_depth += 1
            self.bufs.append([])
        elif tag == "table":
            if not in_cell:
                self._flush()
            self.tables.append({"rows": [], "row": None, "cell": None})
        elif tag == "tr" and self.tables:
            self.tables[-1]["row"] = []
        elif tag in ("td", "th") and self.tables:
            t = self.tables[-1]
            if t["row"] is None:
                t["row"] = []
            t["cell"] = max(1, _int(a.get("colspan"), 1) or 1)
            self.bufs.append([])
        elif tag == "a":
            self.links.append((a.get("href"), len(self._cur())))
        elif tag == "ac:link":
            self.aclinks.append(len(self._cur()))
            self.last_ri = ""
        elif tag in ("img", "ac:image"):
            alt = (a.get("alt") or a.get("title") or a.get("ac:alt") or "").strip()
            self._cur().append(f" [Image: {alt}] " if alt else " [Image] ")
        elif tag == "time" and a.get("datetime"):
            self._cur().append(a["datetime"])
        elif tag.startswith("ri:"):
            self.last_ri = a.get("ri:content-title") or a.get("ri:filename") or a.get("ri:space-key") or ""
        elif tag in self.BLOCK:
            if in_cell:
                self._cell_break()
            else:
                self._flush()

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth:
            return
        in_cell = self._in_cell()
        if tag == "title":
            self.in_title = False
        elif tag in self.HEADINGS:
            if in_cell:
                self._cell_break()
            else:
                self._flush()
                self.heading = 0
        elif tag in ("ul", "ol"):
            if self.list_stack:
                self.list_stack.pop()
            if not in_cell:
                self._flush()
                if not self.list_stack:
                    self.li_prefix = None
        elif tag in ("li", "ac:task"):
            if in_cell:
                self._cell_break()
            else:
                self._flush()
                self.li_prefix = None
        elif tag in self.PRE and self.pre_depth:
            self.pre_depth -= 1
            text = "".join(self.bufs.pop()).strip("\n")
            if self._in_cell():
                self._cur().append(" " + " ".join(text.split()) + " ")
            elif text.strip():
                self.blocks.append("```\n" + text + "\n```")
        elif tag in ("td", "th") and self.tables and self.tables[-1]["cell"] is not None:
            t = self.tables[-1]
            text = clean_inline("".join(self.bufs.pop()))
            t["row"].append(text)
            t["row"].extend([""] * (t["cell"] - 1))
            t["cell"] = None
        elif tag == "tr" and self.tables:
            t = self.tables[-1]
            if t["row"] is not None:
                t["rows"].append(t["row"])
            t["row"] = None
        elif tag == "table" and self.tables:
            t = self.tables.pop()
            if t["row"]:
                t["rows"].append(t["row"])
            if self._in_cell():
                flat = " / ".join(" ; ".join(c for c in r if c) for r in t["rows"] if any(r))
                self._cur().append(" " + flat + " ")
            else:
                self.blocks.append(render_md_table(t["rows"]))
        elif tag == "a" and self.links:
            href, idx = self.links.pop()
            buf = self._cur()
            idx = min(idx, len(buf))
            text = "".join(buf[idx:])
            del buf[idx:]
            if href and href.startswith(("http://", "https://", "mailto:")) \
                    and text.strip() and text.strip() != href:
                buf.append(f"[{text.strip()}]({href})")
            else:
                buf.append(text)
        elif tag == "ac:link" and self.aclinks:
            idx = self.aclinks.pop()
            buf = self._cur()
            if not "".join(buf[idx:]).strip() and self.last_ri:
                buf.append(self.last_ri)
        elif tag in self.BLOCK:
            if in_cell:
                self._cell_break()
            else:
                self._flush()

    def handle_data(self, data):
        if self.skip_depth:
            return
        if self.in_title:
            self.title_parts.append(data)
            return
        if self.pre_depth:
            self._cur().append(data)
        else:
            self._cur().append(re.sub(r"\s+", " ", data))

    def unknown_decl(self, data):
        if data.upper().startswith("CDATA["):
            self.handle_data(data[6:])

    def result(self):
        while len(self.bufs) > 1:  # unclosed cells/pre blocks
            leftover = "".join(self.bufs.pop())
            self.bufs[0].append(leftover)
        self._flush()
        return join_blocks(self.blocks), clean_inline("".join(self.title_parts)).replace("\n", " ")


def html_to_markdown(html_text: str):
    parser = HTMLToMarkdown()
    parser.feed(html_text)
    parser.close()
    return parser.result()


def mhtml_to_html(data: bytes) -> str:
    msg = email.message_from_bytes(data, policy=email.policy.compat32)
    for part in msg.walk():
        if part.get_content_type() == "text/html":
            payload = part.get_payload(decode=True) or b""
            return payload.decode(part.get_content_charset() or "utf-8", errors="replace")
    raise ExtractError(4, "no text/html part found in the MHTML/Word export")


# --------------------------------------------------------------------------- Confluence JSON / ADF

def _adf_inline(nodes) -> str:
    out = []
    for n in nodes or []:
        if not isinstance(n, dict):
            continue
        t, a = n.get("type"), n.get("attrs") or {}
        if t == "text":
            s = n.get("text", "")
            for mark in n.get("marks") or []:
                mtype = mark.get("type")
                if mtype == "link" and (mark.get("attrs") or {}).get("href"):
                    s = f"[{s}]({mark['attrs']['href']})"
                elif mtype == "code":
                    s = f"`{s}`"
            out.append(s)
        elif t == "hardBreak":
            out.append("\n")
        elif t == "mention":
            out.append(a.get("text") or "@user")
        elif t == "emoji":
            out.append(a.get("text") or a.get("shortName") or "")
        elif t == "date":
            ts = _int(a.get("timestamp"))
            out.append(_dt.datetime.fromtimestamp(ts / 1000, _dt.timezone.utc).date().isoformat()
                       if ts is not None else "")
        elif t == "status":
            out.append(f"[{a.get('text', '')}]")
        elif t == "inlineCard":
            out.append(a.get("url", ""))
        elif n.get("content"):
            out.append(_adf_inline(n["content"]))
        elif n.get("text"):
            out.append(n["text"])
    return "".join(out)


_ADF_LISTS = ("bulletList", "orderedList", "taskList", "decisionList")


def _adf_list(node, blocks, depth):
    ltype = node.get("type")
    for item in node.get("content") or []:
        itype, a = item.get("type"), item.get("attrs") or {}
        pad = "  " * depth
        if itype == "taskItem":
            mark = "- [x]" if a.get("state") == "DONE" else "- [ ]"
            blocks.append(f"{pad}{mark} {_adf_inline(item.get('content')).strip()}")
            continue
        if itype == "decisionItem":
            blocks.append(f"{pad}- Decision: {_adf_inline(item.get('content')).strip()}")
            continue
        marker = "1." if ltype == "orderedList" else "-"
        first = True
        for child in item.get("content") or []:
            if child.get("type") in _ADF_LISTS:
                _adf_list(child, blocks, depth + 1)
                continue
            sub = []
            _adf_block(child, sub)
            for s in sub:
                prefix = pad + (marker + " " if first else "  ")
                blocks.append(prefix + s.replace("\n", "\n" + pad + "  "))
                first = False


def _adf_block(node, blocks):
    if not isinstance(node, dict):
        return
    t, a, content = node.get("type"), node.get("attrs") or {}, node.get("content") or []
    if t == "paragraph":
        s = clean_inline(_adf_inline(content))
        if s:
            blocks.append(s)
    elif t == "heading":
        level = min(max(_int(a.get("level"), 1) or 1, 1), 6)
        blocks.append("#" * level + " " + " ".join(_adf_inline(content).split()))
    elif t in _ADF_LISTS:
        _adf_list(node, blocks, 0)
    elif t in ("blockquote", "panel"):
        sub = []
        for child in content:
            _adf_block(child, sub)
        label = f"**{a.get('panelType', 'note').title()}:** " if t == "panel" else ""
        text = label + "\n".join(sub)
        blocks.append("\n".join("> " + line for line in text.split("\n") if line.strip()))
    elif t == "codeBlock":
        blocks.append("```" + (a.get("language") or "") + "\n" + _adf_inline(content) + "\n```")
    elif t == "rule":
        blocks.append("---")
    elif t == "table":
        rows = []
        for tr in content:
            row = []
            for cell in tr.get("content") or []:
                sub = []
                for child in cell.get("content") or []:
                    _adf_block(child, sub)
                row.append("\n".join(sub))
                row.extend([""] * ((_int((cell.get("attrs") or {}).get("colspan"), 1) or 1) - 1))
            rows.append(row)
        blocks.append(render_md_table(rows))
    elif t in ("mediaSingle", "mediaGroup", "media"):
        blocks.append("[Image]")
    elif t in ("expand", "nestedExpand"):
        if a.get("title"):
            blocks.append(f"**{a['title']}**")
        for child in content:
            _adf_block(child, blocks)
    elif t in ("blockCard", "embedCard"):
        if a.get("url"):
            blocks.append(a["url"])
    elif t == "text":
        blocks.append(_adf_inline([node]))
    else:
        for child in content:
            _adf_block(child, blocks)


def adf_to_markdown(doc) -> str:
    blocks = []
    _adf_block(doc, blocks)
    return join_blocks(blocks)


def _looks_like_html(s: str) -> bool:
    return bool(re.search(r"<(?:html|body|h[1-6]|p|div|table|ul|ol|ac:[a-z-]+)\b", s[:4096], re.IGNORECASE))


def json_to_markdown(raw: str):
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ExtractError(4, f"invalid JSON: {exc}") from exc
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        obj = obj[0]
    if isinstance(obj, dict) and isinstance(obj.get("results"), list) and obj["results"]:
        obj = obj["results"][0]
    if not isinstance(obj, dict):
        raise ExtractError(3, "JSON input is not a Confluence page or ADF document")
    title = obj.get("title") if isinstance(obj.get("title"), str) else ""
    if obj.get("type") == "doc":
        return adf_to_markdown(obj), title, "adf"
    body = obj.get("body")
    if isinstance(body, dict):
        for key in ("storage", "view", "export_view", "styled_view", "editor"):
            value = body.get(key)
            if isinstance(value, dict) and isinstance(value.get("value"), str):
                text, _ = html_to_markdown(value["value"])
                return text, title, f"confluence-{key}"
        adf = body.get("atlas_doc_format")
        if isinstance(adf, dict) and adf.get("value"):
            value = adf["value"]
            doc = json.loads(value) if isinstance(value, str) else value
            return adf_to_markdown(doc), title, "confluence-adf"
    for key in ("markdown", "body", "content", "text", "value"):
        value = obj.get(key)
        if isinstance(value, dict) and value.get("type") == "doc":
            return adf_to_markdown(value), title, "adf"
        if isinstance(value, str) and value.strip():
            if _looks_like_html(value):
                text, _ = html_to_markdown(value)
                return text, title, "json-html"
            return value, title, "json-text"
    raise ExtractError(3, "JSON input is not a recognized Confluence page / ADF document "
                          "(expected body.storage, body.atlas_doc_format, or an ADF 'doc')")


# --------------------------------------------------------------------------- format detection

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def decode_text(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    if b"\x00" in data[:4096]:
        raise ExtractError(3, "input looks binary (NUL bytes); expected text, .docx, HTML or JSON")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return data.decode("cp1252")
        except UnicodeDecodeError:
            return data.decode("latin-1")


def detect_format(name: str, data: bytes) -> str:
    head = data[:4096]
    ext = Path(name).suffix.lower() if name != "-" else ""
    if data[:4] == b"PK\x03\x04":
        try:
            entries = zipfile.ZipFile(io.BytesIO(data)).namelist()
        except zipfile.BadZipFile as exc:
            raise ExtractError(4, f"corrupt zip container: {exc}") from exc
        if any(n.startswith("word/") for n in entries):
            return "docx"
        kind = "Excel" if any(n.startswith("xl/") for n in entries) else \
            "PowerPoint" if any(n.startswith("ppt/") for n in entries) else "zip/ODF"
        raise ExtractError(3, f"{kind} files are not supported; export the PRD to .docx, .md or .txt")
    if data[:5] == b"%PDF-":
        raise ExtractError(3, "PDF is not supported; export the PRD as .docx/.md/.txt or paste its text")
    if data[:8] == OLE_MAGIC:
        raise ExtractError(3, "legacy binary .doc is not supported; open it in Word and Save As .docx")
    if head.lstrip()[:5] == b"{\\rtf":
        raise ExtractError(3, "RTF is not supported; Save As .docx or .txt")
    lowered = head.lower()
    if ext in (".mht", ".mhtml") or b"mime-version:" in lowered[:2048]:
        return "mhtml"
    if ext in (".html", ".htm", ".xhtml"):
        return "html"
    if ext == ".json":
        return "json"
    if ext in (".md", ".markdown", ".mdx", ".mdown"):
        return "md"
    if ext in (".txt", ".text"):
        return "txt"
    if ext == ".doc":
        if b"<html" in lowered:
            return "html"
        raise ExtractError(3, "unrecognized .doc file; Save As .docx")
    stripped = head.lstrip()
    if stripped[:1] in (b"{", b"["):
        try:
            json.loads(decode_text(data))
            return "json"
        except (json.JSONDecodeError, ExtractError):
            pass
    if re.search(rb"<(?:html|body|h[1-6]|p|div|table|ac:[a-z-]+)\b", lowered):
        return "html"
    return "md"


# --------------------------------------------------------------------------- normalization & summary

_DELETE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)
_SPACES = {ord(c): " " for c in "\u00a0\u202f\u2007\u2009\u2002\u2003\u2005\u2006\u2008\u200a\u3000"}
_CONTROL = re.compile(r"[\x00-\x08\x0e-\x1f\x7f]")
_MD_DATA_IMG = re.compile(r"!\[([^\]]*)\]\(data:[^)]{20,}\)")
_DATA_URI = re.compile(r"data:[\w/+.-]+;base64,[A-Za-z0-9+/=]{64,}")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n").replace("\v", "\n")
    text = text.translate(_DELETE).translate(_SPACES)
    text = _CONTROL.sub("", text)
    text = _MD_DATA_IMG.sub(lambda m: f"![{m.group(1)}](embedded-image)", text)
    text = _DATA_URI.sub("data:,[embedded data removed]", text)
    out, blank = [], 0
    for line in text.split("\n"):
        line = line.rstrip()
        if not line.strip():
            blank += 1
            if blank > 1:
                continue
            out.append("")
            continue
        blank = 0
        out.append(line)
    result = "\n".join(out).strip("\n")
    return result + "\n" if result else ""


def _id_key(value: str):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", value)]


def build_summary(text: str, args, fmt: str, parser: str, parser_title: str, source: str):
    lines = text.split("\n")
    outline, open_markers, vague = [], [], {}
    in_fence = False
    tables = 0
    for no, line in enumerate(lines, 1):
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if m:
            outline.append([no, len(m.group(1)), m.group(2)[:120]])
        if re.match(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$", line):
            tables += 1
        if OPEN_MARKER_RE.search(line) and len(open_markers) < 50:
            open_markers.append({"line": no, "text": line.strip()[:160]})
        for hit in VAGUE_RE.finditer(line):
            term = hit.group(1).lower()
            entry = vague.setdefault(term, {"count": 0, "lines": []})
            entry["count"] += 1
            if len(entry["lines"]) < args.max_hits and (not entry["lines"] or entry["lines"][-1] != no):
                entry["lines"].append(no)

    try:
        id_re = re.compile(args.id_pattern)
    except re.error as exc:
        raise ExtractError(2, f"invalid --id-pattern: {exc}") from exc
    ids = sorted({m.group(0) for m in id_re.finditer(text)}, key=_id_key)

    title = ""
    fm = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if fm:
        tm = re.search(r"^title:\s*[\"']?(.+?)[\"']?\s*$", fm.group(1), re.MULTILINE)
        title = tm.group(1) if tm else ""
    title = title or (outline[0][2] if outline else "") or parser_title
    if not title:
        title = next((l.strip() for l in lines if l.strip()), "")[:120]
    stem = Path(source).stem if source != "-" else ""
    if args.slug:
        slug = slugify(args.slug, strip_words=False)
    else:
        # Prefer the product name before a separator: "CareLink: Appointment Booking PRD" -> "carelink".
        head = re.split(r"\s+[\u2013\u2014-]\s+|:\s|\s\|\s|,\s", title)[0]
        slug = slugify(head) or slugify(title) or slugify(stem) or "feature"
        slug = "-".join(slug.split("-")[:4])

    words = len(re.findall(r"\w+", text))
    vague_sorted = dict(sorted(vague.items(), key=lambda kv: (-kv[1]["count"], kv[0]))[:25])
    warnings = []
    if words < 150:
        warnings.append(f"PRD is very short ({words} words); expect gap analysis to dominate the plan")
    if not ids:
        warnings.append("no requirement IDs matched; assign QA IDs (QA-F01…) or pass --id-pattern")
    return {
        "source": source,
        "format": fmt,
        "parser": parser,
        "title": title,
        "slug": slug,
        "output": None,
        "chars": len(text),
        "words": words,
        "lines": len(lines) - (1 if text.endswith("\n") else 0),
        "est_tokens": round(len(text) / 4),
        "headings": len(outline),
        "tables": tables,
        "images": len(re.findall(r"\[(?:Image|Chart|Diagram)\b|!\[", text)),
        "comments": len(re.findall(r"^- \[comment \S+\]", text, re.MULTILINE)),
        "requirement_ids": ids,
        "requirement_id_count": len(ids),
        "open_markers": open_markers,
        "vague_terms": vague_sorted,
        "outline": outline[: args.max_outline],
        "outline_truncated": len(outline) > args.max_outline,
        "warnings": warnings,
    }


# --------------------------------------------------------------------------- main

def compact_json(obj: dict) -> str:
    """Valid JSON with one top-level key per line: readable without spreading lists over many lines."""
    items = [f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in obj.items()]
    return "{\n" + ",\n".join(items) + "\n}"


def extract(source: str, data: bytes, fmt: str, parser: str, include_comments: bool):
    if fmt == "auto":
        fmt = detect_format(source, data)
    title = ""
    used_parser = "text"
    if fmt == "docx":
        if parser == "python-docx":
            text, used_parser = docx_python_docx(data, include_comments), "python-docx"
        else:
            text, used_parser = docx_stdlib(data, include_comments), "stdlib"
    elif fmt == "mhtml":
        text, title = html_to_markdown(mhtml_to_html(data))
        used_parser = "html"
    elif fmt == "html":
        text, title = html_to_markdown(decode_text(data))
        used_parser = "html"
    elif fmt == "json":
        text, title, used_parser = json_to_markdown(decode_text(data))
    elif fmt in ("md", "txt"):
        text = decode_text(data)
    else:
        raise ExtractError(2, f"unknown format {fmt!r}")
    return normalize(text), fmt, used_parser, title


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="extract_prd.py",
        description="Normalize a PRD (.md/.txt/.docx/.html/.mhtml/Confluence JSON) into clean text "
                    "and print a JSON summary (outline, requirement IDs, open markers, vague terms) to stderr.",
        epilog="Exit codes: 0 ok · 2 usage/not found/would overwrite input · 3 unsupported format "
               "or missing optional parser · 4 parse failure or empty result.",
    )
    ap.add_argument("input", help="PRD file path, or '-' to read from stdin")
    out = ap.add_mutually_exclusive_group()
    out.add_argument("-o", "--output", help="write normalized text to this file")
    out.add_argument("--out-dir", help="write normalized text to DIR/<slug>-prd.txt")
    out.add_argument("--summary-only", action="store_true", help="print only the JSON summary")
    ap.add_argument("--slug", help="override the derived slug (used for --out-dir and the summary)")
    ap.add_argument("--format", default="auto", choices=["auto", "md", "txt", "docx", "html", "mhtml", "json"],
                    help="force an input format (default: auto-detect by content and extension)")
    ap.add_argument("--parser", default="stdlib", choices=["stdlib", "python-docx"],
                    help=".docx parser; stdlib (default) needs no installs and gives identical output everywhere")
    ap.add_argument("--no-comments", action="store_true", help="omit Word reviewer comments")
    ap.add_argument("--id-pattern", default=DEFAULT_ID_PATTERN,
                    help="regex for requirement IDs (default matches FR-1, NFR-2, REQ-3, US-4, UC-5, BR-6, AC-7, FEAT-7, EPIC-8, STORY-9)")
    ap.add_argument("--max-outline", type=int, default=150, help="max outline entries in the summary")
    ap.add_argument("--max-hits", type=int, default=10, help="max line numbers listed per vague term")
    args = ap.parse_args(argv)

    try:
        if args.input == "-":
            data = sys.stdin.buffer.read()
        else:
            path = Path(args.input).expanduser()
            if not path.is_file():
                raise ExtractError(2, f"input file not found: {args.input}")
            data = path.read_bytes()
        if not data.strip():
            raise ExtractError(4, "input is empty")
        text, fmt, used_parser, parser_title = extract(
            args.input, data, args.format, args.parser, not args.no_comments)
        if not re.search(r"\w", text):
            raise ExtractError(4, "no text extracted (scanned images or empty document?)")
        summary = build_summary(text, args, fmt, used_parser, parser_title, args.input)

        target = None
        if args.output:
            target = Path(args.output).expanduser()
        elif args.out_dir:
            target = Path(args.out_dir).expanduser() / f"{summary['slug']}-prd.txt"
        if target is not None:
            if args.input != "-" and target.resolve() == Path(args.input).expanduser().resolve():
                raise ExtractError(2, "output path is the same as the input; choose another path")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="\n")
            summary["output"] = str(target)
        elif not args.summary_only:
            sys.stdout.write(text)
        sys.stderr.write(compact_json(summary) + "\n")
        return 0
    except ExtractError as exc:
        sys.stderr.write(f"extract_prd: error: {exc}\n")
        return exc.code
    except OSError as exc:
        sys.stderr.write(f"extract_prd: error: {exc}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
