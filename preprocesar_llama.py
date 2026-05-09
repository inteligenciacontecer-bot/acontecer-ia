"""
MÓDULO 2A - PREPROCESADOR LOCAL (Llama)
Acontecer.co.cr

Toma una transcripción de Whisper y la procesa con Llama 3.1 8B local
(vía LM Studio en http://localhost:1234).

Sale un resumen técnico estructurado que luego Claude convertirá en nota periodística.

Esto ahorra tokens de Claude y aprovecha la GPU local.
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
CARPETA_RESUMENES = "resumenes_llama"
# ──────────────────────────────────────────────────────────────────────────────

PROMPT_SISTEMA = """Eres un asistente de redacción periodística. Tu trabajo es procesar transcripciones crudas de audio en español para preparar el material que luego usará un editor humano.

TAREAS:
1. Corregir errores obvios de transcripción de Whisper (palabras mal escuchadas, repeticiones, muletillas)
2. Identificar cuántas voces hablan y separar el contenido por hablante si es posible
3. Extraer los hechos centrales: ¿qué pasó? ¿quién? ¿cuándo? ¿dónde? ¿por qué?
4. Identificar nombres propios, instituciones, fechas y cifras exactas
5. Eliminar contenido irrelevante (saludos, despedidas, charlas tangenciales)
6. NO inventes nada que no esté en la transcripción

FORMATO DE SALIDA (JSON puro, sin markdown):
{
  "tema_principal": "Resumen del tema central en una frase",
  "hablantes_detectados": número,
  "hechos_centrales": [
    "Hecho 1 con datos exactos",
    "Hecho 2 con datos exactos"
  ],
  "actores_principales": ["Nombre Persona", "Institución", "Cargo"],
  "datos_clave": {
    "fechas": ["fecha 1", "fecha 2"],
    "cifras": ["cifra 1 con contexto", "cifra 2 con contexto"],
    "lugares": ["lugar 1", "lugar 2"]
  },
  "citas_textuales": [
    {"hablante": "Nombre o 'Voz 1'", "cita": "Texto exacto entre comillas"}
  ],
  "contexto_adicional": "Cualquier información de fondo importante",
  "categoria_sugerida": "nacionales|internacionales|deportes|economia|entretenimiento|salud|tecnologia|opinion",
  "nota_calidad": "buena|media|baja - calidad del audio y claridad del contenido"
}

IMPORTANTE: Responde SOLO con el JSON. Sin explicaciones, sin markdown."""


def llamar_llama(texto: str) -> dict:
    payload = json.dumps({
        "model": MODELO,
        "messages": [
            {"role": "system", "content": PROMPT_SISTEMA},
            {"role": "user", "content": f"Procese esta transcripción:\n\n{texto}"}
        ],
        "temperature": 0.3,
        "max_tokens": 2000
    }).encode("utf-8")

    req = urllib.request.Request(
        LM_STUDIO_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    print("[→] Enviando a Llama local (LM Studio)...")
    try:
        with urllib.request.urlopen(req, timeout=300) as res:
            data = json.loads(res.read())
            respuesta = data["choices"][0]["message"]["content"].strip()

            # Limpiar markdown si lo agrega
            respuesta = re.sub(r'^```json\s*', '', respuesta)
            respuesta = re.sub(r'\s*```$', '', respuesta)

            try:
                return json.loads(respuesta)
            except json.JSONDecodeError:
                # Intentar extraer el JSON de la respuesta
                match = re.search(r'\{[\s\S]*\}', respuesta)
                if match:
                    return json.loads(match.group())
                print("[ERROR] Respuesta no es JSON válido")
                return {"error": True, "respuesta_cruda": respuesta}
    except Exception as e:
        print(f"[ERROR] Llama: {e}")
        return None


def leer_transcripcion(ruta: Path) -> str:
    if ruta.suffix == ".json":
        data = json.loads(ruta.read_text(encoding="utf-8"))
        return data.get("texto", "")
    return ruta.read_text(encoding="utf-8")


def guardar_resumen(resumen: dict, nombre_base: str) -> Path:
    carpeta = Path(CARPETA_RESUMENES)
    carpeta.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    ruta = carpeta / f"{nombre_base}_{timestamp}.json"
    ruta.write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
    return ruta


def main():
    # Buscar archivo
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

    print(f"[ACONTECER] Procesando: {ruta.name}")
    texto = leer_transcripcion(ruta)

    if len(texto.strip()) < 50:
        print("[!] Texto muy corto. Saltando.")
        return

    resumen = llamar_llama(texto)
    if not resumen:
        print("[ERROR] No se pudo procesar con Llama")
        return

    if resumen.get("error"):
        print("[!] Llama devolvió respuesta inválida")
        guardar_resumen(resumen, ruta.stem)
        return

    rutaSalida = guardar_resumen(resumen, ruta.stem)
    print(f"[✓] Resumen guardado: {rutaSalida}")
    print(f"\n[i] Tema: {resumen.get('tema_principal', 'N/A')}")
    print(f"[i] Categoría: {resumen.get('categoria_sugerida', 'N/A')}")
    print(f"[i] Calidad: {resumen.get('nota_calidad', 'N/A')}")


if __name__ == "__main__":
    main()
