"""Parseur Word (.docx) : un petit moteur de mise en page (v13).

Un .docx décrit une STRUCTURE (paragraphes, tableaux), pas des positions : Word les calcule à l'affichage.
On refait ce calcul, simplement mais fidèlement :
- taille de page et marges de la section ; en-tête (en haut) et pied de page (en bas de la dernière page) ;
- paragraphes : taille de police (run, style ou défaut), gras, retraits gauche / droit / 1re ligne,
  alignement (gauche, centre, droite, justifié), retour à la ligne quand la largeur est pleine,
  sauts de ligne, espacement avant / après, saut de page ;
- tabulations : taquets du paragraphe (gauche, centre, droite) ou un taquet tous les 1,27 cm
  (« Total HT<TAB>1 234,00 » met le montant contre le taquet droit) ;
- tableaux : largeurs réelles des colonnes (grille du tableau), cellules fusionnées (horizontalement et
  verticalement), tableaux dans les tableaux, contenu de chaque cellule mis en page dans sa largeur,
  hauteur de ligne = la cellule la plus haute ;
- chaque mot garde sa source (Word.cell) : « §12 » (paragraphe) ou « T2.L3.C1 » (tableau, ligne, colonne).
Les largeurs de caractères sont des moyennes (≈ 0,5 × la taille de police) : la position d'un mot peut
différer de quelques points de celle de Word ; l'ordre et la disposition sont ceux du document.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from docx import Document as load_docx
from docx.oxml.ns import qn
from docx.shared import Emu
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph

from veridoc.schema import Document, Page, Word, normalize_bbox

A4_W, A4_H = 595.0, 842.0
CHAR_RATIO = 0.5  # largeur moyenne d'un caractère / taille de police
BOLD_RATIO = 0.54
DEFAULT_TAB = 36.0  # 1,27 cm
CELL_PAD = 5.4  # marge intérieure d'une cellule (gauche / droite)


def _pt(length, default: float = 0.0) -> float:
    return Emu(length).pt if length is not None else default


@dataclass
class _Box:
    x0: float
    x1: float


@dataclass
class _Engine:
    page_w: float
    page_h: float
    top: float
    bottom: float
    pages: list[Page] = field(default_factory=list)
    y: float = 0.0
    default_size: float = 11.0

    def new_page(self) -> None:
        self.pages.append(Page(number=len(self.pages) + 1, width=self.page_w, height=self.page_h))
        self.y = self.top

    def emit(self, page: Page, text: str, x0: float, y0: float, x1: float, y1: float, src: str) -> None:
        if page.number == 0:  # page brouillon (mesure) : rien à garder
            return
        x0 = max(0.0, min(x0, self.page_w - 1))
        box = normalize_bbox(x0, y0, max(x0 + 0.5, min(x1, self.page_w)), y1, self.page_w, self.page_h)
        page.words.append(Word(text=text, bbox=box, cell=src))


def _style_attr(p: Paragraph, attr: str):
    style = p.style
    while style is not None:
        v = getattr(style.font, attr, None) if style.font is not None else None
        if v is not None:
            return v
        style = style.base_style
    return None


def _size(p: Paragraph, run, default: float) -> float:
    if run is not None and run.font.size is not None:
        return run.font.size.pt
    s = _style_attr(p, "size")
    return s.pt if s is not None else default


def _bold(p: Paragraph, run) -> bool:
    if run is not None and run.bold is not None:
        return bool(run.bold)
    return bool(_style_attr(p, "bold"))


def _align(p: Paragraph) -> str:
    a = p.paragraph_format.alignment
    if a is None and p.style is not None:
        a = p.style.paragraph_format.alignment
    name = str(a).lower() if a is not None else "left"
    if "right" in name or "end" in name:
        return "right"
    if "center" in name:
        return "center"
    if "justify" in name or "distribute" in name:
        return "justify"
    return "left"


def _tokens(p: Paragraph, default_size: float) -> list[tuple[str, float, bool]]:
    """Le paragraphe en morceaux (texte, taille, gras) ; « \\t » et « \\n » sont des morceaux à part."""
    out: list[tuple[str, float, bool]] = []
    for run in p.runs:
        size, bold = _size(p, run, default_size), _bold(p, run)
        for child in run._r.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "t" and child.text:
                out.append((child.text, size, bold))
            elif tag == "tab":
                out.append(("\t", size, bold))
            elif tag in ("br", "cr") and child.get(qn("w:type")) != "page":
                out.append(("\n", size, bold))
    if not out and p.text.strip():  # texte hors des runs (champs, liens) : on garde au moins le texte
        out.append((p.text, _size(p, None, default_size), _bold(p, None)))
    return out


def _tab_stops(p: Paragraph) -> list[tuple[float, str]]:
    stops = []
    for ts in p.paragraph_format.tab_stops:
        a = str(ts.alignment).lower()
        stops.append((_pt(ts.position), "right" if "right" in a else "center" if "center" in a else "left"))
    return sorted(stops)


def _width(word: str, size: float, bold: bool) -> float:
    return len(word) * size * (BOLD_RATIO if bold else CHAR_RATIO)


def _layout_paragraph(eng: _Engine, p: Paragraph, box: _Box, src: str, page: Page | None = None,
                      y: float | None = None) -> float:
    """Met le paragraphe en page dans [box.x0, box.x1]. Corps (page=None) : au y courant, avec sauts de
    page. Cellule / en-tête : sur la page et au y donnés, sans saut de page. Renvoie le y de fin."""
    pf = p.paragraph_format
    left = box.x0 + _pt(pf.left_indent)
    right = box.x1 - _pt(pf.right_indent)
    first = _pt(pf.first_line_indent)
    before, after = _pt(pf.space_before), _pt(pf.space_after)
    align, stops = _align(p), _tab_stops(p)
    toks = _tokens(p, eng.default_size)
    in_body = page is None
    size0 = max([s for _, s, _ in toks] or [_size(p, None, eng.default_size)])
    if in_body:
        if eng.y + before + size0 * 1.2 > eng.bottom:
            eng.new_page()
        page, y = eng.pages[-1], eng.y + before
    else:
        y = y + before
    if not any(t.strip() for t, _, _ in toks):
        y += size0 * 1.2 + after  # paragraphe vide : garde l'espacement vertical
        if in_body:
            eng.y = y
        return y

    # lignes forcées (« \n ») -> segments séparés par des tabulations -> mots (texte, taille, gras)
    lines: list[list[list[tuple[str, float, bool]]]] = [[[]]]
    for text, size, bold in toks:
        if text == "\n":
            lines.append([[]])
        elif text == "\t":
            lines[-1].append([])
        else:
            lines[-1][-1].extend((w, size, bold) for w in text.split())

    for li, segs in enumerate(lines):
        indent = first if li == 0 else 0.0
        if len(segs) == 1:  # sans tabulation : retour à la ligne automatique + alignement
            rows: list[list[tuple[str, float, bool]]] = [[]]
            cur = indent
            for w in segs[0]:
                ww = _width(*w)
                space = _width(" ", w[1], w[2]) if rows[-1] else 0.0
                if rows[-1] and left + cur + space + ww > right:
                    rows.append([])
                    cur, space = 0.0, 0.0
                rows[-1].append(w)
                cur += space + ww
            for ri, row in enumerate(rows):
                if not row:
                    y += size0 * 1.2
                    continue
                lh = max(s for _, s, _ in row) * 1.2
                if in_body and y + lh > eng.bottom:
                    eng.new_page()
                    page, y = eng.pages[-1], eng.y
                x0 = left + (indent if ri == 0 else 0.0)
                natural = sum(_width(*w) for w in row) + sum(_width(" ", s, b) for _, s, b in row[1:])
                extra = 0.0
                if align == "right":
                    x0 = right - natural
                elif align == "center":
                    x0 = (x0 + right - natural) / 2
                elif align == "justify" and ri < len(rows) - 1 and len(row) > 1:
                    extra = max(0.0, (right - x0 - natural) / (len(row) - 1))
                x = max(x0, box.x0)
                for w, s, b in row:
                    ww = _width(w, s, b)
                    eng.emit(page, w, x, y + lh * 0.1, x + ww, y + lh * 0.9, src)
                    x += ww + _width(" ", s, b) + extra
                y += lh
            continue
        # avec tabulations : chaque segment va au taquet suivant (gauche, centre ou droite)
        lh = max([s for seg in segs for _, s, _ in seg] or [size0]) * 1.2
        if in_body and y + lh > eng.bottom:
            eng.new_page()
            page, y = eng.pages[-1], eng.y
        x = left + indent
        placed: list[tuple[str, float, float]] = []
        for si, seg in enumerate(segs):
            seg_w = sum(_width(*w) for w in seg) + sum(_width(" ", s, b) for _, s, b in seg[1:])
            if si > 0:
                pos = x - left
                nxt = next(((q, a) for q, a in stops if q > pos + 0.5), None)
                if nxt is None:
                    tab_x, kind = left + (int(pos // DEFAULT_TAB) + 1) * DEFAULT_TAB, "left"
                else:
                    tab_x, kind = left + nxt[0], nxt[1]
                x = max(x, tab_x - seg_w) if kind == "right" else (
                    max(x, tab_x - seg_w / 2) if kind == "center" else tab_x)
            for k, (w, s, b) in enumerate(seg):
                ww = _width(w, s, b)
                placed.append((w, x, x + ww))
                x += ww + (_width(" ", s, b) if k < len(seg) - 1 else 0.0)
        shift = 0.0
        if placed and align == "right":
            shift = right - placed[-1][2]
        elif placed and align == "center":
            shift = (right - placed[-1][2]) / 2
        for w, a, b in placed:
            eng.emit(page, w, a + shift, y + lh * 0.1, b + shift, y + lh * 0.9, src)
        y += lh
    y += after
    if in_body:
        eng.y = y
    return y


def _grid(table: Table, avail: float) -> list[float]:
    grid = table._tbl.tblGrid
    widths = []
    if grid is not None:
        for c in grid.findall(qn("w:gridCol")):
            w = c.get(qn("w:w"))
            widths.append(int(w) / 20.0 if w and w.isdigit() else 0.0)
    if not widths or sum(widths) <= 0:
        n = max((len(r._tr.tc_lst) for r in table.rows), default=1)
        widths = [avail / n] * n
    if sum(widths) > avail * 1.05:  # plus large que la page : on resserre
        k = avail / sum(widths)
        widths = [w * k for w in widths]
    return widths


def _table_x0(table: Table, box: _Box, total: float) -> float:
    """Tableau centré ou aligné à droite (tblPr/jc) : sinon à gauche."""
    pr = table._tbl.tblPr
    jc = pr.find(qn("w:jc")) if pr is not None else None
    val = jc.get(qn("w:val")) if jc is not None else None
    if val in ("right", "end"):
        return box.x1 - total
    if val == "center":
        return box.x0 + (box.x1 - box.x0 - total) / 2
    return box.x0 - CELL_PAD  # comme Word : le TEXTE des cellules s'aligne sur la marge


def _layout_table(eng: _Engine, table: Table, box: _Box, src: str, page: Page | None = None,
                  y: float | None = None) -> float:
    widths = _grid(table, box.x1 - box.x0)
    xs = [_table_x0(table, box, sum(widths))]
    for w in widths:
        xs.append(xs[-1] + w)
    in_body = page is None
    if in_body:
        page, y = eng.pages[-1], eng.y
    for ri, row in enumerate(table.rows):
        cells, col = [], 0
        for tc in row._tr.tc_lst:
            pr = tc.tcPr
            span = int(pr.gridSpan.val) if pr is not None and pr.gridSpan is not None else 1
            vm = pr.vMerge if pr is not None else None
            cont = vm is not None and vm.val in (None, "continue")
            if not cont and col < len(widths):
                cbox = _Box(xs[col] + CELL_PAD, xs[min(col + span, len(xs) - 1)] - CELL_PAD)
                cells.append((_Cell(tc, table), cbox, f"{src}.L{ri + 1}.C{col + 1}"))
            col += span
        draft = Page(number=0, width=eng.page_w, height=eng.page_h)
        row_h = max([_layout_cell(eng, c, b, s, draft, 0.0) + 2 for c, b, s in cells] + [12.0])
        if in_body and y + row_h > eng.bottom and y > eng.top + 1:
            eng.new_page()
            page, y = eng.pages[-1], eng.y
        for c, b, s in cells:
            _layout_cell(eng, c, b, s, page, y + 1)
        y += row_h
    y += 4
    if in_body:
        eng.y = y
    return y


def _layout_cell(eng: _Engine, cell: _Cell, box: _Box, src: str, page: Page, y: float) -> float:
    n_tab = 0
    for child in cell._tc.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            y = _layout_paragraph(eng, Paragraph(child, cell), box, src, page, y)
        elif tag == "tbl":
            n_tab += 1
            y = _layout_table(eng, Table(child, cell), box, f"{src}.T{n_tab}", page, y)
    return y


def _blocks(element, parent):
    """Paragraphes et tableaux d'un corps / en-tête / pied de page, dans l'ordre."""
    for child in element.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            yield Paragraph(child, parent)
        elif tag == "tbl":
            yield Table(child, parent)


def _layout_blocks(eng: _Engine, blocks, box: _Box, prefix: str, page: Page, y: float) -> float:
    n_p = n_t = 0
    for b in blocks:
        if isinstance(b, Paragraph):
            n_p += 1
            y = _layout_paragraph(eng, b, box, f"{prefix}§{n_p}", page, y)
        else:
            n_t += 1
            y = _layout_table(eng, b, box, f"{prefix}T{n_t}", page, y)
    return y


def parse_docx(path: str | Path, doc_id: str | None = None, split: str = "inference",
               source: str = "user") -> Document:
    path = Path(path)
    d = load_docx(str(path))
    sec = d.sections[0]
    page_w = _pt(sec.page_width, A4_W) or A4_W
    page_h = _pt(sec.page_height, A4_H) or A4_H
    lm, rm = _pt(sec.left_margin, 72.0), _pt(sec.right_margin, 72.0)
    tm, bm = _pt(sec.top_margin, 72.0), _pt(sec.bottom_margin, 72.0)
    default_size = 11.0
    try:
        if d.styles["Normal"].font.size is not None:
            default_size = d.styles["Normal"].font.size.pt
    except KeyError:
        pass
    eng = _Engine(page_w, page_h, tm, page_h - bm, default_size=default_size)
    box = _Box(lm, page_w - rm)
    header = [] if sec.header.is_linked_to_previous else list(_blocks(sec.header._element, sec.header))
    footer = [] if sec.footer.is_linked_to_previous else list(_blocks(sec.footer._element, sec.footer))

    eng.new_page()
    if header:  # l'en-tête pousse le corps vers le bas s'il dépasse la marge du haut
        y = _layout_blocks(eng, header, box, "en-tête ", eng.pages[0], _pt(sec.header_distance, 36.0))
        eng.y = max(eng.top, y + 6)
    footer_h = 0.0
    if footer:
        footer_h = _layout_blocks(eng, footer, box, "", Page(number=0, width=page_w, height=page_h), 0.0)
        eng.bottom = min(eng.bottom, page_h - _pt(sec.footer_distance, 36.0) - footer_h - 6)

    n_p = n_t = 0
    for b in _blocks(d.element.body, d):
        if isinstance(b, Paragraph):
            n_p += 1
            if b._p.xpath("./w:r/w:br[@w:type='page']"):
                if b.text.strip():
                    _layout_paragraph(eng, b, box, f"§{n_p}")
                eng.new_page()
                continue
            _layout_paragraph(eng, b, box, f"§{n_p}")
        else:
            n_t += 1
            _layout_table(eng, b, box, f"T{n_t}")
    if footer:  # pied de page en bas de la dernière page
        _layout_blocks(eng, footer, box, "pied ", eng.pages[-1],
                       page_h - _pt(sec.footer_distance, 36.0) - footer_h)
    return Document(id=doc_id or path.stem, source=source, split=split, pages=eng.pages)
