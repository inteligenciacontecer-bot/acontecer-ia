"""
MÓDULO 2A - LIMPIADOR DE TRANSCRIPCIÓN (Llama local)
Acontecer.co.cr

Toma una transcripción cruda de Whisper y la limpia con Llama 3.1 8B local
(vía LM Studio). Devuelve la misma transcripción pero corregida, con tildes,
puntuación adecuada e identificando hablantes.

NO es un resumen — es la transcripción completa mejorada.
"""

import os
import sys
import json
import re
from pathlib import Path
from datetime import datetime
import urllib.request

# ─── CONFIGURACIÓN ───────────────────────────────────────────────────────────
LM_STUDIO_URL = "http://localhost:1234/v1/chat/completions"
MODELO = "meta-llama-3.1-8b-instruct"
CARPETA_TRANSCRIPCIONES = "transcripciones"
CARPETA_LIMPIAS = "transcripciones_limpias"
# ──────────────────────────────────────────────────────────────────────────────

PROMPT_SISTEMA = """Eres un asistente de redacción periodística para un medio costarricense.
Tu trabajo es limpiar transcripciones crudas de audio en español de Costa Rica.

TAREAS:
1. Corregir TODOS los errores ortográficos, tildes faltantes y puntuación
2. Corregir palabras mal escuchadas por Whisper usando el contexto (ej: "Epanto" → "del Cantón")
3. Eliminar muletillas innecesarias ("eh", "este", "verdad")
4. Identificar a los hablantes y marcarlos así: [Voz 1], [Voz 2], o por su nombre/cargo si se identifican
5. Separar el texto por hablante usando saltos de línea
6. Mantener TODA la información — no resumas, no acortes, no inventes
7. Conservar las cifras, fechas, nombres propios y citas exactas
8. Si hay palabras o nombres que suenan raros y no puedes corregir con certeza, déjelos entre [corchetes]

FORMATO DE SALIDA:
Devuelve únicamente el texto limpio, con saltos de línea separando a cada hablante. 
NO incluyas JSON, no incluyas explicaciones, no incluyas resúmenes. 
Solo la transcripción mejorada lista para que un periodista la use como fuente.

Ejemplo del formato esperado:

[Voz 1]: Texto del primer hablante con tildes correctas y puntuación adecuada.

[Voz 2]: Texto del segundo hablante."""


def llamar_llama(texto: str) -> str:
    payload = json.dumps({
        "model": MODELO,
        "messages": [
            {"role": "system", "content": PROMPT_SISTEMA},
            {"role": "user", "content": f"Limpie y mejore esta transcripción:\n\n{texto}"}
        ],
        "temperature": 0.2,
        "max_tokens": 8000
    }).encode("utf-8")

    req = urllib.request.Request(
        LM_STUDIO_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    print("[→] Enviando a Llama local (LM Studio)...")
    try:
        with urllib.request.urlopen(req, timeout=600) as res:
            data = json.loads(res.read())
            return data["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print(f"[ERROR] Llama: {e}")
        return None


def leer_transcripcion(ruta: Path) -> str:
    if ruta.suffix == ".json":
        data = json.loads(ruta.read_text(encoding="utf-8"))
        return data.get("texto", "")
    return ruta.read_text(encoding="utf-8")


def main():
    if len(sys.argv) > 1:
        ruta = Path(sys.argv[1])
        if not ruta.exists():
            print(f"[ERROR] No existe: {ruta}")
            return
    else:
        carpeta = Path(CARPETA_TRANSCRIPCIONES)
        archivos = sorted(carpeta.glob("*.txt"), key=lambda x: x.stat().st_mtime, reverse=True)
        if not archivos:
            print("[!] No hay transcripciones")
            return
        ruta = archivos[0]

    print(f"[ACONTECER] Limpiando: {ruta.name}")
    texto = leer_transcripcion(ruta)

    if len(texto.strip()) < 50:
        print("[!] Texto muy corto")
        return

    texto_limpio = llamar_llama(texto)
    if not texto_limpio:
        print("[ERROR] No se pudo limpiar con Llama")
        return

    carpeta = Path(CARPETA_LIMPIAS)
    carpeta.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    ruta_salida = carpeta / f"{ruta.stem}_limpia_{timestamp}.txt"
    ruta_salida.write_text(texto_limpio, encoding="utf-8")
    print(f"[✓] Transcripción limpia: {ruta_salida}")
    print(f"[i] Caracteres originales: {len(texto)} | limpios: {len(texto_limpio)}")


if __name__ == "__main__":
    main()
