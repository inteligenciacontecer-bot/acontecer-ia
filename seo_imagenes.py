"""
MÓDULO SEO IMÁGENES MASIVO
Acontecer.co.cr

Recorre todas las notas con imagen destacada y actualiza:
- Alt text optimizado con keyword principal
- Title de la imagen
- Caption (opcional)

Sin tocar el contenido ni diseño de las notas.
"""

import os
import json
import re
import time
import base64
import urllib.request
import urllib.parse
from dotenv import load_dotenv
import anthropic

load_dotenv()

# ─── CONFIGURACIÓN ───────────────────────────────────────────────────────────
API_KEY = os.getenv("ANTHROPIC_API_KEY")
WP_URL = "https://cms.acontecer.co.cr/wp-json/wp/v2"
WP_USER = os.getenv("WP_USER")
WP_PASS = os.getenv("WP_APP_PASSWORD")
MODELO = "claude-haiku-4-5-20251001"
PAUSA = 1
ARCHIVO_PROGRESO = "seo_imagenes_progreso.json"
# ──────────────────────────────────────────────────────────────────────────────

CREDENCIALES = base64.b64encode(f"{WP_USER}:{WP_PASS}".encode()).decode()

PROMPT_ALT = """Eres un experto en SEO de imágenes para medios de comunicación costarricenses.
Dado el título de una nota periodística, genera:

1. alt_text: Descripción concisa de la imagen que incluye la keyword principal. 
   Máximo 125 caracteres. Describe lo que probablemente muestra la imagen.
   Incluye el tema principal y contexto costarricense si aplica.
   
2. title: Título corto para la imagen. Máximo 60 caracteres. Similar al alt pero más conciso.

REGLAS:
- No usar "imagen de", "foto de", "fotografía de" al inicio
- Incluir keyword principal del tema
- En español, natural y descriptivo
- Nunca inventar personas específicas si no se sabe quiénes son

RESPONDE SOLO EN JSON:
{
  "alt_text": "Descripción optimizada SEO de la imagen",
  "title": "Título corto de la imagen"
}"""


def wp_request(endpoint, method="GET", data=None):
    url = f"{WP_URL}/{endpoint}"
    payload = json.dumps(data).encode("utf-8") if data else None
    headers = {
        "Authorization": f"Basic {CREDENCIALES}",
        "Content-Type": "application/json"
    }
    req = urllib.request.Request(url, data=payload, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.loads(res.read()), res.headers.get("X-WP-TotalPages", "1")
    except Exception as e:
        print(f"[ERROR WP] {e}")
        return None, "1"


def obtener_posts_con_imagen(pagina=1):
    endpoint = f"posts?page={pagina}&per_page=20&_fields=id,title,featured_media,excerpt&status=publish&has_password=false"
    resultado, total_pages = wp_request(endpoint)
    return resultado or [], total_pages


def obtener_total_pages():
    url = f"{WP_URL}/posts?per_page=20&status=publish"
    req = urllib.request.Request(url, headers={"Authorization": f"Basic {CREDENCIALES}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return int(res.headers.get("X-WP-TotalPages", "1"))
    except:
        return 1


def generar_alt_text(titulo):
    cliente = anthropic.Anthropic(api_key=API_KEY)
    titulo_limpio = re.sub(r'<[^>]+>', '', titulo).strip()

    try:
        msg = cliente.messages.create(
            model=MODELO,
            max_tokens=200,
            system=PROMPT_ALT,
            messages=[{"role": "user", "content": f"Nota: {titulo_limpio}"}]
        )
        respuesta = msg.content[0].text.strip()
        respuesta = re.sub(r'^```json\s*', '', respuesta)
        respuesta = re.sub(r'\s*```$', '', respuesta)
        return json.loads(respuesta)
    except Exception as e:
        print(f"[ERROR Claude] {e}")
        return None


def actualizar_imagen(media_id, alt_text, title):
    resultado, _ = wp_request(f"media/{media_id}", method="POST", data={
        "alt_text": alt_text,
        "title": title,
    })
    return resultado is not None


def cargar_progreso():
    if os.path.exists(ARCHIVO_PROGRESO):
        with open(ARCHIVO_PROGRESO, 'r') as f:
            return json.load(f)
    return {"procesados": [], "sin_imagen": [], "errores": [], "ultima_pagina": 1}


def guardar_progreso(progreso):
    with open(ARCHIVO_PROGRESO, 'w') as f:
        json.dump(progreso, f)


def main():
    if not API_KEY or not WP_USER or not WP_PASS:
        print("[ERROR] Faltan credenciales en .env")
        return

    print("\n[ACONTECER SEO IMÁGENES] Iniciando optimización...\n")

    total_paginas = obtener_total_pages()
    print(f"[i] Total páginas: {total_paginas}")

    progreso = cargar_progreso()
    procesados = set(progreso["procesados"])
    sin_imagen = set(progreso["sin_imagen"])
    errores = progreso["errores"]
    pagina_inicio = progreso["ultima_pagina"]

    print(f"[i] Ya procesadas: {len(procesados)} notas")
    print(f"[i] Continuando desde página: {pagina_inicio}\n")

    for pagina in range(pagina_inicio, total_paginas + 1):
        print(f"\n[→] Página {pagina}/{total_paginas}")
        posts, _ = obtener_posts_con_imagen(pagina)

        if not posts:
            continue

        for post in posts:
            post_id = post['id']
            media_id = post.get('featured_media', 0)
            titulo = post['title']['rendered']

            if post_id in procesados or post_id in sin_imagen:
                continue

            if not media_id:
                sin_imagen.add(post_id)
                continue

            titulo_limpio = re.sub(r'<[^>]+>', '', titulo).strip()
            print(f"  [→] #{post_id}: {titulo_limpio[:55]}...")

            seo = generar_alt_text(titulo)
            if not seo:
                errores.append(post_id)
                continue

            ok = actualizar_imagen(media_id, seo['alt_text'], seo['title'])

            if ok:
                procesados.add(post_id)
                print(f"  [✓] Alt: {seo['alt_text'][:60]}...")
            else:
                errores.append(post_id)
                print(f"  [!] Error actualizando imagen #{media_id}")

            time.sleep(PAUSA)

        progreso["procesados"] = list(procesados)
        progreso["sin_imagen"] = list(sin_imagen)
        progreso["errores"] = errores
        progreso["ultima_pagina"] = pagina
        guardar_progreso(progreso)

        print(f"  [i] Procesadas: {len(procesados)} | Sin imagen: {len(sin_imagen)}")
        time.sleep(2)

    print(f"\n[ACONTECER] Completado.")
    print(f"[i] Imágenes actualizadas: {len(procesados)}")
    print(f"[i] Sin imagen destacada: {len(sin_imagen)}")
    print(f"[i] Errores: {len(errores)}")


if __name__ == "__main__":
    main()
