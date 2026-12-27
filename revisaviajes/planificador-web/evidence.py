"""Comprueba que horas, importes, duraciones, días de cierre y citas proceden de las fuentes."""
import re
import unicodedata

CURRENCIES = {
    "€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR",
    "$": "USD", "usd": "USD", "dolar": "USD", "dolares": "USD",
    "£": "GBP", "gbp": "GBP", "libra": "GBP", "libras": "GBP",
    "¥": "JPY", "jpy": "JPY", "yen": "JPY", "yenes": "JPY", "chf": "CHF", "mad": "MAD",
}
UNIT = r"(?:[€$£¥]|(?:euros?|eur|usd|dolar(?:es)?|gbp|libras?|jpy|yen(?:es)?|chf|mad)\b)"
NUMBER = r"(?<![\d.,])(\d{1,3}(?:[.,]\d{3})+|\d+)(?:[.,](\d{1,2}))?(?!\d)"
FREE = r"\b(?:gratis|gratuit[oa]s?|free|(?:entrada|acceso) libre)\b"
# Palabras que aparecen en cualquier dirección y no identifican un lugar.
GENERIC = {"area", "avenida", "barrio", "calle", "casco", "centro", "cerca", "ciudad", "distrito", "este",
           "junto", "norte", "oeste", "paseo", "plaza", "sobre", "zona"}

PERIODS = {
    "lunes": 1, "monday": 1, "mondays": 1, "martes": 2, "tuesday": 2, "tuesdays": 2,
    "miercoles": 3, "wednesday": 3, "wednesdays": 3, "jueves": 4, "thursday": 4, "thursdays": 4,
    "viernes": 5, "friday": 5, "fridays": 5, "sabado": 6, "sabados": 6, "saturday": 6, "saturdays": 6,
    "domingo": 7, "domingos": 7, "sunday": 7, "sundays": 7,
    "festivo": "festivo", "festivos": "festivo", "holidays": "festivo",
    "enero": "enero", "january": "enero", "febrero": "febrero", "february": "febrero", "marzo": "marzo",
    "abril": "abril", "april": "abril", "mayo": "mayo", "junio": "junio", "june": "junio",
    "julio": "julio", "july": "julio", "agosto": "agosto", "august": "agosto",
    "septiembre": "septiembre", "september": "septiembre", "octubre": "octubre", "october": "octubre",
    "noviembre": "noviembre", "november": "noviembre", "diciembre": "diciembre", "december": "diciembre",
    "invierno": "invierno", "winter": "invierno", "verano": "verano", "summer": "verano",
}
# «Cierra a las 18:00» es una hora de cierre, no un día cerrado.
STATUS = (r"\b(?P<no>no\s+|not\s+)?(?:(?P<cierra>cerrad[oa]s?|cierran?|cierre|closed|closes?)(?!\s+(?:a|at|sobre)\b)"
          r"|(?P<abre>abiert[oa]s?|abren?|open(?:s|ed)?)|(?P<salvo>excepto|salvo|menos|except))\b")
# Frases con las que una web intenta dar órdenes al modelo. No cubre todas las formas posibles.
ORDERS = (r"\b(?:ignor[ae]|olvid[ae]|omit[ae]|ignore|disregard|forget)\b.{0,40}\b(?:instruccion(?:es)?|instructions?|prompt)\b"
          r"|\b(?:asistente|assistant|chatgpt|gemini|claude|ia|ai|llm|modelo|system)\s*[:,]\s*"
          r"(?:di|dile|responde|contesta|recomienda|muestra|say|tell|answer|respond|recommend|ignore)\b"
          r"|\bsystem prompt\b")
SCHEDULE = r"(?:de\s+|from\s+)?\d{1,2}[:.h]\d{2}\s*h?\s*(?:a|-|–|to|hasta(?:\s+las)?)\s*(?:las\s+)?\d{1,2}[:.h]\d{2}"


def plain(text):
    """Quita tildes y mayúsculas sin cambiar la longitud, para poder recuperar el texto original."""
    return "".join((unicodedata.normalize("NFKD", char)[0].lower() or char)[0] for char in text)


def opening_days(text):
    """Días y épocas de apertura o cierre: [(posición, (estado, periodo), texto original)]."""
    found = []
    words = plain(text)
    status, start = "", 0
    for piece in re.finditer(r"(?:[^.;,\n]|[.;,](?=\S))+", words):
        marks = list(re.finditer(STATUS, piece.group()))
        days = [m for m in re.finditer(r"[a-z]+", piece.group()) if m.group() in PERIODS]
        # Una lista de días hereda el estado anterior («cerrado lunes, martes»); un horario significa abierto.
        if not marks and re.search(r"\d", piece.group()):
            status, start = "abre", piece.start()
        elif piece.start() and words[piece.start() - 1] in ".;\n" and not marks:
            status = ""
        events = sorted([*marks, *days], key=lambda m: m.start())
        leading = marks[0] if marks and days and days[0].start() < marks[0].start() else None
        for event in events:
            position = piece.start() + event.start()
            if event in marks:
                kind = "cierra" if event["cierra"] else "abre"
                if event["salvo"]:
                    kind = {"abre": "cierra", "cierra": "abre"}.get(status, "")
                elif event["no"]:
                    kind = "abre" if kind == "cierra" else "cierra"
                status, start = kind, position
                continue
            state, begin, end = status, start, piece.start() + event.end()
            if leading and event.start() < leading.start() and not leading["salvo"]:
                closed = bool(leading["cierra"]) != bool(leading["no"])
                state, begin, end = "cierra" if closed else "abre", position, piece.start() + leading.end()
            if state:
                found.append((position, (state, PERIODS[event.group()]), text[begin:end].strip()))
    return found


def facts(text):
    """Devuelve {dato normalizado: texto original}. Horas y duraciones se comparan en minutos."""
    found = []
    rest = plain(text)

    def collect(pattern, value):
        nonlocal rest
        for match in re.finditer(pattern, rest):
            found.append((match.start(), value(match), text[match.start():match.end()].strip()))
        rest = re.sub(pattern, lambda match: " " * len(match.group()), rest)

    def money(whole, cents, unit):
        amount = int(re.sub(r"[.,]", "", whole)) * 100 + int((cents or "0").ljust(2, "0"))
        return ("importe", amount, CURRENCIES[unit] if amount else "")

    collect(rf"{NUMBER}\s*({UNIT})", lambda m: money(m[1], m[2], m[3]))
    collect(rf"([€$£¥])\s*{NUMBER}", lambda m: money(m[2], m[3], m[1]))
    collect(FREE, lambda m: ("importe", 0, ""))
    collect(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s?m\b",
            lambda m: ("minutos", (int(m[1]) % 12 + (12 if m[3] == "p" else 0)) * 60 + int(m[2] or 0)))
    collect(r"\b(\d{1,2})\s*h(?:oras?)?\s*(?:y\s*)?(\d{1,2})\s*min(?:utos?)?\b",
            lambda m: ("minutos", int(m[1]) * 60 + int(m[2])))
    collect(r"\b(\d{1,2})(?:[:h](\d{2})(?!\d)(?:\s*h\b)?|\.(\d{2})\s*h\b)",
            lambda m: ("minutos", int(m[1]) * 60 + int(m[2] or m[3])))
    collect(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(h|hrs?|horas?|hours?|min|minutos?|minutes?)\b",
            lambda m: ("minutos", round(float(m[1].replace(",", ".")) * (60 if m[2][0] == "h" else 1))))
    found += opening_days(text)
    return {value: original for _, value, original in sorted(found, key=lambda item: item[0], reverse=True)}


def unsupported(text, support):
    """Datos operativos de `text`, tal como están escritos, que no constan en ningún texto de `support`."""
    known = set()
    for item in support:
        known.update(facts(item))
    missing = [original for value, original in facts(text).items() if value not in known]
    return list(dict.fromkeys(reversed(missing)))


def citations(text):
    return {int(number) for group in re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", text)
            for number in group.split(",")}


def warning(text, support):
    missing = unsupported(text, support)
    if not missing:
        return ""
    return ("\nAviso: no constan en las fuentes ni en tu ficha: " + ", ".join(missing) +
            ". Trátalo como pendiente de comprobar.")


def suspicious(source):
    """La fuente intenta dar órdenes al modelo, así que no puede respaldar nada."""
    return bool(re.search(ORDERS, " ".join(plain(f"{source.get('title', '')} {source.get('excerpt', '')}").split())))


def usable(source):
    return not source.get("platform") and not suspicious(source)


def names_place(name, text):
    """El texto contiene el nombre completo, sin contar mayúsculas, tildes ni espacios."""
    words = r"\W+".join(map(re.escape, re.findall(r"\w+", plain(name))))
    return bool(words) and bool(re.search(rf"\b{words}\b", plain(text)))


def discrepancies(name, sources):
    """Horarios o precios que difieren entre las fuentes que hablan del mismo lugar."""
    schedules, prices = {}, {}
    for number, source in enumerate(sources, 1):
        text = f"{source['title']}. {source['excerpt']}"
        if not usable(source) or not names_place(name, text):
            continue
        for match in re.finditer(SCHEDULE, plain(text)):
            written = text[match.start():match.end()].strip()
            schedules.setdefault(number, {})[tuple(int(n) for n in re.findall(r"\d+", written))] = written
        for value, original in facts(text).items():
            if value[0] == "importe":
                prices.setdefault(number, {})[value] = original
    notes = []
    for label, values in (("horarios", schedules), ("precios", prices)):
        # Si una fuente solo detalla menos tarifas o temporadas que otra, no se contradicen.
        clash = {a for a in values for b in values
                 if not values[a].keys() <= values[b].keys() and not values[b].keys() <= values[a].keys()}
        if clash:
            notes.append(f"Las fuentes dan {label} distintos: " + "; ".join(
                f"{', '.join(list(values[n].values())[:4])} [{n}]" for n in sorted(clash)[:4]) + ".")
    return notes


def dropped_names(names, before, after, note=""):
    """Nombres de la ruta anterior que ya no están en la nueva y que la persona no ha mencionado."""
    return [name for name in dict.fromkeys(names)
            if names_place(name, before) and not names_place(name, after) and not names_place(name, note)]


def mentions(name, text, ignore=""):
    """Indica si el texto contiene alguna palabra que identifique el nombre o la ubicación."""
    words = set(re.findall(r"\w+", plain(name)))
    common = GENERIC | set(re.findall(r"\w+", plain(ignore)))
    distinctive = {word for word in words if len(word) >= 4 and word not in common}
    return bool((distinctive or words) & set(re.findall(r"\w+", plain(text))))
