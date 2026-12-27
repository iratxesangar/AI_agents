"""Comprueba que horas, importes, duraciones y citas proceden de las fuentes."""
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


def plain(text):
    """Quita tildes y mayúsculas sin cambiar la longitud, para poder recuperar el texto original."""
    return "".join((unicodedata.normalize("NFKD", char)[0].lower() or char)[0] for char in text)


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


def mentions(name, text, ignore=""):
    """Indica si el texto contiene alguna palabra que identifique el nombre o la ubicación."""
    words = set(re.findall(r"\w+", plain(name)))
    common = GENERIC | set(re.findall(r"\w+", plain(ignore)))
    distinctive = {word for word in words if len(word) >= 4 and word not in common}
    return bool((distinctive or words) & set(re.findall(r"\w+", plain(text))))
