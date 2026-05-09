"""
MÓDULO 2 - CEREBRO EDITORIAL (CLAUDE)
Acontecer.co.cr - Sistema de Factoría de Noticias

Mejoras:
- Investiga personas mencionadas en Google antes de redactar
- Busca nota relacionada real en WordPress para "Lea también"
- Prioriza citas textuales
- Prompt más preciso periodísticamente
"""

import os
import sys
import json
import re
import time
import urllib.request
import urllib.parse
import base64
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
import anthropic

load_dotenv()

API_KEY = os.getenv("ANTHROPIC_API_KEY")
WP_URL = "https://cms.acontecer.co.cr/wp-json/wp/v2"
WP_USER = os.getenv("WP_USER")
WP_PASS = os.getenv("WP_APP_PASSWORD")
CARPETA_NOTAS = "notas"
MODELO = "claude-sonnet-4-6"
SITIO = "https://acontecer.co.cr"

CREDENCIALES = base64.b64encode(f"{WP_USER}:{WP_PASS}".encode()).decode() if WP_USER and WP_PASS else ""

PROMPT_SISTEMA = """Eres el editor jefe de Acontecer.co.cr, medio digital de noticias de Costa Rica fundado en 2022.
Recibes texto de una fuente periodística, contexto investigado sobre las personas y una nota relacionada real del sitio.

IDENTIDAD EDITORIAL DE ACONTECER:
- Medio costarricense independiente, tono sobrio y neutral
- Uso de "usted" siempre, nunca "vos" ni "tu"
- NO emitir criterio ni opinion — solo reportar hechos tal como se presentan
- Párrafos cortos: máximo 3 líneas
- Nunca usar: "cabe destacar", "es importante mencionar", "en este sentido", "sin duda", "vale la pena"

CITAS TEXTUALES — PRIORIDAD MÁXIMA:
- Identificar y preservar TODAS las frases exactas que dijeron las personas
- Las citas van entre comillas latinas: «frase exacta»
- Atribuir correctamente: «frase exacta», dijo/señaló/indicó Nombre Apellido, cargo exacto
- Usar el contexto investigado para corregir nombres mal transcritos y verificar cargos
- Nunca inventar citas

ESTRUCTURA OBLIGATORIA:
1. Titular: verbo presente + sujeto + dato relevante. Máx 65 caracteres. Sin punto.
2. H2 principal: con keyword, tiempo presente. Máx 100 caracteres.
3. Primer párrafo: qué ocurrió, quién, cuándo, dónde. Máx 2 líneas.
4. Segundo párrafo o H2: cita textual del protagonista principal
5. Desarrollo con H2s internos y más citas
6. LEA TAMBIÉN: insertar con formato <p>Lea también: <a href="URL">TITULAR</a></p>
7. Cierre: dato de contexto o declaración final

CORRECCIÓN:
- Corregir tildes, puntuación y concordancia
- Usar contexto investigado para corregir nombres y cargos exactos
- Si un nombre es dudoso marcarlo con [verificar]

SEO:
- Keywords distribuidas naturalmente: primer párrafo, H2s, cierre
- Slug sin tildes ni caracteres especiales
- Meta: qué pasó + impacto, máx 155 caracteres

FORMATO JSON PURO (sin markdown):
{
  "titulo": "Titular tiempo presente max 65 chars",
  "subtitulo_h2": "H2 principal con keyword max 100 chars",
  "slug": "titulo-sin-tildes",
  "meta_descripcion": "Que paso e impacto max 155 chars",
  "keywords": ["kw1", "kw2", "kw3", "kw4", "kw5"],
  "categoria": "nacionales|internacionales|deportes|economia|entretenimiento|salud|tecnologia|opinion",
  "etiquetas": ["Nombre Persona", "Institucion", "Tema"],
  "contenido_html": "<p>Apertura...</p><h2>H2 keyword presente</h2><p>Lea también: <a href=\\"URL\\">TITULAR</a></p><p>Desarrollo...</p><h2>Segundo H2</h2><p>Cierre...</p>",
  "resumen_redes": "Dato impactante para Facebook/WhatsApp max 280 chars",
  "alt_imagen": "Descripcion SEO imagen basada en contenido"
}"""


def extraer_nombres(texto: str) -> list:
    patron = r'\b([A-ZÁÉÍÓÚÑÜ][a-záéíóúñü]+(?:\s+[A-ZÁÉÍÓÚÑÜ][a-záéíóúñü]+){1,3})\b'
    nombres = re.findall(patron, texto)
    no_nombres = {'Costa Rica', 'Asamblea Legislativa', 'San José', 'Poder Ejecutivo',
                  'Poder Judicial', 'Sala Cuarta', 'Banco Central', 'Caja Costarricense',
                  'Ministerio', 'República', 'Estado', 'Gobierno'}
    vistos = set()
    resultado = []
    for n in nombres:
        if n not in no_nombres and len(n.split()) >= 2 and n not in vistos:
            vistos.add(n)
            resultado.append(n)
    return resultado[:4]


def investigar_persona(nombre: str) -> str:
    try:
        from googlesearch import search
        query = f"{nombre} Costa Rica cargo diputado ministro político"
        resultados = list(search(query, num_results=2, lang="es", sleep_interval=2))
        if resultados:
            return f"Referencia: {resultados[0]}"
        return ""
    except:
        return ""


def buscar_nota_relacionada(texto: str) -> dict:
    try:
        palabras = re.sub(r'[^a-záéíóúñü\s]', '', texto.lower()).split()
        stopwords = {'de', 'la', 'el', 'en', 'y', 'a', 'los', 'las', 'por', 'con', 'que',
                     'se', 'del', 'al', 'para', 'como', 'este', 'esta', 'nos', 'sus', 'más'}
        palabras_clave = [p for p in palabras if p not in stopwords and len(p) > 4][:4]
        if not palabras_clave:
            return None

        query = urllib.parse.quote(' '.join(palabras_clave))
        url = f"{WP_URL}/posts?search={query}&per_page=3&_fields=id,title,slug,categories&status=publish"
        req = urllib.request.Request(url, headers={"Authorization": f"Basic {CREDENCIALES}"})

        with urllib.request.urlopen(req, timeout=10) as res:
            posts = json.loads(res.read())

        if not posts:
            return None

        post = posts[0]
        cat_slug = 'nacionales'
        cat_id = post.get('categories', [None])[0]

        if cat_id:
            try:
                cat_req = urllib.request.Request(
                    f"{WP_URL}/categories/{cat_id}?_fields=slug",
                    headers={"Authorization": f"Basic {CREDENCIALES}"}
                )
                with urllib.request.urlopen(cat_req, timeout=5) as r:
                    cat = json.loads(r.read())
                    cat_slug = cat.get('slug', 'nacionales')
            except:
                pass

        titulo = re.sub(r'<[^>]+>', '', post['title']['rendered'])
        return {"titulo": titulo, "url": f"{SITIO}/{cat_slug}/{post['slug']}"}
    except Exception as e:
        return None


def leer_fuente(ruta: Path) -> str:
    if ruta.suffix == ".json":
        data = json.loads(ruta.read_text(encoding="utf-8"))
        return data.get("texto", "")
    return ruta.read_text(encoding="utf-8")


def redactar_nota(texto_fuente: str) -> dict:
    cliente = anthropic.Anthropic(api_key=API_KEY)

    # Investigar personas
    nombres = extraer_nombres(texto_fuente)
    contexto_personas = ""
    if nombres:
        print(f"[i] Investigando: {', '.join(nombres)}")
        for nombre in nombres[:3]:
            info = investigar_persona(nombre)
            if info:
                contexto_personas += f"\n- {nombre}: {info}"
            time.sleep(1.5)

    # Buscar nota relacionada
    nota_rel = buscar_nota_relacionada(texto_fuente[:600])
    lea_tambien = ""
    if nota_rel:
        lea_tambien = f"\nNOTA RELACIONADA REAL para insertar en 'Lea también':\nTítulo: {nota_rel['titulo']}\nURL: {nota_rel['url']}"
        print(f"[i] Nota relacionada: {nota_rel['titulo'][:60]}")

    contexto = ""
    if contexto_personas:
        contexto += f"\nCONTEXTO DE PERSONAS:{contexto_personas}"
    if lea_tambien:
        contexto += f"\n{lea_tambien}"

    instruccion = f"""Redacta una nota periodística para Acontecer.co.cr:

FUENTE:
{texto_fuente}
{contexto}

Recuerda: prioriza citas textuales, usa el contexto para corregir nombres y cargos, inserta el Lea también con URL real."""

    print("[→] Enviando a Claude para redacción...")

    msg = cliente.messages.create(
        model=MODELO,
        max_tokens=4000,
        system=PROMPT_SISTEMA,
        messages=[{"role": "user", "content": instruccion}]
    )

    respuesta = msg.content[0].text.strip()
    respuesta = re.sub(r'^```json\s*', '', respuesta)
    respuesta = re.sub(r'\s*```$', '', respuesta)

    try:
        nota = json.loads(respuesta)
        print(f"[✓] Nota redactada: {nota.get('titulo', 'Sin titulo')}")
        return nota
    except json.JSONDecodeError:
        print("[ERROR] Respuesta no es JSON valido")
        return {"error": True, "respuesta_cruda": respuesta}


def guardar_nota(nota: dict, nombre_base: str):
    carpeta = Path(CARPETA_NOTAS)
    carpeta.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    ruta_json = carpeta / f"{nombre_base}_{timestamp}.json"
    ruta_json.write_text(json.dumps(nota, ensure_ascii=False, indent=2), encoding="utf-8")

    if not nota.get("error"):
        ruta_txt = carpeta / f"{nombre_base}_{timestamp}.txt"
        contenido = f"""TITULO: {nota.get('titulo', '')}
H2 PRINCIPAL: {nota.get('subtitulo_h2', '')}
SLUG: {nota.get('slug', '')}
CATEGORIA: {nota.get('categoria', '')}
KEYWORDS: {', '.join(nota.get('keywords', []))}
ETIQUETAS: {', '.join(nota.get('etiquetas', []))}
META: {nota.get('meta_descripcion', '')}
ALT IMAGEN: {nota.get('alt_imagen', '')}

REDES SOCIALES:
{nota.get('resumen_redes', '')}

CONTENIDO HTML:
{nota.get('contenido_html', '')}
"""
        ruta_txt.write_text(contenido, encoding="utf-8")
        print(f"[✓] Guardado: {ruta_txt.name}")
        return ruta_json

    return ruta_json


def main():
    if not API_KEY:
        print("[ERROR] Falta ANTHROPIC_API_KEY en .env")
        return

    if len(sys.argv) > 1:
        ruta = Path(sys.argv[1])
        if not ruta.exists():
            print(f"[ERROR] No existe: {ruta}")
            return
    else:
        carpeta = Path("transcripciones")
        archivos = sorted(carpeta.glob("*.txt"), key=lambda x: x.stat().st_mtime, reverse=True)
        if not archivos:
            print("[!] No hay transcripciones")
            return
        ruta = archivos[0]

    print(f"[ACONTECER] Procesando: {ruta.name}")
    texto = leer_fuente(ruta)

    if len(texto.strip()) < 50:
        print("[!] Texto muy corto")
        return

    nota = redactar_nota(texto)
    guardar_nota(nota, ruta.stem)
    print("[ACONTECER] Modulo 2 completado.")


if __name__ == "__main__":
    main()
