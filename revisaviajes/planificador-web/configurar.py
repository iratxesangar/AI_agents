"""Guarda las claves en el .env local y comprueba que los proveedores responden."""
import getpass
import os

import app

KEYS = {
    "GEMINI_API_KEY": ("Gemini", "https://aistudio.google.com/api-keys"),
    "TAVILY_API_KEY": ("Tavily", "https://app.tavily.com/"),
}


def save(values):
    path = app.ROOT / ".env"
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    pending = dict(values)
    result = []
    for line in lines:
        name = app.env_entry(line)[0]
        if name in values:
            if name in pending:
                result.append(f"{name}={pending.pop(name)}")
        else:
            result.append(line)
    result += [f"{name}={value}" for name, value in pending.items()]
    temporary = path.with_name(".env.tmp")
    temporary.unlink(missing_ok=True)
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as output:
        output.write("\n".join(result) + "\n")
    temporary.replace(path)


def check():
    """Hace una consulta mínima a cada proveedor. Tavily descuenta un crédito gratuito."""
    if not app.providers_enabled:
        print("No se ha comprobado nada: las consultas están desactivadas. "
              "Añade --con-busqueda para comprobar las claves. Gasta un crédito de Tavily.")
        return False
    tests = {
        "GEMINI_API_KEY": lambda: app.gemini("Responde solo OK.", {"prueba": True}),
        "TAVILY_API_KEY": lambda: app.search("turismo Oporto"),
    }
    correct = True
    for name, (provider, url) in KEYS.items():
        if not app.config(name):
            print(f"✗ {provider}: falta la clave. Créala en {url}")
            correct = False
            continue
        try:
            tests[name]()
            print(f"✓ {provider}: responde correctamente.")
        except ValueError as exc:
            print(f"✗ {provider}: {exc}")
            correct = False
    return correct


def configure():
    print("Pega cada clave y pulsa Intro. No se verá en pantalla mientras la pegas.")
    print("Si dejas una en blanco, se conserva la que ya tengas.\n")
    values = {}
    for name, (provider, url) in KEYS.items():
        value = getpass.getpass(f"Clave de {provider} ({url}): ").strip()
        if value:
            values[name] = value
    if values:
        save(values)
        print("\nClaves guardadas en el archivo .env de esta carpeta.")
    if not app.providers_enabled:
        print("Claves sin comprobar, porque las consultas están desactivadas.")
        return True
    print("Comprobando la conexión…")
    return check()
