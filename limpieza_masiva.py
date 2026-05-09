"""
MÓDULO LIMPIEZA MASIVA
Acontecer.co.cr

1. Fusiona etiquetas duplicadas o similares en WordPress
2. Detecta URLs caídas y busca contenido similar para recuperar

Sin tocar contenido ni diseño.
"""

import os
import json
import re
import time
import base64
import urllib.request
import urllib.parse
from dotenv import load_dotenv
from difflib import SequenceMatcher

load_dotenv()

WP_URL = "https://cms.acontecer.co.cr/wp-json/wp/v2"
WP_USER = os.getenv("WP_USER")
WP_PASS = os.getenv("WP_APP_PASSWORD")
CREDENCIALES = base64.b64encode(f"{WP_USER}:{WP_PASS}".encode()).decode()
SITIO = "https://acontecer.co.cr"

ARCHIVO_PROGRESO = "limpieza_progreso.json"

# ─── HELPERS ──────────────────────────────────────────────────────────────────

def wp_get(endpoint):
    url = f"{WP_URL}/{endpoint}"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Basic {CREDENCIALES}",
        "Content-Type": "application/json"
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.loads(res.read()), res.headers.get("X-WP-TotalPages", "1")
    except Exception as e:
        print(f"[ERROR GET] {e}")
        return None, "1"

def wp_post(endpoint, data):
    url = f"{WP_URL}/{endpoint}"
    payload = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={
        "Authorization": f"Basic {CREDENCIALES}",
        "Content-Type": "application/json"
    }, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.loads(res.read())
    except Exception as e:
        print(f"[ERROR POST] {e}")
        return None

def wp_delete(endpoint):
    url = f"{WP_URL}/{endpoint}?force=true"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Basic {CREDENCIALES}",
    }, method="DELETE")
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return True
    except:
        return False

def similitud(a, b):
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()

def normalizar(texto):
    texto = texto.lower().strip()
    texto = re.sub(r'[áàä]', 'a', texto)
    texto = re.sub(r'[éèë]', 'e', texto)
    texto = re.sub(r'[íìï]', 'i', texto)
    texto = re.sub(r'[óòö]', 'o', texto)
    texto = re.sub(r'[úùü]', 'u', texto)
    texto = re.sub(r'[^a-z0-9 ]', '', texto)
    return texto

# ─── MÓDULO 1: FUSIONAR ETIQUETAS ─────────────────────────────────────────────

def obtener_todas_etiquetas():
    todas = []
    pagina = 1
    while True:
        tags, total_pages = wp_get(f"tags?per_page=100&page={pagina}&orderby=count&order=desc")
        if not tags:
            break
        todas.extend(tags)
        if pagina >= int(total_pages):
            break
        pagina += 1
        time.sleep(0.3)
    return todas

def encontrar_duplicados(etiquetas):
    """Encuentra grupos de etiquetas similares"""
    grupos = []
    procesadas = set()

    for i, tag_a in enumerate(etiquetas):
        if tag_a['id'] in procesadas:
            continue

        grupo = [tag_a]
        norm_a = normalizar(tag_a['name'])

        for j, tag_b in enumerate(etiquetas):
            if i == j or tag_b['id'] in procesadas:
                continue

            norm_b = normalizar(tag_b['name'])

            # Duplicado exacto normalizado
            if norm_a == norm_b:
                grupo.append(tag_b)
                procesadas.add(tag_b['id'])
                continue

            # Muy similares (>85%)
            if similitud(norm_a, norm_b) > 0.85 and min(len(norm_a), len(norm_b)) > 4:
                grupo.append(tag_b)
                procesadas.add(tag_b['id'])

        if len(grupo) > 1:
            procesadas.add(tag_a['id'])
            grupos.append(grupo)

    return grupos

def fusionar_etiquetas(grupo):
    """Fusiona un grupo de etiquetas, manteniendo la que tiene más posts"""
    # La principal es la que tiene más posts
    principal = max(grupo, key=lambda t: t.get('count', 0))
    secundarias = [t for t in grupo if t['id'] != principal['id']]

    print(f"  [→] Fusionando en: '{principal['name']}' (ID:{principal['id']}, {principal.get('count',0)} posts)")

    for sec in secundarias:
        print(f"    [←] Absorbiendo: '{sec['name']}' (ID:{sec['id']}, {sec.get('count',0)} posts)")

        # Obtener posts de la etiqueta secundaria
        posts, total = wp_get(f"posts?tags={sec['id']}&per_page=100&_fields=id,tags")
        if posts:
            for post in posts:
                tags_actuales = post.get('tags', [])
                if principal['id'] not in tags_actuales:
                    tags_nuevos = [t for t in tags_actuales if t != sec['id']] + [principal['id']]
                else:
                    tags_nuevos = [t for t in tags_actuales if t != sec['id']]
                wp_post(f"posts/{post['id']}", {"tags": tags_nuevos})
                time.sleep(0.2)

        # Eliminar etiqueta secundaria
        wp_delete(f"tags/{sec['id']}")
        print(f"    [✓] Eliminada etiqueta '{sec['name']}'")
        time.sleep(0.3)

    return principal['id']

def limpiar_etiquetas():
    print("\n[LIMPIEZA] Módulo 1: Fusión de etiquetas duplicadas")
    print("[i] Obteniendo todas las etiquetas...")
    etiquetas = obtener_todas_etiquetas()
    print(f"[i] Total etiquetas: {len(etiquetas)}")

    print("[i] Buscando duplicados...")
    grupos = encontrar_duplicados(etiquetas)
    print(f"[i] Grupos duplicados encontrados: {len(grupos)}")

    if not grupos:
        print("[✓] No se encontraron duplicados.")
        return

    fusionadas = 0
    for i, grupo in enumerate(grupos):
        nombres = [t['name'] for t in grupo]
        print(f"\n[{i+1}/{len(grupos)}] Grupo: {nombres}")
        fusionar_etiquetas(grupo)
        fusionadas += 1
        time.sleep(0.5)

    print(f"\n[✓] Fusión completada. Grupos procesados: {fusionadas}")

# ─── MÓDULO 2: PÁGINAS CAÍDAS ─────────────────────────────────────────────────

def verificar_url(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}, method="HEAD")
        with urllib.request.urlopen(req, timeout=10) as res:
            return res.status
    except urllib.error.HTTPError as e:
        return e.code
    except:
        return 0

def obtener_urls_sitemap():
    """Obtiene todas las URLs del sitemap"""
    urls = []
    try:
        req = urllib.request.Request(f"{SITIO}/sitemap.xml", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as res:
            contenido = res.read().decode('utf-8')
            urls = re.findall(r'<loc>(https://acontecer\.co\.cr[^<]+)</loc>', contenido)
    except Exception as e:
        print(f"[ERROR sitemap] {e}")
    return urls

def buscar_nota_similar(slug_caido):
    """Busca en WordPress una nota con slug similar"""
    palabras = slug_caido.replace('-', ' ').split()
    if len(palabras) < 2:
        return None

    # Buscar por las primeras palabras relevantes
    query = ' '.join(palabras[:4])
    resultado, _ = wp_get(f"posts?search={urllib.parse.quote(query)}&per_page=3&_fields=id,slug,title,categories")

    if resultado and len(resultado) > 0:
        return resultado[0]
    return None

def analizar_urls_caidas():
    print("\n[LIMPIEZA] Módulo 2: Análisis de páginas caídas")

    progreso = cargar_progreso()
    urls_verificadas = set(progreso.get("urls_verificadas", []))

    print("[i] Obteniendo URLs del sitemap...")
    urls = obtener_urls_sitemap()
    print(f"[i] Total URLs en sitemap: {len(urls)}")

    caidas = []
    ok = 0
    errores = 0

    for i, url in enumerate(urls):
        if url in urls_verificadas:
            continue

        status = verificar_url(url)

        if status == 200:
            ok += 1
        elif status in [404, 301, 302, 0]:
            caidas.append({"url": url, "status": status})
            errores += 1
            print(f"  [!] {status}: {url}")

            # Buscar nota similar
            slug = url.split('/')[-1]
            similar = buscar_nota_similar(slug)
            if similar:
                cat_id = similar.get('categories', [None])[0]
                print(f"    [→] Similar encontrada: /{similar['slug']} — '{similar['title']['rendered'][:50]}'")
                caidas[-1]['similar'] = {
                    "slug": similar['slug'],
                    "titulo": similar['title']['rendered']
                }

        urls_verificadas.add(url)

        if i % 50 == 0:
            progreso["urls_verificadas"] = list(urls_verificadas)
            progreso["caidas"] = caidas
            guardar_progreso(progreso)
            print(f"  [i] Progreso: {i}/{len(urls)} | OK: {ok} | Caídas: {errores}")

        time.sleep(0.3)

    # Guardar reporte final
    progreso["urls_verificadas"] = list(urls_verificadas)
    progreso["caidas"] = caidas
    guardar_progreso(progreso)

    # Generar reporte
    reporte_path = "reporte_urls_caidas.json"
    with open(reporte_path, 'w', encoding='utf-8') as f:
        json.dump(caidas, f, ensure_ascii=False, indent=2)

    print(f"\n[✓] Análisis completado.")
    print(f"[i] URLs OK: {ok}")
    print(f"[i] URLs caídas: {len(caidas)}")
    print(f"[i] Reporte guardado en: {reporte_path}")

    return caidas

def cargar_progreso():
    if os.path.exists(ARCHIVO_PROGRESO):
        with open(ARCHIVO_PROGRESO, 'r') as f:
            return json.load(f)
    return {"urls_verificadas": [], "caidas": []}

def guardar_progreso(progreso):
    with open(ARCHIVO_PROGRESO, 'w') as f:
        json.dump(progreso, f)

# ─── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    print("\n[ACONTECER] Módulo de Limpieza Masiva")
    print("=" * 50)
    print("1. Fusionar etiquetas duplicadas")
    print("2. Analizar páginas caídas")
    print("3. Ambas tareas")
    print("=" * 50)

    opcion = input("¿Qué desea ejecutar? (1/2/3): ").strip()

    if opcion in ['1', '3']:
        limpiar_etiquetas()

    if opcion in ['2', '3']:
        analizar_urls_caidas()

    print("\n[ACONTECER] Proceso completado.")

if __name__ == "__main__":
    main()
