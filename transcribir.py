"""
MÓDULO 1 - TRANSCRIPTOR DE AUDIO
Acontecer.co.cr - Sistema de Factoría de Noticias
Usa faster-whisper en CPU (compatible con AMD 7600 XT vía CPU por ahora)
"""

import os
import sys
import json
from pathlib import Path
from datetime import datetime
from faster_whisper import WhisperModel

# ─── CONFIGURACIÓN ───────────────────────────────────────────────────────────
MODELO = "tiny"          # opciones: tiny, base, small, medium, large-v2
IDIOMA = "es"              # español
CARPETA_ENTRADA = "audios" # carpeta donde van los archivos de audio
CARPETA_SALIDA  = "transcripciones"  # carpeta donde se guardan los resultados
# ──────────────────────────────────────────────────────────────────────────────

def inicializar_modelo():
    print(f"\n[ACONTECER] Cargando modelo Whisper '{MODELO}'...")
    print("[ACONTECER] Primera vez puede tardar varios minutos (descarga del modelo)")
    modelo = WhisperModel(MODELO, device="cpu", compute_type="int8")
    print("[ACONTECER] Modelo listo.\n")
    return modelo

def transcribir_archivo(modelo, ruta_audio: Path) -> dict:
    print(f"[→] Transcribiendo: {ruta_audio.name}")
    inicio = datetime.now()

    segments, info = modelo.transcribe(
        str(ruta_audio),
        language=IDIOMA,
        beam_size=5,
        vad_filter=True,           # filtra silencios automáticamente
        vad_parameters=dict(min_silence_duration_ms=500),
    )

    texto_completo = ""
    segmentos_lista = []

    for seg in segments:
        texto_completo += seg.text + " "
        segmentos_lista.append({
            "inicio": round(seg.start, 2),
            "fin": round(seg.end, 2),
            "texto": seg.text.strip()
        })

    duracion = (datetime.now() - inicio).seconds
    texto_limpio = texto_completo.strip()

    print(f"[✓] Completado en {duracion}s — {len(texto_limpio)} caracteres\n")

    return {
        "archivo": ruta_audio.name,
        "idioma_detectado": info.language,
        "duracion_audio": round(info.duration, 1),
        "texto": texto_limpio,
        "segmentos": segmentos_lista,
        "fecha_proceso": datetime.now().isoformat()
    }

def guardar_resultado(resultado: dict, carpeta_salida: Path):
    nombre_base = Path(resultado["archivo"]).stem
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # Guardar texto plano (para copiar y pegar)
    ruta_txt = carpeta_salida / f"{nombre_base}_{timestamp}.txt"
    ruta_txt.write_text(resultado["texto"], encoding="utf-8")

    # Guardar JSON completo (con segmentos y metadatos)
    ruta_json = carpeta_salida / f"{nombre_base}_{timestamp}.json"
    ruta_json.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[✓] Guardado en:")
    print(f"    TXT:  {ruta_txt}")
    print(f"    JSON: {ruta_json}\n")

    return ruta_txt

def main():
    # Crear carpetas si no existen
    carpeta_entrada = Path(CARPETA_ENTRADA)
    carpeta_salida = Path(CARPETA_SALIDA)
    carpeta_entrada.mkdir(exist_ok=True)
    carpeta_salida.mkdir(exist_ok=True)

    # Si se pasa un archivo como argumento, procesar solo ese
    if len(sys.argv) > 1:
        archivos = [Path(sys.argv[1])]
    else:
        # Buscar todos los audios en la carpeta de entrada
        extensiones = [".mp3", ".mp4", ".wav", ".m4a", ".ogg", ".opus", ".webm"]
        archivos = [f for f in carpeta_entrada.iterdir() if f.suffix.lower() in extensiones]

    if not archivos:
        print(f"\n[!] No se encontraron audios en '{CARPETA_ENTRADA}/'")
        print(f"[!] Coloque archivos .mp3, .wav, .m4a, .mp4 en esa carpeta y vuelva a ejecutar.\n")
        return

    print(f"\n[ACONTECER] {len(archivos)} archivo(s) para transcribir")
    modelo = inicializar_modelo()

    for ruta in archivos:
        try:
            resultado = transcribir_archivo(modelo, ruta)
            guardar_resultado(resultado, carpeta_salida)
        except Exception as e:
            print(f"[ERROR] No se pudo transcribir {ruta.name}: {e}\n")

    print("[ACONTECER] Proceso completado.")

if __name__ == "__main__":
    main()
