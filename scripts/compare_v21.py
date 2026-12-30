"""Compare les extracteurs sans résolution par libellés, sur les mêmes documents."""

import argparse
import json
from collections import Counter
from pathlib import Path

from eval_exam import ROOT, as_fields

from veridoc.agents.reader import read
from veridoc.extraction.assemble import merge_multiline
from veridoc.extraction.infer import Extractor
from veridoc.extraction.resolve import resolve_fields
from veridoc.extraction.second_opinion import second_opinion
from veridoc.schema import read_jsonl

KEYS = "INVOICE_NUMBER DATE DUE_DATE VENDOR_NAME CUSTOMER_NAME SUBTOTAL TAX TOTAL".split()
# Valeurs visibles des six cas distincts du lot public, jamais lues par l'entraînement.
PUBLIC = {
    "01_minimum": "FAC-2026-0342|2026-06-10|2026-07-10|Dupont Services SARL|Martin Industries SAS"
                  "|2340.00|449.15|2789.15",
    "06_avoir": "AV-2026-0027|2026-06-24||Dupont Services SARL|Martin Industries SAS|890.00|178.00|1068.00",
    "07_acompte": "FAC-2026-0338|2026-05-20|2026-05-20|Dupont Services SARL|Martin Industries SAS"
                  "|600.00|120.00|720.00",
    "08_autoliquidation": "FAC-2026-0351|2026-06-24|2026-07-24|Dupont Services SARL|Batiments Reunis SA"
                          "|3600.00|0.00|3600.00",
    "09_franchise": "2026-047|2026-06-15|2026-07-15|Claire Petit EI|Ecole de Musique Harmonie SARL"
                    "|400.00|0.00|400.00",
    "10_lintvoice_valide": "F2026-0042|2026-10-20|2026-11-19|Atelier Exemple SAS|Commune d'Exemple"
                           "|1025.00|205.00|1230.00",
}


def exam(extract, docs, references=None):
    hits = expected = extra = 0
    for doc, reference in zip(docs, references or docs, strict=True):
        fields = extract(doc)
        for page in reference.pages:
            gold = {(f.name, f.text) for f in merge_multiline(as_fields(page, [w.label for w in page.words]))}
            found = {(f.name, f.text) for f in fields if f.page == page.number}
            hits += len(gold & found)
            expected += len(gold)
            extra += len(found - gold)
    return {"ok": hits, "expected": expected, "extra": extra,
            "f1": round(2 * hits / (expected + hits + extra), 4)}


def public(extract, docs):
    hits, expected, extra = Counter(), Counter(), 0
    for stem, doc in docs.items():
        fields = extract(doc)
        for key, ref in zip(KEYS, PUBLIC[stem].split("|"), strict=True):
            values = [f.value for f in fields if f.name == key]
            extra += max(0, len(values) - int(bool(ref)))
            if ref:
                expected[key] += 1
                hits[key] += int(bool(values) and values[0] == ref)
    return {"ok": sum(hits.values()), "expected": sum(expected.values()), "extra": extra,
            "by_field": dict(hits)}


def reader(kind, version, resolved):
    primary = Extractor(ROOT / "runs" / ("v20" if version == "dual" else version) / kind / "best.pt")
    other = Extractor(ROOT / "runs/v21_mix" / kind / "best.pt") if version == "dual" else None

    def extract(doc):
        fields = merge_multiline(primary.extract(doc))
        if other:
            fields = second_opinion(doc, fields, lambda: merge_multiline(other.extract(doc)))
        return resolve_fields(doc, fields) if resolved else fields

    return extract


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Dossier Factures_Veridoc_sources_publiques")
    parser.add_argument("--out", type=Path, default=ROOT / "runs/v21/comparison.json")
    parser.add_argument("--versions", nargs="+", default=["v20", "v21"])
    parser.add_argument("--resolved", action="store_true")
    args = parser.parse_args()
    results = {}
    for kind, suffix in (("pdf", "fr"), ("word", "docx"), ("excel", "xlsx"), ("ocr", None)):
        docs = list(read_jsonl(ROOT / f"data/exam/exam-{suffix}.jsonl")) if suffix else []
        examples = {}
        if kind in ("pdf", "ocr"):
            ext = "pdf" if kind == "pdf" else "png"
            for stem in PUBLIC:
                path, = args.folder.rglob(f"{stem}.{ext}")
                examples[stem] = read(path)[1]
        for version in args.versions:
            ex = reader(kind, version, args.resolved)
            scores = {}
            if docs:
                scores["exam"] = exam(ex, docs)
            ocr_file = ROOT / "runs/v21/ocr_eval.jsonl"
            if kind == "ocr" and ocr_file.exists():
                refs = list(read_jsonl(ROOT / "data/exam/exam-fr.jsonl"))
                for doc in read_jsonl(ocr_file):
                    scores[doc.id] = exam(ex, [doc], refs)
            if examples:
                scores["public"] = public(ex, examples)
            results[f"{version}/{kind}"] = scores
            print(version, kind, scores)
    args.out.write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
