"""
MÓDULO SEO MASIVO
Acontecer.co.cr

Analiza todas las notas existentes en WordPress y les agrega:
- Keywords principales
- Meta descripción optimizada
- Etiquetas relevantes

Sin tocar el contenido, diseño ni estructura de las notas.
Procesa en lotes para no saturar la API de Claude.
"""

import os
import json
import re
import time
from dotenv import load_dotenv
import anthropic
import urllib.request
import urllib.parse
import base64

load_dotenv()

# ─── CONFIGURACIÓN ───────────────────────────────────────────────────────────
API_KEY = os.getenv("ANTHROPIC_API_KEY")
WP_URL = "https://cms.acontecer.co.cr/wp-json/wp/v2"
WP_USER = os.getenv("WP_USER")
WP_PASS = os.getenv("WP_APP_PASSWORD")
MODELO = "claude-haiku-4-5-20251001"  # Haiku es más barato para procesar en masa
LOTE = 5          # notas por lote
PAUSA = 3         # segundos entre lotes
ARCHIVO_PROGRESO = "seo_progreso.json"
# ──────────────────────────────────────────────────────────────────────────────

CREDENCIALES = base64.b64encode(f"{WP_USER}:{WP_PASS}".encode()).decode()

PROMPT_SEO = """Eres un experto en SEO periodístico para medios costarricenses.
Analiza el título y contenido de esta nota y genera:

1. 5 keywords principales (sustantivos específicos, nombres propios, temas)
2. Meta descripción SEO (máximo 155 caracteres, incluye la keyword principal, explica qué pasó)
3. 5-8 etiquetas (tags) con nombres propios, instituciones y temas clave

REGLAS:
- Keywords en español, específicas al contenido costarricense
- Meta descripción en tiempo presente o pasado reciente, sin clickbait
- Etiquetas: nombres de personas, instituciones, lugares, temas

RESPONDE SOLO EN JSON:
{
  "keywords": ["kw1", "kw2", "kw3", "kw4", "kw5"],
  "meta_descripcion": "Descripción SEO de 155 caracteres max",
  "etiquetas": ["Tag1", "Tag2", "Tag3", "Tag4", "Tag5"]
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
            return json.loads(res.read())
    except Exception as e:
        print(f"[ERROR WP] {e}")
        return None


def obtener_posts(pagina=1, por_pagina=20):
    endpoint = f"posts?page={pagina}&per_page={por_pagina}&_fields=id,title,content,excerpt,tags&status=publish"
    return wp_request(endpoint) or []


def obtener_total_posts():
    url = f"{WP_URL}/posts?per_page=1&status=publish"
    req = urllib.request.Request(url, headers={"Authorization": f"Basic {CREDENCIALES}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            total = res.headers.get("X-WP-TotalPages", "0")
            total_posts = res.headers.get("X-WP-Total", "0")
            return int(total_posts), int(total)
    except:
        return 0, 0


def analizar_con_claude(titulo, contenido):
    cliente = anthropic.Anthropic(api_key=API_KEY)
    texto_limpio = re.sub(r'<[^>]+>', '', contenido).strip()[:2000]
    
    prompt = f"Título: {titulo}\n\nContenido: {texto_limpio}"
    
    try:
        msg = cliente.messages.create(
            model=MODELO,
            max_tokens=500,
            system=PROMPT_SEO,
            messages=[{"role": "user", "content": prompt}]
        )
        respuesta = msg.content[0].text.strip()
        respuesta = re.sub(r'^```json\s*', '', respuesta)
        respuesta = re.sub(r'\s*```$', '', respuesta)
        return json.loads(respuesta)
    except Exception as e:
        print(f"[ERROR Claude] {e}")
        return None


def buscar_o_crear_tag(nombre):
    # Buscar tag existente
    nombre_encoded = urllib.parse.quote(nombre)
    resultado = wp_request(f"tags?search={nombre_encoded}")
    if resultado:
        exact = next((t for t in resultado if t['name'].lower() == nombre.lower()), None)
        if exact:
            return exact['id']
    
    # Crear nuevo tag
    nuevo = wp_request("tags", method="POST", data={"name": nombre})
    return nuevo.get('id') if nuevo else None


def actualizar_post_seo(post_id, seo_data, tags_actuales):
    # Obtener o crear IDs de tags
    tag_ids = list(tags_actuales)  # mantener los existentes
    for tag in seo_data.get("etiquetas", []):
        tag_id = buscar_o_crear_tag(tag)
        if tag_id and tag_id not in tag_ids:
            tag_ids.append(tag_id)

    resultado = wp_request(f"posts/{post_id}", method="POST", data={
        "tags": tag_ids,
        "excerpt": seo_data.get("meta_descripcion", ""),
        "meta": {
            "rank_math_focus_keyword": seo_data.get("keywords", [""])[0],
            "rank_math_description": seo_data.get("meta_descripcion", ""),
        }
    })
    return resultado is not None


def cargar_progreso():
    if os.path.exists(ARCHIVO_PROGRESO):
        with open(ARCHIVO_PROGRESO, 'r') as f:
            return json.load(f)
    return {"procesados": [], "errores": [], "ultima_pagina": 1}


def guardar_progreso(progreso):
    with open(ARCHIVO_PROGRESO, 'w') as f:
        json.dump(progreso, f)


def main():
    if not API_KEY or not WP_USER or not WP_PASS:
        print("[ERROR] Faltan credenciales en .env")
        return

    print("\n[ACONTECER SEO MASIVO] Iniciando optimización de notas...\n")

    total_posts, total_paginas = obtener_total_posts()
    print(f"[i] Total de notas: {total_posts} en {total_paginas} páginas")

    progreso = cargar_progreso()
    procesados = set(progreso["procesados"])
    errores = progreso["errores"]
    pagina_inicio = progreso["ultima_pagina"]

    print(f"[i] Ya procesadas: {len(procesados)} notas")
    print(f"[i] Continuando desde página: {pagina_inicio}\n")

    for pagina in range(pagina_inicio, total_paginas + 1):
        print(f"\n[→] Página {pagina}/{total_paginas}")
        posts = obtener_posts(pagina, 20)

        if not posts:
            print("[!] No hay posts en esta página")
            continue

        for post in posts:
            post_id = post['id']
            titulo = re.sub(r'<[^>]+>', '', post['title']['rendered'])

            if post_id in procesados:
                print(f"  [✓] #{post_id} ya procesado — omitiendo")
                continue

            print(f"  [→] #{post_id}: {titulo[:60]}...")

            contenido = post['content']['rendered']
            seo = analizar_con_claude(titulo, contenido)

            if not seo:
                print(f"  [!] Error Claude — omitiendo")
                errores.append(post_id)
                continue

            tags_actuales = post.get('tags', [])
            ok = actualizar_post_seo(post_id, seo, tags_actuales)

            if ok:
                procesados.add(post_id)
                print(f"  [✓] Actualizado — KW: {seo['keywords'][0]} | Meta: {seo['meta_descripcion'][:60]}...")
            else:
                errores.append(post_id)
                print(f"  [!] Error actualizando WP")

            time.sleep(0.5)

        progreso["procesados"] = list(procesados)
        progreso["errores"] = errores
        progreso["ultima_pagina"] = pagina
        guardar_progreso(progreso)

        print(f"  [i] Progreso guardado. Procesadas: {len(procesados)}/{total_posts}")
        time.sleep(PAUSA)

    print(f"\n[ACONTECER] SEO masivo completado.")
    print(f"[i] Procesadas: {len(procesados)}")
    print(f"[i] Errores: {len(errores)}")


if __name__ == "__main__":
    main()
