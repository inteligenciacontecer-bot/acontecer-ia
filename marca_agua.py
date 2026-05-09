"""
MÓDULO MARCA DE AGUA
Acontecer.co.cr

Aplica el overlay/marca de agua de Acontecer sobre imágenes.
Recorta y ajusta siempre a 1296x700 píxeles.
"""

import sys
from pathlib import Path
from PIL import Image, ImageDraw
import os

# ─── CONFIGURACIÓN ───────────────────────────────────────────────────────────
LOGO_PATH = r"C:\Users\Carlos\Downloads\Imagenes Web Acontecer_20260508_173243_0000.png"
ANCHO_FINAL = 1296
ALTO_FINAL = 700
OPACIDAD_DEGRADADO = 200  # 0-255
ZONA_DEGRADADO = 0.52     # porcentaje de altura que cubre el degradado
# ──────────────────────────────────────────────────────────────────────────────


def recortar_centrado(img: Image.Image, ancho: int, alto: int) -> Image.Image:
    """Recorta la imagen centrada al tamaño exacto"""
    img_ancho, img_alto = img.size

    # Calcular escala para cubrir todo el área
    escala = max(ancho / img_ancho, alto / img_alto)
    nuevo_ancho = int(img_ancho * escala)
    nuevo_alto = int(img_alto * escala)

    img = img.resize((nuevo_ancho, nuevo_alto), Image.LANCZOS)

    # Recortar al centro
    x = (nuevo_ancho - ancho) // 2
    y = (nuevo_alto - alto) // 2
    img = img.crop((x, y, x + ancho, y + alto))

    return img


def aplicar_marca_agua(ruta_imagen: str, ruta_salida: str = None) -> str:
    ruta_imagen = Path(ruta_imagen)
    if not ruta_salida:
        ruta_salida = str(ruta_imagen.parent / f"wm_{ruta_imagen.stem}.jpg")

    # Abrir y ajustar imagen a 1296x700
    img = Image.open(ruta_imagen).convert("RGBA")
    img = recortar_centrado(img, ANCHO_FINAL, ALTO_FINAL)
    ancho, alto = img.size

    # Crear capa de degradado negro en la parte inferior
    degradado = Image.new("RGBA", (ancho, alto), (0, 0, 0, 0))
    draw = ImageDraw.Draw(degradado)

    zona = int(alto * ZONA_DEGRADADO)
    for y in range(zona):
        opacidad = int((y / zona) * OPACIDAD_DEGRADADO)
        draw.line(
            [(0, alto - zona + y), (ancho, alto - zona + y)],
            fill=(0, 0, 0, opacidad)
        )

    img = Image.alpha_composite(img, degradado)

    # Cargar overlay/logo
    if not Path(LOGO_PATH).exists():
        print(f"[!] No se encontró el logo en: {LOGO_PATH}")
        img.convert("RGB").save(ruta_salida, "JPEG", quality=92)
        return ruta_salida

    logo = Image.open(LOGO_PATH).convert("RGBA")

    # Redimensionar logo para cubrir todo el ancho
    logo_ancho_orig, logo_alto_orig = logo.size
    nuevo_ancho = ancho
    nuevo_alto = int(logo_alto_orig * (nuevo_ancho / logo_ancho_orig))

    logo = logo.resize((nuevo_ancho, nuevo_alto), Image.LANCZOS)

    # Posición: parte inferior centrada verticalmente en la zona del degradado
    pos_x = 0
    pos_y = alto - nuevo_alto

    # Si el logo es más alto que la imagen, recortarlo
    if nuevo_alto > alto:
        logo = logo.crop((0, nuevo_alto - alto, nuevo_ancho, nuevo_alto))
        pos_y = 0

    img.paste(logo, (pos_x, pos_y), logo)

    img.convert("RGB").save(ruta_salida, "JPEG", quality=92)
    print(f"[✓] Imagen procesada: {ANCHO_FINAL}x{ALTO_FINAL} | Guardada: {Path(ruta_salida).name}")
    return ruta_salida


def main():
    if len(sys.argv) < 2:
        print("Uso: py -3.11 marca_agua.py ruta_imagen.jpg [ruta_salida.jpg]")
        return

    ruta_entrada = sys.argv[1]
    ruta_salida = sys.argv[2] if len(sys.argv) > 2 else None

    if not Path(ruta_entrada).exists():
        print(f"[ERROR] No existe: {ruta_entrada}")
        return

    resultado = aplicar_marca_agua(ruta_entrada, ruta_salida)
    print(f"[✓] Listo: {resultado}")


if __name__ == "__main__":
    main()
