"""Factures synthétiques directement au format lu par l'extracteur (texte et géométrie)."""

import random
from datetime import date, timedelta

from faker import Faker

from veridoc.schema import Document, Page, Word


def layouts(count, seed=21000):
    """Une famille de positions et d'ordres par gabarit, séparable par is_validation."""
    fake = Faker("fr_FR")
    fake.seed_instance(seed)
    for i in range(count):
        rng = random.Random(seed + i)
        template = i % 300
        style = random.Random(template)
        english = style.random() < 0.18
        flip = style.random() < 0.4
        reverse_dates = style.random() < 0.4
        stacked = style.random() < 0.26
        top = style.randrange(22, 95)
        gap = style.randrange(16, 24)
        left, right = style.randrange(38, 105), style.randrange(510, 590)
        page = Page(1, 1000, 1000)

        def put(x, y, text, field=None, width=390, h=12, *, rng=rng, page=page):
            tokens = text.split()
            unit = min(h * rng.uniform(0.62, 0.88), width / (len(text) + 1))
            for j, token in enumerate(tokens):
                label = ("I-" if j else "B-") + field if field else "O"
                end = x + max(1, round(unit * len(token)))
                page.words.append(Word(token, (x, y, end, y + h), label))
                x = end + round(unit)

        def caption(fr, en, *, english=english, rng=rng):
            return en if english else rng.choice(fr)

        issued = date(2021, 1, 1) + timedelta(days=rng.randrange(1800))
        due = issued + timedelta(days=rng.choice([0, 15, 30, 45, 60]))
        fmt = rng.choice(["%d/%m/%Y", "%d/%m/%Y", "%Y-%m-%d", "%d.%m.%Y"])
        credit = rng.random() < 0.12
        title = "AVOIR" if credit else caption(["FACTURE", "Facture", "FACTURE D'ACOMPTE"], "INVOICE")
        number = rng.choice(["AV-"] if credit else ["F", "FAC-", "FA/", "INV-", ""])
        number += f"{issued.year}-{rng.randint(1, 99999):04d}"
        put(left, top, title)
        put(left, top + gap, number, "INVOICE_NUMBER", h=18)
        dates = [(caption(["DATE D'ÉMISSION", "Date de facture", "Date", "Émise le"], "Invoice date"),
                  issued, "DATE")]
        if not credit:
            dates.append((caption(["Échéance", "DATE D'ÉCHÉANCE", "À régler avant le"], "Due date"),
                          due, "DUE_DATE"))
        if reverse_dates:
            dates.reverse()
        for j, (label, value, field) in enumerate(dates):
            put(right + 45, top + gap * j, label, width=165)
            put(820, top + gap * j, value.strftime(fmt), field, width=120)
        put(left, top + 3 * gap, f"Réf. commande : BC-{rng.randrange(100000)}")
        put(right, top + 3 * gap, f"Livré le : {(issued - timedelta(days=3)).strftime(fmt)}")
        if credit:
            put(left, top + 4 * gap, f"Facture d'origine : F{issued.year}-{rng.randrange(10000)}")

        parties = [("VENDOR", caption(["VENDEUR", "Fournisseur", "Émetteur", "Prestataire"], "FROM")),
                   ("CUSTOMER", caption(["ACHETEUR", "Client", "Facturé à", "Destinataire"], "BILL TO"))]
        if flip:
            parties.reverse()
        y = top + gap * 6
        for j, (role, label) in enumerate(parties):
            x = left if j == 0 or stacked else right
            start = y + (j * gap * 6 if stacked else rng.choice([0, 0, 0, gap]))
            put(x, start, label)
            company = rng.choice([fake.company(), fake.name(), fake.last_name() + " " + fake.last_name()])
            company += rng.choice(["", " SARL", " SAS", " EI", " Industries SA", " Services"])
            put(x, start + gap, company, role + "_NAME", h=14)
            put(x, start + 2 * gap, fake.street_address(), role + "_ADDRESS")
            put(x, start + 3 * gap, fake.postcode() + " " + fake.city(), role + "_ADDRESS")
            contact = rng.choice(["Contact : " + fake.name(), "TVA : FR" + fake.numerify("###########"),
                                  "Tél. : " + fake.phone_number()])
            put(x, start + 4 * gap, contact)
        y += (12 if stacked else 7) * gap
        columns = ("Article", "Qté", "P.U. HT", "TVA", "Net HT")
        for x, title in zip((left, 465, 605, 740, 835), columns, strict=True):
            put(x, y, title, width=90)

        def money(cents):
            return f"{cents / 100:,.2f}".replace(",", " ").replace(".", ",")

        bases = {}
        for j in range(rng.randint(1, 5)):
            y += gap
            price, qty = rng.randint(100, 99000), rng.randint(1, 25)
            rate = rng.choice([0, 10, 20, 20])
            bases[rate] = bases.get(rate, 0) + price * qty
            put(left - 25, y, str(j + 1))
            put(left, y, fake.sentence(nb_words=4), "ITEM_DESC", width=330)
            put(465, y, str(qty), "ITEM_QTY")
            put(510, y, rng.choice(["HUR", "Unité", "pcs", "h"]), width=65)
            put(605, y, money(price), "ITEM_UNIT_PRICE", width=108)
            put(740, y, f"{rate}%")
            put(835, y, money(price * qty), "ITEM_PRICE", width=115)
        y += 2 * gap
        subtotal = sum(bases.values())
        taxes = {r: (base * r + 50) // 100 for r, base in bases.items()}
        tax = sum(taxes.values())
        if rng.random() < 0.7:
            put(left, y, "Taux    Base imposable    Montant de TVA")
            for j, (r, base) in enumerate(bases.items(), 1):
                put(left, y + gap * j, f"{r}%")
                put(left + 100, y + gap * j, money(base))
                put(left + 260, y + gap * j, money(taxes[r]))
        totals = [(caption(["Total HT", "Total net", "Montant HT"], "Subtotal"), subtotal, "SUBTOTAL"),
                  (caption(["TVA", "Total TVA", "Montant TVA"], "Tax"), tax, "TAX"),
                  (caption(["Total TTC", "Montant TTC"], "Total"), subtotal + tax, "TOTAL")]
        for j, (label, value, field) in enumerate(totals):
            put(right, y + gap * j, label)
            put(810, y + gap * j, money(value), field, width=115)
        put(940, y + 2 * gap, rng.choice(["EUR", "MAD", "€", "USD"]), "CURRENCY")
        if rng.random() < 0.65:
            put(right, y + 3 * gap, "Net à payer")
            put(810, y + 3 * gap, money(subtotal + tax))
        page.words.sort(key=lambda w: (w.bbox[1], w.bbox[0]))
        yield Document(f"synth-layout-{template}-{seed+i}", "synthetic-layout", "train", [page])
