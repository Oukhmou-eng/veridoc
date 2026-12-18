"""Parseur Excel (.xlsx) : chaque cellule a une position naturelle (sa ligne, sa colonne).

- x vient de la colonne (largeurs de colonnes réelles du fichier), y de la ligne (hauteurs réelles) ;
- une feuille = une page ; les feuilles, lignes et colonnes masquées sont ignorées ;
- cellules fusionnées : le texte occupe toute la zone fusionnée (titre centré sur 5 colonnes…) ;
- le texte est celui affiché par le tableur : format des nombres (« 1 234,50 MAD », « 20 % », dates),
  alignement (nombres à droite), retour à la ligne, texte qui déborde sur les cases vides voisines ;
- chaque mot garde sa cellule source (Word.cell = "Feuille!C12") : dans l'interface, on surlignera
  la cellule au lieu d'une zone de page ;
- les formules sont lues avec leur VALEUR calculée (data_only=True). Si le fichier n'a jamais été
  ouvert dans un tableur (fichier créé par un programme), cette valeur manque : on calcule alors nous-mêmes
  les formules simples (+ - * /, SUM, ROUND, ABS, références de cellules).
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter, range_boundaries

from veridoc.schema import Document, Page, Word, normalize_bbox

DEFAULT_COL_W = 8.43  # en « caractères » Excel
CHAR_PX = 7.0  # 1 caractère Excel ≈ 7 pixels (police 11)
DEFAULT_ROW_H = 15.0  # en points
MIN_W, MIN_H = 595.0, 842.0  # une petite feuille reste « une page A4 » : pas d'étirement
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


# ------------------------------------------------------------------------------ texte affiché

def _fmt_decimal(x: float, decimals: int, thousands: bool) -> str:
    s = f"{abs(x):.{decimals}f}"
    ip, _, dp = s.partition(".")
    if thousands:
        groups = []
        while len(ip) > 3:
            groups.insert(0, ip[-3:])
            ip = ip[:-3]
        ip = " ".join([ip, *groups])
    return ("-" if x < 0 and float(s) != 0 else "") + ip + ("," + dp if dp else "")


def _fmt_date(value: date, fmt: str) -> str:
    f = re.sub(r"\[[^\]]*\]|\"[^\"]*\"", "", fmt.lower().split(";")[0])
    if "mmmm" in f:
        return f"{value.day} {MOIS[value.month - 1]} {value.year}"
    if f.startswith("yy"):  # format ISO par défaut (openpyxl…) : un tableur français affiche jj/mm/aaaa
        return value.strftime("%d/%m/%Y")
    sep = "-" if "-" in f else ("." if "." in f else "/")
    year = value.strftime("%y") if "yy" in f and "yyyy" not in f else value.strftime("%Y")
    return f"{value:%d}{sep}{value:%m}{sep}{year}"


def format_value(value, number_format: str | None = "General") -> str:
    """Valeur de cellule -> texte tel que le tableur l'affiche (conventions françaises)."""
    if value is None:
        return ""
    fmt = number_format or "General"
    if isinstance(value, datetime | date):
        return _fmt_date(value, fmt) if fmt != "General" else value.strftime("%d/%m/%Y")
    if isinstance(value, bool):
        return "oui" if value else "non"
    if isinstance(value, int | float):
        if fmt in ("General", "@"):
            if isinstance(value, int) or float(value).is_integer():
                return str(int(value))
            return _fmt_decimal(float(value), 2, True)
        parts = fmt.split(";")
        section = parts[1] if value < 0 and len(parts) > 1 else parts[0]
        if value < 0 and len(parts) > 1:
            value = -value if "-" in section else abs(value)
            if "-" in section:
                section = section.replace("-", "", 1)
                value = -abs(value)
        lits = re.findall(r'"([^"]*)"', section)  # textes entre guillemets : "MAD", " DH"…
        cur = re.findall(r"\[\$([^\]-]*)", section)  # [$€-40C]
        core = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.|_.|\*.', "", section)
        m = re.search(r"\.([0#]+)", core)
        decimals = len(m.group(1)) if m else 0
        thousands = bool(re.search(r"#[, ]##|0[, ]000|#,#", core))
        if "%" in core:
            return _fmt_decimal(float(value) * 100, decimals, False) + " %"
        num = _fmt_decimal(float(value), decimals, thousands)
        if "(" in core and ")" in core:
            num = f"({num})"
        symbols = [s.strip() for s in lits + cur if s.strip()] + [c for c in ("€", "$") if c in core]
        if not symbols:
            return num
        first_digit = re.search(r"[0#]", section)
        prefix = first_digit is not None and section.find(symbols[0]) != -1 and \
            section.find(symbols[0]) < first_digit.start()
        sym = " ".join(symbols)
        return f"{sym} {num}" if prefix else f"{num} {sym}"
    return str(value).strip()


def cell_text(value) -> str:
    """Texte d'une valeur sans format particulier (compatibilité)."""
    return format_value(value)


# ------------------------------------------------------------------------------ petites formules

_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|([A-Z]+[0-9]+(?::[A-Z]+[0-9]+)?)|([A-Z]+)\(|(\S))")


def _cells_in(ref: str) -> list[str]:
    if ":" not in ref:
        return [ref]
    c0, r0, c1, r1 = range_boundaries(ref)
    return [f"{get_column_letter(c)}{r}" for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]


class _Formula:
    """Évalue + - * / ( ), nombres, références, SUM / ROUND / ABS. Lève ValueError sinon."""

    def __init__(self, text: str, get):
        self.toks = []
        for m in _TOKEN.finditer(text.upper().replace("$", "").replace(";", ",")):
            num, ref, fn, op = m.groups()
            if num:
                self.toks.append(("num", float(num)))
            elif ref:
                self.toks.append(("ref", ref))
            elif fn:
                self.toks.append(("fn", fn))
            elif op:
                self.toks.append(("op", op))
        self.i, self.get = 0, get

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else ("end", None)

    def take(self):
        t = self.peek()
        self.i += 1
        return t

    def value(self) -> float:
        v = self.expr()
        if self.peek()[0] != "end":
            raise ValueError("formule")
        return v

    def expr(self):
        v = self.term()
        while self.peek() in (("op", "+"), ("op", "-")):
            v = v + self.term() if self.take()[1] == "+" else v - self.term()
        return v

    def term(self):
        v = self.unary()
        while self.peek() in (("op", "*"), ("op", "/")):
            v = v * self.unary() if self.take()[1] == "*" else v / self.unary()
        return v

    def unary(self):
        if self.peek() == ("op", "-"):
            self.take()
            return -self.unary()
        if self.peek() == ("op", "+"):
            self.take()
        return self.atom()

    def args(self):
        out = []
        while True:
            if self.peek()[0] == "ref" and ":" in self.peek()[1]:
                out.extend(self.get(c) for c in _cells_in(self.take()[1]))
            else:
                out.append(self.expr())
            t = self.take()
            if t == ("op", ")"):
                return out
            if t != ("op", ","):
                raise ValueError("formule")

    def atom(self):
        kind, val = self.take()
        if kind == "num":
            if self.peek() == ("op", "%"):  # 20% = 0,2
                self.take()
                return val / 100
            return val
        if kind == "ref":
            return self.get(val)
        if kind == "fn":
            a = self.args()
            if val == "SUM":
                return sum(a)
            if val == "ROUND":
                k = int(a[1]) if len(a) > 1 else 0
                return round(a[0] + (5e-10 if a[0] >= 0 else -5e-10), k)
            if val == "ABS":
                return abs(a[0])
            raise ValueError(val)
        if (kind, val) == ("op", "("):
            v = self.expr()
            if self.take() != ("op", ")"):
                raise ValueError("parenthèse")
            return v
        raise ValueError("formule")


def formula_values(path: str | Path) -> dict[str, dict[str, float]]:
    """{feuille: {coordonnée: valeur calculée}} pour chaque formule simple du fichier."""
    wb = load_workbook(str(path), data_only=False)
    out: dict[str, dict[str, float]] = {}
    for ws in wb.worksheets:
        memo: dict[str, float] = {}
        busy: set[str] = set()

        def get(coord: str, ws=ws, memo=memo, busy=busy) -> float:
            if coord in memo:
                return memo[coord]
            if coord in busy:
                raise ValueError("référence circulaire")
            busy.add(coord)
            v = ws[coord].value
            if isinstance(v, str) and v.startswith("="):
                v = _Formula(v[1:], get).value()
            busy.discard(coord)
            v = float(v) if isinstance(v, int | float) and not isinstance(v, bool) else 0.0
            memo[coord] = v
            return v

        vals = {}
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    try:
                        vals[cell.coordinate] = round(get(cell.coordinate), 9)
                    except (ValueError, ZeroDivisionError, IndexError, TypeError):
                        pass
        out[ws.title] = vals
    return out


# ------------------------------------------------------------------------------ positions

def _wrap(tokens: list[str], width_chars: float) -> list[list[str]]:
    lines: list[list[str]] = []
    cur: list[str] = []
    n = 0
    for t in tokens:
        if cur and n + 1 + len(t) > width_chars:
            lines.append(cur)
            cur, n = [], 0
        n += len(t) + (1 if cur else 0)
        cur.append(t)
    if cur:
        lines.append(cur)
    return lines


def parse_xlsx(path: str | Path, doc_id: str | None = None, split: str = "inference",
               source: str = "user") -> Document:
    path = Path(path)
    wb = load_workbook(str(path), data_only=True)
    computed = formula_values(path)
    pages = []
    for sheet_idx, ws in enumerate(wb.worksheets, start=1):
        if ws.sheet_state != "visible":
            continue
        max_col, max_row = ws.max_column, ws.max_row
        col_x = [0.0]
        for c in range(1, max_col + 1):
            dim = ws.column_dimensions.get(get_column_letter(c))
            width = dim.width if dim is not None and dim.width else DEFAULT_COL_W
            col_x.append(col_x[-1] + (0.0 if dim is not None and dim.hidden else width * CHAR_PX))
        row_y = [0.0]
        for r in range(1, max_row + 1):
            dim = ws.row_dimensions.get(r)
            height = dim.height if dim is not None and dim.height else DEFAULT_ROW_H
            row_y.append(row_y[-1] + (0.0 if dim is not None and dim.hidden else height))
        page_w, page_h = max(col_x[-1], MIN_W), max(row_y[-1], MIN_H)

        merged: dict[tuple[int, int], tuple[int, int, int, int]] = {}
        covered: set[tuple[int, int]] = set()
        for mr in ws.merged_cells.ranges:
            c0, r0, c1, r1 = mr.bounds
            merged[(r0, c0)] = (c0, r0, c1, r1)
            covered |= {(r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)} - {(r0, c0)}
        sheet_formulas = computed.get(ws.title, {})

        def filled(r: int, c: int, ws=ws, covered=covered) -> bool:
            return (r, c) in covered or ws.cell(row=r, column=c).value not in (None, "")

        raw: list[tuple[str, tuple[float, float, float, float], str]] = []
        for row in ws.iter_rows():
            for cell in row:
                r, c = cell.row, cell.column
                if (r, c) in covered or col_x[c] == col_x[c - 1] or row_y[r] == row_y[r - 1]:
                    continue
                value = cell.value
                if value is None:
                    value = sheet_formulas.get(cell.coordinate)
                text = format_value(value, cell.number_format)
                if not text:
                    continue
                c0, r0, c1, r1 = merged.get((r, c), (c, r, c, r))
                x0, x1 = col_x[c0 - 1], col_x[c1]
                y0, y1 = row_y[r0 - 1], row_y[r1]
                size = float(cell.font.sz or 11) if cell.font is not None and cell.font.sz else 11.0
                ch = CHAR_PX * size / 11.0
                is_number = isinstance(value, int | float | datetime | date) and not isinstance(value, bool)
                al = cell.alignment
                halign = (al.horizontal if al is not None else None) or ("right" if is_number else "left")
                tokens = text.split()
                wrap = bool(al is not None and al.wrap_text)
                lines = _wrap(tokens, max((x1 - x0) / ch - 1, 1)) if wrap else [tokens]
                if not wrap and halign in ("left", "general", "justify", "distributed", "fill"):
                    need = (len(text) + 1) * ch  # le texte déborde sur les cases vides à droite
                    cc = c1 + 1
                    while x1 - x0 < need and cc <= max_col and not filled(r, cc):
                        x1 = col_x[cc]
                        cc += 1
                line_h = (y1 - y0) / len(lines)
                ref = f"{ws.title}!{cell.coordinate}"
                for li, toks in enumerate(lines):
                    width = (sum(len(t) for t in toks) + len(toks) - 1) * ch
                    if halign == "right":
                        x = x1 - width - ch * 0.5
                    elif halign in ("center", "centerContinuous"):
                        x = x0 + (x1 - x0 - width) / 2
                    else:
                        x = x0 + ch * 0.5
                    x = max(x, x0)
                    ly0, ly1 = y0 + li * line_h, y0 + (li + 1) * line_h
                    for tok in toks:
                        w = len(tok) * ch
                        raw.append((tok, (x, ly0, x + w, ly1), ref))
                        x += w + ch
        # la page s'élargit si un texte déborde au-delà de la dernière colonne
        page_w = max([page_w] + [b[2] + CHAR_PX for _, b, _ in raw])
        words = [Word(text=t, bbox=normalize_bbox(*b, page_w, page_h), cell=ref) for t, b, ref in raw]
        pages.append(Page(number=sheet_idx, width=page_w, height=page_h, words=words))
    return Document(id=doc_id or path.stem, source=source, split=split, pages=pages)
