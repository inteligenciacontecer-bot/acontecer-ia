"""
MÓDULO EXTRACTOR DE DOCUMENTOS
Acontecer.co.cr

Extrae texto de PDF y Word (.docx) para procesarlo como comunicado de prensa.
"""

import sys
from pathlib import Path
from datetime import datetime

CARPETA_TRANSCRIPCIONES = "transcripciones"

def extraer_pdf(ruta: Path) -> str:
    import pymupdf
    doc = pymupdf.open(str(ruta))
    texto = ""
    for pagina in doc:
        texto += pagina.get_text()
    doc.close()
    return texto.strip()

def extraer_docx(ruta: Path) -> str:
    from docx import Document
    doc = Document(str(ruta))
    return "\n".join(p.text for p in doc.paragraphs if p.text.strip())

def main():
    if len(sys.argv) < 2:
        print("[ERROR] Especifique un archivo")
        return

    ruta = Path(sys.argv[1])
    if not ruta.exists():
        print(f"[ERROR] No existe: {ruta}")
        return

    ext = ruta.suffix.lower()
    print(f"[ACONTECER] Extrayendo texto de: {ruta.name}")

    try:
        if ext == ".pdf":
            texto = extraer_pdf(ruta)
        elif ext in [".docx", ".doc"]:
            texto = extraer_docx(ruta)
        else:
            print(f"[ERROR] Formato no soportado: {ext}")
            return

        if len(texto.strip()) < 50:
            print("[ERROR] El documento está vacío o tiene muy poco texto")
            return

        carpeta = Path(CARPETA_TRANSCRIPCIONES)
        carpeta.mkdir(exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        nombre = ruta.stem + "_" + timestamp + ".txt"
        salida = carpeta / nombre
        salida.write_text(texto, encoding="utf-8")

        print(f"[✓] Texto extraído: {len(texto)} caracteres")
        print(f"[✓] Guardado en: {salida}")

    except Exception as e:
        print(f"[ERROR] {e}")

if __name__ == "__main__":
    main()
