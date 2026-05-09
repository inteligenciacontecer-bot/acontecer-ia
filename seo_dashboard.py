"""
APP DE INTELIGENCIA SEO
Acontecer.co.cr

Dashboard web local para monitoreo SEO, análisis de competencia
y auditoría técnica del sitio.

Corre en: http://localhost:5000
"""

from flask import Flask, render_template_string, jsonify, request
import requests
from bs4 import BeautifulSoup
import json
import re
import time
import threading
from datetime import datetime
from collections import Counter
import urllib.request
import os

app = Flask(__name__)

# ─── CONFIGURACIÓN ───────────────────────────────────────────────────────────
SITIO_PROPIO = "https://acontecer.co.cr"
API_WP = "https://cms.acontecer.co.cr/wp-json/wp/v2"
COMPETIDORES = [
    {"nombre": "El Mundo CR", "url": "https://elmundo.cr"},
    {"nombre": "Informare", "url": "https://inforame.com"},
    {"nombre": "Delfino", "url": "https://delfino.cr"},
    {"nombre": "Cultura CR", "url": "https://culturacr.net"},
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
}
# ──────────────────────────────────────────────────────────────────────────────

# Cache de resultados
cache = {
    "auditoria": None,
    "competencia": None,
    "monitor": None,
    "ultima_actualizacion": None
}

# ─── FUNCIONES DE ANÁLISIS ────────────────────────────────────────────────────

def analizar_pagina(url):
    """Analiza una página y extrae datos SEO"""
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        soup = BeautifulSoup(r.text, 'html.parser')

        title = soup.find('title')
        meta_desc = soup.find('meta', attrs={'name': 'description'})
        h1s = soup.find_all('h1')
        h2s = soup.find_all('h2')
        imgs = soup.find_all('img')
        imgs_sin_alt = [img for img in imgs if not img.get('alt')]
        canonical = soup.find('link', attrs={'rel': 'canonical'})
        robots = soup.find('meta', attrs={'name': 'robots'})

        # Extraer keywords del texto
        texto = soup.get_text()
        palabras = re.findall(r'\b[a-záéíóúñü]{4,}\b', texto.lower())
        stopwords = {'para', 'como', 'pero', 'más', 'este', 'esta', 'esto', 'también', 'sobre', 'entre', 'hasta', 'desde', 'cuando', 'todo', 'todos', 'todas', 'hace', 'hizo', 'será', 'tiene', 'tienen', 'donde', 'aunque', 'según', 'cada', 'después', 'antes', 'mismo', 'través', 'durante', 'parte', 'solo', 'gran', 'bien', 'otros', 'otras'}
        keywords = [p for p in palabras if p not in stopwords]
        top_keywords = Counter(keywords).most_common(20)

        return {
            "url": url,
            "status": r.status_code,
            "title": title.text.strip() if title else None,
            "title_len": len(title.text.strip()) if title else 0,
            "meta_desc": meta_desc.get('content', '') if meta_desc else None,
            "meta_desc_len": len(meta_desc.get('content', '')) if meta_desc else 0,
            "h1_count": len(h1s),
            "h1_text": h1s[0].text.strip()[:100] if h1s else None,
            "h2_count": len(h2s),
            "imgs_total": len(imgs),
            "imgs_sin_alt": len(imgs_sin_alt),
            "canonical": canonical.get('href') if canonical else None,
            "robots": robots.get('content') if robots else None,
            "top_keywords": top_keywords,
            "load_time": r.elapsed.total_seconds(),
            "error": None
        }
    except Exception as e:
        return {"url": url, "error": str(e), "status": 0}


def auditar_sitio():
    """Audita las páginas principales del sitio propio"""
    paginas = [
        SITIO_PROPIO,
        f"{SITIO_PROPIO}/categoria/nacionales",
        f"{SITIO_PROPIO}/categoria/deportes",
        f"{SITIO_PROPIO}/categoria/economia",
        f"{SITIO_PROPIO}/nosotros",
        f"{SITIO_PROPIO}/contacto",
    ]

    # Obtener últimas 5 notas
    try:
        r = requests.get(f"{API_WP}/posts?per_page=5&_fields=slug,categories", timeout=10)
        posts = r.json()
        for post in posts:
            slug = post.get('slug')
            if slug:
                paginas.append(f"{SITIO_PROPIO}/nacionales/{slug}")
    except:
        pass

    resultados = []
    for url in paginas:
        print(f"[Auditoría] Analizando: {url}")
        resultado = analizar_pagina(url)
        resultados.append(resultado)
        time.sleep(1)

    return resultados


def analizar_competidor(competidor):
    """Analiza un competidor y extrae sus keywords principales"""
    try:
        r = requests.get(competidor['url'], headers=HEADERS, timeout=15)
        soup = BeautifulSoup(r.text, 'html.parser')

        # Extraer titulares
        titulares = []
        for tag in ['h1', 'h2', 'h3']:
            for el in soup.find_all(tag)[:10]:
                texto = el.text.strip()
                if len(texto) > 10:
                    titulares.append(texto)

        # Keywords
        texto_total = ' '.join(titulares)
        palabras = re.findall(r'\b[a-záéíóúñü]{4,}\b', texto_total.lower())
        stopwords = {'para', 'como', 'pero', 'más', 'este', 'esta', 'esto', 'también', 'sobre', 'entre', 'hasta', 'desde', 'cuando', 'todo', 'todos', 'todas', 'hace', 'hizo', 'será', 'tiene', 'tienen', 'donde', 'aunque', 'según', 'cada', 'después', 'antes', 'mismo', 'través', 'durante', 'parte', 'solo', 'gran', 'bien', 'otros', 'otras', 'costa', 'rica', 'costarricense'}
        keywords = [p for p in palabras if p not in stopwords]
        top_kw = Counter(keywords).most_common(15)

        return {
            "nombre": competidor['nombre'],
            "url": competidor['url'],
            "titulares": titulares[:8],
            "top_keywords": top_kw,
            "status": r.status_code,
            "load_time": r.elapsed.total_seconds(),
            "error": None
        }
    except Exception as e:
        return {"nombre": competidor['nombre'], "url": competidor['url'], "error": str(e)}


def monitorear_urls():
    """Verifica que las páginas principales estén activas"""
    urls = [
        SITIO_PROPIO,
        f"{SITIO_PROPIO}/categoria/nacionales",
        f"{SITIO_PROPIO}/sitemap.xml",
        f"{SITIO_PROPIO}/robots.txt",
        f"{API_WP}/posts?per_page=1",
    ]
    resultados = []
    for url in urls:
        try:
            inicio = time.time()
            r = requests.get(url, headers=HEADERS, timeout=10)
            tiempo = round(time.time() - inicio, 2)
            resultados.append({
                "url": url,
                "status": r.status_code,
                "ok": r.status_code == 200,
                "tiempo": tiempo,
                "hora": datetime.now().strftime("%H:%M:%S")
            })
        except Exception as e:
            resultados.append({
                "url": url,
                "status": 0,
                "ok": False,
                "tiempo": 0,
                "error": str(e),
                "hora": datetime.now().strftime("%H:%M:%S")
            })
        time.sleep(0.5)
    return resultados


# ─── RUTAS WEB ────────────────────────────────────────────────────────────────

HTML = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>SEO Intelligence - Acontecer.co.cr</title>
<style>
* { margin:0; padding:0; box-sizing:border-box; }
body { font-family: 'Segoe UI', sans-serif; background: #0f0f1a; color: #e0e0e0; }
.header { background: linear-gradient(135deg, #0000A2, #0a73ce); padding: 20px 30px; display:flex; justify-content:space-between; align-items:center; }
.header h1 { color: white; font-size: 22px; }
.header span { color: rgba(255,255,255,0.7); font-size: 13px; }
.nav { background: #1a1a2e; padding: 0 30px; display:flex; gap:4px; border-bottom: 1px solid #2a2a4e; }
.nav button { background: none; border: none; color: #888; padding: 14px 20px; cursor: pointer; font-size: 14px; border-bottom: 3px solid transparent; transition: all 0.2s; }
.nav button.active, .nav button:hover { color: #0a73ce; border-bottom-color: #0a73ce; }
.container { padding: 30px; max-width: 1400px; margin: 0 auto; }
.card { background: #1a1a2e; border-radius: 12px; padding: 24px; margin-bottom: 20px; border: 1px solid #2a2a4e; }
.card h2 { font-size: 16px; color: #0a73ce; margin-bottom: 16px; padding-bottom: 10px; border-bottom: 1px solid #2a2a4e; }
.grid-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; }
.grid-2 { display: grid; grid-template-columns: repeat(2, 1fr); gap: 20px; }
.stat { background: #0f0f1a; border-radius: 8px; padding: 16px; text-align: center; }
.stat .num { font-size: 32px; font-weight: 700; color: #0a73ce; }
.stat .label { font-size: 12px; color: #666; margin-top: 4px; }
.badge { display: inline-block; padding: 3px 10px; border-radius: 20px; font-size: 11px; font-weight: 600; }
.badge.ok { background: #0d3d1f; color: #4ade80; }
.badge.warn { background: #3d2d0d; color: #fbbf24; }
.badge.err { background: #3d0d0d; color: #f87171; }
.btn { background: #0a73ce; color: white; border: none; padding: 10px 20px; border-radius: 8px; cursor: pointer; font-size: 14px; font-weight: 600; }
.btn:hover { background: #0000A2; }
.btn.secondary { background: #2a2a4e; }
table { width: 100%; border-collapse: collapse; }
th { text-align: left; padding: 10px 14px; font-size: 12px; color: #888; text-transform: uppercase; border-bottom: 1px solid #2a2a4e; }
td { padding: 10px 14px; font-size: 13px; border-bottom: 1px solid #1f1f3a; vertical-align: top; }
tr:hover td { background: #0f0f1a; }
.kw-tag { display: inline-block; background: #0000A2; color: white; padding: 2px 8px; border-radius: 4px; font-size: 11px; margin: 2px; }
.loading { text-align: center; padding: 60px; color: #666; }
.url-short { max-width: 300px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #888; font-size: 12px; }
.tab { display: none; }
.tab.active { display: block; }
#status-bar { background: #0d3d1f; color: #4ade80; padding: 8px 30px; font-size: 12px; }
</style>
</head>
<body>
<div class="header">
  <h1>🔍 SEO Intelligence — Acontecer.co.cr</h1>
  <span id="last-update">Sin datos aún</span>
</div>
<div id="status-bar">✅ Sistema activo — Use los botones para analizar</div>
<div class="nav">
  <button class="active" onclick="showTab('monitor')">📡 Monitor</button>
  <button onclick="showTab('auditoria')">🔎 Auditoría SEO</button>
  <button onclick="showTab('competencia')">⚔️ Competencia</button>
  <button onclick="showTab('keywords')">🔑 Keywords</button>
</div>
<div class="container">

  <!-- MONITOR -->
  <div id="tab-monitor" class="tab active">
    <div class="card">
      <h2>📡 Monitor de Páginas</h2>
      <button class="btn" onclick="ejecutar('monitor')">▶ Verificar ahora</button>
      <div id="monitor-result" class="loading" style="margin-top:20px">Presione "Verificar ahora" para comenzar</div>
    </div>
  </div>

  <!-- AUDITORÍA -->
  <div id="tab-auditoria" class="tab">
    <div class="card">
      <h2>🔎 Auditoría SEO del Sitio</h2>
      <button class="btn" onclick="ejecutar('auditoria')">▶ Iniciar Auditoría</button>
      <p style="color:#666;font-size:12px;margin-top:8px">Analiza portada, categorías y últimas notas (~2 min)</p>
      <div id="auditoria-result" class="loading" style="margin-top:20px">Presione "Iniciar Auditoría" para comenzar</div>
    </div>
  </div>

  <!-- COMPETENCIA -->
  <div id="tab-competencia" class="tab">
    <div class="card">
      <h2>⚔️ Análisis de Competencia</h2>
      <button class="btn" onclick="ejecutar('competencia')">▶ Analizar Competidores</button>
      <p style="color:#666;font-size:12px;margin-top:8px">Analiza: El Mundo CR, Informare, Delfino, Cultura CR</p>
      <div id="competencia-result" class="loading" style="margin-top:20px">Presione "Analizar Competidores" para comenzar</div>
    </div>
  </div>

  <!-- KEYWORDS -->
  <div id="tab-keywords" class="tab">
    <div class="card">
      <h2>🔑 Oportunidades de Keywords</h2>
      <p style="color:#666;margin-bottom:16px">Keywords que usan los competidores y Acontecer puede atacar</p>
      <button class="btn" onclick="ejecutar('keywords')">▶ Analizar Oportunidades</button>
      <div id="keywords-result" class="loading" style="margin-top:20px">Primero ejecute el análisis de competencia</div>
    </div>
  </div>

</div>

<script>
function showTab(name) {
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.nav button').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  event.target.classList.add('active');
}

async function ejecutar(tipo) {
  const resultDiv = document.getElementById(tipo + '-result');
  resultDiv.innerHTML = '<div class="loading">⏳ Analizando... por favor espere</div>';
  document.getElementById('status-bar').style.background = '#3d2d0d';
  document.getElementById('status-bar').style.color = '#fbbf24';
  document.getElementById('status-bar').textContent = '⏳ Ejecutando análisis de ' + tipo + '...';
  
  try {
    const r = await fetch('/api/' + tipo, {method:'POST'});
    const data = await r.json();
    document.getElementById('last-update').textContent = 'Actualizado: ' + new Date().toLocaleTimeString('es-CR');
    document.getElementById('status-bar').style.background = '#0d3d1f';
    document.getElementById('status-bar').style.color = '#4ade80';
    document.getElementById('status-bar').textContent = '✅ Análisis completado';
    renderizar(tipo, data);
  } catch(e) {
    resultDiv.innerHTML = '<div style="color:#f87171;padding:20px">❌ Error: ' + e.message + '</div>';
    document.getElementById('status-bar').style.background = '#3d0d0d';
    document.getElementById('status-bar').style.color = '#f87171';
    document.getElementById('status-bar').textContent = '❌ Error en el análisis';
  }
}

function renderizar(tipo, data) {
  const div = document.getElementById(tipo + '-result');
  
  if (tipo === 'monitor') {
    const caidas = data.filter(d => !d.ok).length;
    let html = `<div class="grid-3" style="margin-bottom:20px">
      <div class="stat"><div class="num">${data.length}</div><div class="label">URLs verificadas</div></div>
      <div class="stat"><div class="num" style="color:${caidas?'#f87171':'#4ade80'}">${data.filter(d=>d.ok).length}</div><div class="label">Activas</div></div>
      <div class="stat"><div class="num" style="color:#f87171">${caidas}</div><div class="label">Caídas</div></div>
    </div>
    <table><tr><th>URL</th><th>Estado</th><th>Tiempo</th><th>Hora</th></tr>`;
    data.forEach(d => {
      html += `<tr>
        <td class="url-short">${d.url}</td>
        <td><span class="badge ${d.ok?'ok':'err'}">${d.status} ${d.ok?'OK':'ERROR'}</span></td>
        <td>${d.tiempo}s</td>
        <td>${d.hora}</td>
      </tr>`;
    });
    html += '</table>';
    div.innerHTML = html;
  }
  
  else if (tipo === 'auditoria') {
    let html = '<table><tr><th>Página</th><th>Título</th><th>Meta</th><th>H1</th><th>Imgs sin alt</th><th>Tiempo</th><th>Estado</th></tr>';
    data.forEach(d => {
      if (d.error) {
        html += `<tr><td class="url-short">${d.url}</td><td colspan="6" style="color:#f87171">❌ ${d.error}</td></tr>`;
        return;
      }
      const titleOk = d.title_len >= 30 && d.title_len <= 65;
      const metaOk = d.meta_desc_len >= 100 && d.meta_desc_len <= 155;
      const h1Ok = d.h1_count === 1;
      const altOk = d.imgs_sin_alt === 0;
      html += `<tr>
        <td class="url-short">${d.url.replace('https://acontecer.co.cr','')}</td>
        <td><span class="badge ${titleOk?'ok':'warn'}">${d.title_len} chars</span></td>
        <td><span class="badge ${metaOk?'ok':d.meta_desc_len?'warn':'err'}">${d.meta_desc_len} chars</span></td>
        <td><span class="badge ${h1Ok?'ok':'warn'}">${d.h1_count} H1</span></td>
        <td><span class="badge ${altOk?'ok':'warn'}">${d.imgs_sin_alt} sin alt</span></td>
        <td>${d.load_time}s</td>
        <td><span class="badge ${d.status===200?'ok':'err'}">${d.status}</span></td>
      </tr>`;
    });
    html += '</table>';
    div.innerHTML = html;
  }
  
  else if (tipo === 'competencia') {
    let html = '';
    data.forEach(comp => {
      if (comp.error) {
        html += `<div class="card"><h2>${comp.nombre}</h2><p style="color:#f87171">Error: ${comp.error}</p></div>`;
        return;
      }
      html += `<div class="card">
        <h2>⚔️ ${comp.nombre} <span style="font-size:12px;color:#666">${comp.url}</span></h2>
        <div class="grid-2">
          <div>
            <p style="font-size:12px;color:#888;margin-bottom:8px">TITULARES RECIENTES:</p>
            ${comp.titulares.map(t => `<p style="font-size:13px;padding:6px 0;border-bottom:1px solid #2a2a4e">${t}</p>`).join('')}
          </div>
          <div>
            <p style="font-size:12px;color:#888;margin-bottom:8px">TOP KEYWORDS:</p>
            ${comp.top_keywords.map(([kw, count]) => `<span class="kw-tag">${kw} (${count})</span>`).join('')}
          </div>
        </div>
      </div>`;
    });
    div.innerHTML = html;
  }
  
  else if (tipo === 'keywords') {
    let html = '<div style="color:#888;margin-bottom:16px;font-size:13px">Keywords más usadas por competidores — oportunidades para Acontecer</div>';
    data.forEach(item => {
      html += `<div class="card">
        <h2>🎯 ${item.competidor}</h2>
        <p style="font-size:12px;color:#888;margin-bottom:12px">Keywords que usa frecuentemente y Acontecer puede cubrir:</p>
        ${item.oportunidades.map(([kw, count]) => `<span class="kw-tag" style="background:#0d3d1f;color:#4ade80">${kw}</span>`).join('')}
      </div>`;
    });
    div.innerHTML = html;
  }
}
</script>
</body>
</html>"""


@app.route('/')
def index():
    return render_template_string(HTML)


@app.route('/api/monitor', methods=['POST'])
def api_monitor():
    resultado = monitorear_urls()
    cache['monitor'] = resultado
    return jsonify(resultado)


@app.route('/api/auditoria', methods=['POST'])
def api_auditoria():
    resultado = auditar_sitio()
    cache['auditoria'] = resultado
    return jsonify(resultado)


@app.route('/api/competencia', methods=['POST'])
def api_competencia():
    resultados = []
    for comp in COMPETIDORES:
        print(f"[Competencia] Analizando: {comp['nombre']}")
        resultado = analizar_competidor(comp)
        resultados.append(resultado)
        time.sleep(2)
    cache['competencia'] = resultados
    return jsonify(resultados)


@app.route('/api/keywords', methods=['POST'])
def api_keywords():
    if not cache.get('competencia'):
        return jsonify({"error": "Primero ejecute el análisis de competencia"})
    
    oportunidades = []
    for comp in cache['competencia']:
        if comp.get('error'):
            continue
        oportunidades.append({
            "competidor": comp['nombre'],
            "oportunidades": comp.get('top_keywords', [])[:10]
        })
    return jsonify(oportunidades)


if __name__ == '__main__':
    print("\n[ACONTECER SEO] Iniciando dashboard...")
    print("[ACONTECER SEO] Abra su navegador en: http://localhost:5000\n")
    app.run(host='0.0.0.0', port=5000, debug=False)
