const { Client, LocalAuth } = require('whatsapp-web.js');
const qrcode = require('qrcode-terminal');
const { exec } = require('child_process');
const path = require('path');
const fs = require('fs');
const https = require('https');

const CHAT_KEYWORD = 'notas automaticas';
const CARPETA_AUDIOS = path.join(__dirname, 'audios');
const CARPETA_TRANSCRIPCIONES = path.join(__dirname, 'transcripciones');
const CARPETA_LIMPIAS = path.join(__dirname, 'transcripciones_limpias');
const CARPETA_NOTAS = path.join(__dirname, 'notas');
const CARPETA_IMAGENES = path.join(__dirname, 'imagenes');
const PYTHON = 'py -3.11';
const ENV_VARS = { ...process.env, PYTHONIOENCODING: 'utf-8' };

// Estado: última nota publicada
let ultimaNota = null;
let ultimoPostId = null;

[CARPETA_AUDIOS, CARPETA_TRANSCRIPCIONES, CARPETA_LIMPIAS, CARPETA_NOTAS, CARPETA_IMAGENES].forEach(f => {
  if (!fs.existsSync(f)) fs.mkdirSync(f, { recursive: true });
});

const client = new Client({
  authStrategy: new LocalAuth({ clientId: 'acontecer-bot' }),
  puppeteer: { headless: true, args: ['--no-sandbox'] }
});

client.on('qr', qr => {
  console.log('\n[ACONTECER] Escanee este QR:\n');
  qrcode.generate(qr, { small: true });
});

client.on('authenticated', () => console.log('[ACONTECER] Autenticado.'));

client.on('ready', () => {
  console.log('\n[ACONTECER] Bot conectado y listo.');
  console.log(`[ACONTECER] Escuchando: "${CHAT_KEYWORD}"\n`);
  console.log('[ACONTECER] Comandos disponibles: !estado, !publicar, !borrador, !ayuda\n');
});

client.on('message', async msg => {
  try {
    const tipo = msg.type;
    const chat = await msg.getChat();
    const nombreChat = (chat.name || '').toString();

    console.log(`[DEBUG] Chat: "${nombreChat}" | Tipo: ${tipo}`);

    if (!nombreChat.toLowerCase().includes(CHAT_KEYWORD)) return;

    console.log(`\n[→] Mensaje autorizado: ${tipo}`);

    // COMANDOS DE TEXTO
    if (tipo === 'chat') {
      await manejarComando(msg, chat);
      return;
    }

    // IMAGEN DESTACADA
    if (tipo === 'image') {
      await procesarImagenDestacada(msg, chat);
      return;
    }

    // AUDIO / VIDEO
    if (['audio', 'ptt', 'video'].includes(tipo)) {
      await procesarMedia(msg, chat);
      return;
    }

    // DOCUMENTO (PDF, Word)
    if (tipo === 'document') {
      await procesarDocumento(msg, chat);
      return;
    }

  } catch (err) {
    console.error('[ERROR] Mensaje:', err.message);
  }
});

// ─── COMANDOS ────────────────────────────────────────────────────────────────
async function manejarComando(msg, chat) {
  const texto = msg.body.trim();

  if (texto.startsWith('!ayuda') || texto.startsWith('!help')) {
    await chat.sendMessage(
      `*📋 Comandos disponibles:*\n\n` +
      `*Enviar contenido:*\n` +
      `• Audio/video → transcribe y redacta\n` +
      `• PDF/Word → extrae y redacta\n` +
      `• Imagen → imagen destacada de la última nota\n` +
      `• Texto largo (+200 caracteres) → redacta como comunicado\n\n` +
      `*Comandos:*\n` +
      `• !estado → estado de la última nota\n` +
      `• !publicar → publica el último borrador\n` +
      `• !borrador → mantiene como borrador\n` +
      `• !ayuda → muestra este menú`
    );
    return;
  }

  if (texto.startsWith('!estado')) {
    if (!ultimaNota) {
      await chat.sendMessage('ℹ️ No hay ninguna nota reciente procesada.');
    } else {
      await chat.sendMessage(
        `📰 *Última nota:*\n\n` +
        `*Título:* ${ultimaNota.titulo}\n` +
        `*Categoría:* ${ultimaNota.categoria}\n` +
        `*Keywords:* ${(ultimaNota.keywords || []).join(', ')}\n` +
        `*Estado:* ${ultimoPostId ? `Borrador en WP (ID: ${ultimoPostId})` : 'Solo local'}`
      );
    }
    return;
  }

  if (texto.startsWith('!publicar') && ultimoPostId) {
    const res = await cambiarEstadoWP(ultimoPostId, 'publish');
    if (res.ok) {
      await chat.sendMessage(`✅ *Nota publicada*\n\n🔗 ${res.link}`);
    } else {
      await chat.sendMessage('❌ Error al publicar. Revise el panel de WordPress.');
    }
    return;
  }

  // Texto largo = comunicado de prensa
  if (texto.length > 200) {
    await procesarTexto(msg, chat, texto);
  }
}

// ─── IMAGEN DESTACADA ─────────────────────────────────────────────────────────
async function procesarImagenDestacada(msg, chat) {
  try {
    if (!ultimoPostId) {
      await chat.sendMessage('⚠️ No hay ninguna nota reciente. Envíe primero un audio, video o documento.');
      return;
    }

    await chat.sendMessage('🖼️ Procesando imagen destacada...');
    const media = await msg.downloadMedia();
    if (!media) {
      await chat.sendMessage('❌ No se pudo descargar la imagen.');
      return;
    }

    const ext = media.mimetype.includes('png') ? 'png' : 'jpg';
    const ts = Date.now();
    const rutaImg = path.join(CARPETA_IMAGENES, `img_${ts}.${ext}`);
    fs.writeFileSync(rutaImg, Buffer.from(media.data, 'base64'));

    const altText = ultimaNota?.alt_imagen || ultimaNota?.titulo || 'Imagen destacada';
    const mediaId = await subirImagenWP(rutaImg, altText);

    if (!mediaId) {
      await chat.sendMessage('❌ Error subiendo imagen a WordPress.');
      return;
    }

    const res = await asignarImagenDestacada(ultimoPostId, mediaId);
    if (res) {
      await chat.sendMessage(`✅ *Imagen destacada asignada*\n\nAlt text: _${altText}_`);
    } else {
      await chat.sendMessage('❌ Error asignando imagen.');
    }
  } catch (err) {
    console.error('[ERROR] procesarImagenDestacada:', err.message);
    await chat.sendMessage('❌ Error procesando imagen.');
  }
}

// ─── PROCESAR AUDIO/VIDEO ─────────────────────────────────────────────────────
async function procesarMedia(msg, chat) {
  try {
    await chat.sendMessage('⏳ Recibido. Descargando archivo...');
    const media = await msg.downloadMedia();
    if (!media) { await chat.sendMessage('❌ No se pudo descargar.'); return; }

    const ext = (media.mimetype.split('/')[1] || 'mp4').split(';')[0];
    const ts = Date.now();
    const rutaAudio = path.join(CARPETA_AUDIOS, `audio_${ts}.${ext}`);
    fs.writeFileSync(rutaAudio, Buffer.from(media.data, 'base64'));

    await chat.sendMessage('🎙️ [1/4] Transcribiendo con Whisper...');
    const rutaTrans = await ejecutarPython('transcribir.py', rutaAudio, CARPETA_TRANSCRIPCIONES, '.txt', ts);
    if (!rutaTrans) { await chat.sendMessage('❌ Error en transcripción.'); return; }

    await chat.sendMessage('🧹 [2/4] Limpiando con Llama...');
    const rutaLimpia = await ejecutarPython('limpiar_transcripcion.py', rutaTrans, CARPETA_LIMPIAS, '.txt', ts);

    await chat.sendMessage('✍️ [3/4] Redactando con Claude...');
    const rutaNota = await ejecutarPython('redactar.py', rutaLimpia || rutaTrans, CARPETA_NOTAS, '.json', ts);
    if (!rutaNota) { await chat.sendMessage('❌ Error redactando.'); return; }

    const nota = JSON.parse(fs.readFileSync(rutaNota, 'utf8'));
    ultimaNota = nota;

    await chat.sendMessage('🌐 [4/4] Publicando borrador...');
    const res = await publicar(nota);
    ultimoPostId = res.id || null;

    await enviarResumenWhatsApp(chat, nota, res);
  } catch (err) {
    console.error('[ERROR] procesarMedia:', err.message);
    try { await chat.sendMessage(`❌ Error: ${err.message}`); } catch {}
  }
}

// ─── PROCESAR DOCUMENTO ───────────────────────────────────────────────────────
async function procesarDocumento(msg, chat) {
  try {
    await chat.sendMessage('📄 Documento recibido. Extrayendo texto...');
    const media = await msg.downloadMedia();
    if (!media) { await chat.sendMessage('❌ No se pudo descargar.'); return; }

    const mime = media.mimetype || '';
    let ext = 'pdf';
    if (mime.includes('wordprocessingml') || mime.includes('docx')) ext = 'docx';

    const ts = Date.now();
    const rutaDoc = path.join(CARPETA_AUDIOS, `doc_${ts}.${ext}`);
    fs.writeFileSync(rutaDoc, Buffer.from(media.data, 'base64'));

    const rutaTrans = await ejecutarPython('extraer_documento.py', rutaDoc, CARPETA_TRANSCRIPCIONES, '.txt', ts);
    if (!rutaTrans) { await chat.sendMessage('❌ No se pudo extraer texto.'); return; }

    await chat.sendMessage('🧹 Limpiando con Llama...');
    const rutaLimpia = await ejecutarPython('limpiar_transcripcion.py', rutaTrans, CARPETA_LIMPIAS, '.txt', ts);

    await chat.sendMessage('✍️ Redactando con Claude...');
    const rutaNota = await ejecutarPython('redactar.py', rutaLimpia || rutaTrans, CARPETA_NOTAS, '.json', ts);
    if (!rutaNota) { await chat.sendMessage('❌ Error redactando.'); return; }

    const nota = JSON.parse(fs.readFileSync(rutaNota, 'utf8'));
    ultimaNota = nota;

    await chat.sendMessage('🌐 Publicando borrador...');
    const res = await publicar(nota);
    ultimoPostId = res.id || null;

    await enviarResumenWhatsApp(chat, nota, res);
  } catch (err) {
    console.error('[ERROR] procesarDocumento:', err.message);
    try { await chat.sendMessage(`❌ Error: ${err.message}`); } catch {}
  }
}

// ─── PROCESAR TEXTO ───────────────────────────────────────────────────────────
async function procesarTexto(msg, chat, texto) {
  try {
    await chat.sendMessage('📝 Redactando nota...');
    const ts = Date.now();
    const ruta = path.join(CARPETA_TRANSCRIPCIONES, `comunicado_${ts}.txt`);
    fs.writeFileSync(ruta, texto, 'utf8');

    const rutaNota = await ejecutarPython('redactar.py', ruta, CARPETA_NOTAS, '.json', ts);
    if (!rutaNota) { await chat.sendMessage('❌ Error redactando.'); return; }

    const nota = JSON.parse(fs.readFileSync(rutaNota, 'utf8'));
    ultimaNota = nota;

    const res = await publicar(nota);
    ultimoPostId = res.id || null;

    await enviarResumenWhatsApp(chat, nota, res);
  } catch (err) {
    console.error('[ERROR] procesarTexto:', err.message);
  }
}

// ─── EJECUTAR PYTHON ──────────────────────────────────────────────────────────
function ejecutarPython(script, argumento, carpetaSalida, extension, antes) {
  return new Promise(resolve => {
    const cmd = `${PYTHON} "${path.join(__dirname, script)}" "${argumento}"`;
    console.log(`[CMD] ${cmd}`);
    exec(cmd, { cwd: __dirname, timeout: 600000, maxBuffer: 20 * 1024 * 1024, env: ENV_VARS }, (err, stdout, stderr) => {
      if (err) {
        console.error(`[ERR ${script}]`, err.message);
        resolve(null);
        return;
      }
      const archivos = fs.readdirSync(carpetaSalida)
        .filter(f => f.endsWith(extension))
        .map(f => ({ n: f, t: fs.statSync(path.join(carpetaSalida, f)).mtimeMs }))
        .filter(f => f.t >= antes - 1000)
        .sort((a, b) => b.t - a.t);
      resolve(archivos[0] ? path.join(carpetaSalida, archivos[0].n) : null);
    });
  });
}

// ─── PUBLICAR EN WORDPRESS ────────────────────────────────────────────────────
async function publicar(nota) {
  try {
    const { cred } = leerCredenciales();
    if (!cred) return { ok: false };

    const catId = await buscarCategoria(nota.categoria, cred);
    const tagIds = await buscarOCrearEtiquetas(nota.etiquetas || [], cred);

    // Insertar H2 principal antes del contenido
    const contenidoFinal = `<h2>${nota.subtitulo_h2 || ''}</h2>\n${nota.contenido_html || ''}`;

    const r = await fetch('https://cms.acontecer.co.cr/wp-json/wp/v2/posts', {
      method: 'POST',
      headers: { 'Authorization': `Basic ${cred}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title: nota.titulo,
        content: contenidoFinal,
        status: 'draft',
        slug: nota.slug,
        excerpt: nota.meta_descripcion,
        categories: catId ? [catId] : undefined,
        tags: tagIds.length ? tagIds : undefined
      })
    });

    if (r.ok) {
      const d = await r.json();
      console.log(`[✓] Publicado borrador ID: ${d.id}`);
      return { ok: true, link: d.link, id: d.id };
    }
    const errText = await r.text();
    console.error('[ERROR WP]', errText.slice(0, 300));
    return { ok: false };
  } catch (err) {
    console.error('[ERROR] publicar:', err.message);
    return { ok: false };
  }
}

async function cambiarEstadoWP(postId, estado) {
  try {
    const { cred } = leerCredenciales();
    const r = await fetch(`https://cms.acontecer.co.cr/wp-json/wp/v2/posts/${postId}`, {
      method: 'POST',
      headers: { 'Authorization': `Basic ${cred}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ status: estado })
    });
    if (r.ok) {
      const d = await r.json();
      return { ok: true, link: d.link };
    }
    return { ok: false };
  } catch { return { ok: false }; }
}

async function subirImagenWP(rutaImg, altText) {
  try {
    const { cred } = leerCredenciales();
    const imgData = fs.readFileSync(rutaImg);
    const ext = path.extname(rutaImg).slice(1);
    const mimeType = ext === 'png' ? 'image/png' : 'image/jpeg';

    const r = await fetch('https://cms.acontecer.co.cr/wp-json/wp/v2/media', {
      method: 'POST',
      headers: {
        'Authorization': `Basic ${cred}`,
        'Content-Type': mimeType,
        'Content-Disposition': `attachment; filename="imagen_${Date.now()}.${ext}"`,
        'Alt-Text': altText
      },
      body: imgData
    });

    if (r.ok) {
      const d = await r.json();
      console.log(`[✓] Imagen subida ID: ${d.id}`);
      return d.id;
    }
    return null;
  } catch (err) {
    console.error('[ERROR] subirImagenWP:', err.message);
    return null;
  }
}

async function asignarImagenDestacada(postId, mediaId) {
  try {
    const { cred } = leerCredenciales();
    const r = await fetch(`https://cms.acontecer.co.cr/wp-json/wp/v2/posts/${postId}`, {
      method: 'POST',
      headers: { 'Authorization': `Basic ${cred}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ featured_media: mediaId })
    });
    return r.ok;
  } catch { return false; }
}

function leerCredenciales() {
  const env = fs.readFileSync(path.join(__dirname, '.env'), 'utf8');
  const wpUser = env.match(/WP_USER=(.+)/)?.[1]?.trim();
  const wpPass = env.match(/WP_APP_PASSWORD=(.+)/)?.[1]?.trim();
  if (!wpUser || !wpPass) return { cred: null };
  return { cred: Buffer.from(`${wpUser}:${wpPass}`).toString('base64') };
}

async function buscarCategoria(slug, cred) {
  try {
    const r = await fetch(`https://cms.acontecer.co.cr/wp-json/wp/v2/categories?slug=${slug}`, {
      headers: { 'Authorization': `Basic ${cred}` }
    });
    const data = await r.json();
    return data[0]?.id || null;
  } catch { return null; }
}

async function buscarOCrearEtiquetas(etiquetas, cred) {
  const ids = [];
  for (const tag of etiquetas.slice(0, 10)) {
    try {
      const r = await fetch(`https://cms.acontecer.co.cr/wp-json/wp/v2/tags?search=${encodeURIComponent(tag)}`, {
        headers: { 'Authorization': `Basic ${cred}` }
      });
      const existentes = await r.json();
      const exact = existentes.find(t => t.name.toLowerCase() === tag.toLowerCase());
      if (exact) { ids.push(exact.id); continue; }
      const crear = await fetch('https://cms.acontecer.co.cr/wp-json/wp/v2/tags', {
        method: 'POST',
        headers: { 'Authorization': `Basic ${cred}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: tag })
      });
      const nuevo = await crear.json();
      if (nuevo.id) ids.push(nuevo.id);
    } catch {}
  }
  return ids;
}

async function enviarResumenWhatsApp(chat, nota, res) {
  const keywords = (nota.keywords || []).slice(0, 3).join(', ');
  if (res.ok) {
    await chat.sendMessage(
      `✅ *BORRADOR PUBLICADO*\n\n` +
      `📰 *${nota.titulo}*\n\n` +
      `📌 _${nota.subtitulo_h2 || ''}_\n\n` +
      `🏷️ Keywords: ${keywords}\n` +
      `📂 Categoría: ${nota.categoria}\n\n` +
      `🔗 ${res.link}\n\n` +
      `_Envíe una imagen para asignarla como imagen destacada_\n` +
      `_Use !publicar para publicarla o revísela primero_`
    );
  } else {
    await chat.sendMessage(
      `⚠️ *NOTA REDACTADA (sin publicar en WP)*\n\n` +
      `📰 *${nota.titulo}*\n\n` +
      `${nota.resumen_redes || ''}`
    );
  }
}

console.log('\n[ACONTECER] Iniciando bot de WhatsApp...\n');
client.initialize();
