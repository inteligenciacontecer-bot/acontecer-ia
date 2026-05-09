const { Client, LocalAuth } = require('whatsapp-web.js');
const qrcode = require('qrcode-terminal');
const { exec, execSync } = require('child_process');
const path = require('path');
const fs = require('fs');

// ─── CONFIGURACIÓN ───────────────────────────────────────────────────────────
const CHAT_PRINCIPAL = 'notas automaticas';
const GRUPOS_PRENSA = [
  'prensa- medios pln',
  'prensa fraccion fa',
  'fraccion unidad 2026',
  'medios independientes',
  'coalicion agenda ciudadana',
  'chat de prensa',
  'claudia dobles',
];

const CARPETA_AUDIOS = path.join(__dirname, 'audios');
const CARPETA_TRANSCRIPCIONES = path.join(__dirname, 'transcripciones');
const CARPETA_LIMPIAS = path.join(__dirname, 'transcripciones_limpias');
const CARPETA_NOTAS = path.join(__dirname, 'notas');
const CARPETA_IMAGENES = path.join(__dirname, 'imagenes');
const CARPETA_DESCARGAS = path.join(__dirname, 'descargas');
const PYTHON = 'py -3.11';
const ENV_VARS = { ...process.env, PYTHONIOENCODING: 'utf-8' };

// Estado global
let ultimaNota = null;
let ultimoPostId = null;
let notaPendienteAprobacion = null;
let notasPendientesPrensaId = {};

[CARPETA_AUDIOS, CARPETA_TRANSCRIPCIONES, CARPETA_LIMPIAS, CARPETA_NOTAS, CARPETA_IMAGENES, CARPETA_DESCARGAS].forEach(f => {
  if (!fs.existsSync(f)) fs.mkdirSync(f, { recursive: true });
});
// ──────────────────────────────────────────────────────────────────────────────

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
  console.log(`[ACONTECER] Canal principal: "${CHAT_PRINCIPAL}"`);
  console.log(`[ACONTECER] Grupos de prensa monitoreados: ${GRUPOS_PRENSA.length}\n`);
});

client.on('message', async msg => {
  try {
    const tipo = msg.type;
    const chat = await msg.getChat();
    const nombreChat = (chat.name || '').toString().toLowerCase();

    console.log(`[DEBUG] Chat: "${chat.name}" | Tipo: ${tipo}`);

    // ─── CANAL PRINCIPAL ─────────────────────────────────────────────────────
    if (nombreChat.includes(CHAT_PRINCIPAL)) {
      await manejarCanalPrincipal(msg, chat, tipo);
      return;
    }

    // ─── GRUPOS DE PRENSA ─────────────────────────────────────────────────────
    const esGrensa = GRUPOS_PRENSA.some(g => nombreChat.includes(g));
    if (esGrensa) {
      await manejarGrupoPrensa(msg, chat, tipo, chat.name);
      return;
    }

  } catch (err) {
    console.error('[ERROR] Mensaje:', err.message);
  }
});

// ─── CANAL PRINCIPAL ─────────────────────────────────────────────────────────
async function manejarCanalPrincipal(msg, chat, tipo) {
  const texto = msg.body?.trim() || '';

  // COMANDOS
  if (tipo === 'chat') {
    await manejarComando(msg, chat, texto);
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

  // DOCUMENTO
  if (tipo === 'document') {
    await procesarDocumento(msg, chat);
    return;
  }
}

// ─── COMANDOS ────────────────────────────────────────────────────────────────
async function manejarComando(msg, chat, texto) {

  // URL de Facebook, Instagram, YouTube, TikTok
  if (/https?:\/\/(www\.)?(facebook|instagram|youtube|tiktok|fb\.watch|youtu\.be)/.test(texto)) {
    await procesarLinkSocial(msg, chat, texto);
    return;
  }

  // URL genérica de otra web
  if (/https?:\/\//.test(texto) && !texto.includes('acontecer.co.cr')) {
    await procesarUrlExterna(msg, chat, texto);
    return;
  }

  // Comandos de aprobación
  if (texto.toLowerCase().startsWith('!aprobar')) {
    await cmd_aprobar(chat);
    return;
  }

  if (texto.toLowerCase().startsWith('!publicar')) {
    await cmd_publicar(chat);
    return;
  }

  if (texto.toLowerCase().startsWith('!corregir')) {
    const instruccion = texto.replace(/^!corregir\s*/i, '').trim();
    await cmd_corregir(chat, instruccion);
    return;
  }

  if (texto.toLowerCase().startsWith('!si') || texto.toLowerCase().startsWith('!no')) {
    await cmd_respuesta_prensa(msg, chat, texto);
    return;
  }

  if (texto.toLowerCase().startsWith('!estado')) {
    await cmd_estado(chat);
    return;
  }

  if (texto.toLowerCase().startsWith('!ayuda') || texto.toLowerCase().startsWith('!help')) {
    await cmd_ayuda(chat);
    return;
  }

  // Texto largo = comunicado de prensa
  if (texto.length > 200) {
    await procesarTexto(msg, chat, texto);
  }
}

// ─── GRUPOS DE PRENSA ─────────────────────────────────────────────────────────
async function manejarGrupoPrensa(msg, chat, tipo, nombreGrupo) {
  const id = msg.id._serialized;

  // Preparar preview del contenido
  let preview = '';
  if (tipo === 'chat') {
    preview = msg.body?.slice(0, 200) || '';
    if (preview.length < 30) return; // Ignorar mensajes muy cortos
  } else if (['audio', 'ptt', 'video', 'document', 'image'].includes(tipo)) {
    preview = `[${tipo.toUpperCase()}] de ${nombreGrupo}`;
  } else {
    return;
  }

  // Guardar pendiente
  notasPendientesPrensaId[id] = { msg, chat, tipo, nombreGrupo, preview };

  // Preguntar al canal principal
  const chats = await client.getChats();
  const canalPrincipal = chats.find(c => c.name?.toLowerCase().includes(CHAT_PRINCIPAL));

  if (canalPrincipal) {
    await canalPrincipal.sendMessage(
      `📨 *Nuevo contenido en ${nombreGrupo}*\n\n` +
      `_${preview}_\n\n` +
      `¿Hago nota? Responda:\n` +
      `*!si ${id.slice(-8)}* → Procesar\n` +
      `*!no ${id.slice(-8)}* → Ignorar`
    );
  }
}

// ─── RESPUESTA A PRENSA ───────────────────────────────────────────────────────
async function cmd_respuesta_prensa(msg, chat, texto) {
  const partes = texto.split(' ');
  const cmd = partes[0].toLowerCase();
  const idCorto = partes[1];

  if (!idCorto) {
    await chat.sendMessage('⚠️ Especifique el ID. Ejemplo: !si abc12345');
    return;
  }

  // Buscar el pendiente
  const key = Object.keys(notasPendientesPrensaId).find(k => k.endsWith(idCorto));
  if (!key) {
    await chat.sendMessage('⚠️ No encontré ese contenido pendiente.');
    return;
  }

  if (cmd === '!no') {
    delete notasPendientesPrensaId[key];
    await chat.sendMessage('✅ Contenido ignorado.');
    return;
  }

  // Procesar
  const pendiente = notasPendientesPrensaId[key];
  delete notasPendientesPrensaId[key];
  await chat.sendMessage(`⏳ Procesando contenido de ${pendiente.nombreGrupo}...`);

  if (pendiente.tipo === 'chat') {
    await procesarTexto(pendiente.msg, chat, pendiente.msg.body);
  } else if (['audio', 'ptt', 'video'].includes(pendiente.tipo)) {
    await procesarMedia(pendiente.msg, chat);
  } else if (pendiente.tipo === 'document') {
    await procesarDocumento(pendiente.msg, chat);
  }
}

// ─── PROCESAR LINK SOCIAL (FB/IG/YT/TikTok) ──────────────────────────────────
async function procesarLinkSocial(msg, chat, url) {
  try {
    await chat.sendMessage('🔗 Descargando contenido del enlace...');
    const ts = Date.now();
    const rutaSalida = path.join(CARPETA_DESCARGAS, `social_${ts}`);

    // Descargar con yt-dlp
    const cmd = `${PYTHON} -m yt_dlp --write-info-json --skip-download --no-playlist -o "${rutaSalida}" "${url}" 2>&1`;
    
    execSync(cmd, { env: ENV_VARS, timeout: 60000 });

    // Leer el JSON con info del video/post
    const jsonFile = `${rutaSalida}.info.json`;
    if (!fs.existsSync(jsonFile)) {
      // Intentar descargar el video
      const cmdVideo = `${PYTHON} -m yt_dlp --no-playlist -o "${rutaSalida}.%(ext)s" "${url}" 2>&1`;
      execSync(cmdVideo, { env: ENV_VARS, timeout: 120000 });
      await chat.sendMessage('✍️ Generando nota del contenido...');
      
      // Sin metadata, usar solo la URL como fuente
      const textoFuente = `Contenido de: ${url}\nProcesar como nota periodística basada en el enlace.`;
      await procesarTexto(msg, chat, textoFuente);
      return;
    }

    const info = JSON.parse(fs.readFileSync(jsonFile, 'utf8'));
    const descripcion = info.description || '';
    const titulo = info.title || '';
    const canal = info.uploader || info.channel || '';

    const textoFuente = `Fuente: ${url}
Canal/Página: ${canal}
Título: ${titulo}
Descripción: ${descripcion}`;

    // Si hay video, transcribirlo también
    const videoFile = [`${rutaSalida}.mp4`, `${rutaSalida}.webm`].find(f => fs.existsSync(f));
    if (videoFile) {
      await chat.sendMessage('🎙️ Transcribiendo video...');
      const rutaTrans = await ejecutarPython('transcribir.py', videoFile, CARPETA_TRANSCRIPCIONES, '.txt', ts);
      if (rutaTrans) {
        const transcripcion = fs.readFileSync(rutaTrans, 'utf8');
        await procesarConClaude(chat, textoFuente + '\n\nTRANSCRIPCIÓN:\n' + transcripcion, ts);
        return;
      }
    }

    await chat.sendMessage('✍️ Generando nota...');
    await procesarConClaude(chat, textoFuente, ts);

  } catch (err) {
    console.error('[ERROR] procesarLinkSocial:', err.message);
    await chat.sendMessage('❌ Error descargando el enlace. Intente pegar el texto directamente.');
  }
}

// ─── PROCESAR URL EXTERNA ─────────────────────────────────────────────────────
async function procesarUrlExterna(msg, chat, url) {
  try {
    await chat.sendMessage('🌐 Extrayendo contenido de la URL...');
    const ts = Date.now();

    // Extraer texto con trafilatura
    const cmd = `${PYTHON} -c "import trafilatura; r=trafilatura.fetch_url('${url}'); t=trafilatura.extract(r,include_comments=False,include_tables=False); print(t or '')"`;
    
    const resultado = execSync(cmd, { env: ENV_VARS, timeout: 30000, encoding: 'utf8' });
    
    if (!resultado || resultado.trim().length < 100) {
      await chat.sendMessage('❌ No se pudo extraer contenido de esa URL.');
      return;
    }

    const textoFuente = `Fuente original: ${url}\n\nContenido a reescribir con enfoque periodístico de Acontecer:\n${resultado.slice(0, 4000)}`;
    
    await chat.sendMessage('✍️ Reescribiendo con enfoque editorial propio...');
    await procesarConClaude(chat, textoFuente, ts);

  } catch (err) {
    console.error('[ERROR] procesarUrlExterna:', err.message);
    await chat.sendMessage('❌ Error extrayendo la URL.');
  }
}

// ─── PROCESAR CON CLAUDE (núcleo central) ─────────────────────────────────────
async function procesarConClaude(chat, textoFuente, ts) {
  // Guardar texto como transcripción temporal
  const rutaTrans = path.join(CARPETA_TRANSCRIPCIONES, `fuente_${ts}.txt`);
  fs.writeFileSync(rutaTrans, textoFuente, 'utf8');

  const rutaNota = await ejecutarPython('redactar.py', rutaTrans, CARPETA_NOTAS, '.json', ts);
  if (!rutaNota) {
    await chat.sendMessage('❌ Error redactando con Claude.');
    return;
  }

  const nota = JSON.parse(fs.readFileSync(rutaNota, 'utf8'));
  if (nota.error) {
    await chat.sendMessage('❌ Claude no generó nota válida.');
    return;
  }

  ultimaNota = nota;
  notaPendienteAprobacion = { nota, rutaNota, ts };

  await enviarNotaParaAprobacion(chat, nota);
}

// ─── ENVIAR NOTA PARA APROBACIÓN ──────────────────────────────────────────────
async function enviarNotaParaAprobacion(chat, nota) {
  const preview = `✍️ *NOTA GENERADA — PENDIENTE APROBACIÓN*\n\n` +
    `📰 *${nota.titulo}*\n\n` +
    `📌 _${nota.subtitulo_h2 || ''}_\n\n` +
    `📂 Categoría: ${nota.categoria}\n` +
    `🏷️ Keywords: ${(nota.keywords || []).slice(0,3).join(', ')}\n` +
    `📝 Meta: ${nota.meta_descripcion || ''}\n\n` +
    `*Primeros párrafos:*\n${extraerTextoHtml(nota.contenido_html).slice(0, 300)}...\n\n` +
    `─────────────────\n` +
    `✅ *!aprobar* → Publicar borrador\n` +
    `✏️ *!corregir [instrucción]* → Corregir y reenviar\n` +
    `❌ *!descartar* → Ignorar`;

  await chat.sendMessage(preview);
}

function extraerTextoHtml(html) {
  return (html || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
}

// ─── COMANDOS DE APROBACIÓN ───────────────────────────────────────────────────
async function cmd_aprobar(chat) {
  if (!notaPendienteAprobacion) {
    await chat.sendMessage('⚠️ No hay nota pendiente de aprobación.');
    return;
  }
  const { nota } = notaPendienteAprobacion;
  await chat.sendMessage('🌐 Publicando borrador en WordPress...');
  const res = await publicar(nota);
  ultimoPostId = res.id || null;

  if (res.ok) {
    await chat.sendMessage(
      `✅ *BORRADOR PUBLICADO*\n\n📰 *${nota.titulo}*\n\n🔗 ${res.link}\n\n_Envíe una imagen para asignarla como destacada_`
    );
    notaPendienteAprobacion = null;
  } else {
    await chat.sendMessage('❌ Error publicando en WordPress.');
  }
}

async function cmd_publicar(chat) {
  if (!ultimoPostId) {
    await chat.sendMessage('⚠️ No hay nota reciente publicada.');
    return;
  }
  const res = await cambiarEstadoWP(ultimoPostId, 'publish');
  if (res.ok) {
    await chat.sendMessage(`✅ *Nota publicada*\n\n🔗 ${res.link}`);
  } else {
    await chat.sendMessage('❌ Error publicando.');
  }
}

async function cmd_corregir(chat, instruccion) {
  if (!notaPendienteAprobacion) {
    await chat.sendMessage('⚠️ No hay nota pendiente. Envíe contenido primero.');
    return;
  }
  if (!instruccion) {
    await chat.sendMessage('⚠️ Indique qué corregir. Ejemplo: !corregir cambiar el título a algo más directo');
    return;
  }

  await chat.sendMessage(`⏳ Corrigiendo: "${instruccion}"...`);

  const { nota } = notaPendienteAprobacion;
  const notaCorregida = await corregirConClaude(nota, instruccion);

  if (!notaCorregida) {
    await chat.sendMessage('❌ Error corrigiendo la nota.');
    return;
  }

  notaPendienteAprobacion.nota = notaCorregida;
  ultimaNota = notaCorregida;
  await enviarNotaParaAprobacion(chat, notaCorregida);
}

async function corregirConClaude(nota, instruccion) {
  const { default: Anthropic } = await import('anthropic');
  // Usar require en lugar de import dinámico
  return new Promise((resolve) => {
    const ts = Date.now();
    const textoCorreccion = `Tienes esta nota periodística en JSON:\n${JSON.stringify(nota, null, 2)}\n\nAplica esta corrección: ${instruccion}\n\nDevuelve el JSON completo corregido, sin markdown.`;
    const rutaCorreccion = path.join(CARPETA_TRANSCRIPCIONES, `correccion_${ts}.txt`);
    fs.writeFileSync(rutaCorreccion, textoCorreccion, 'utf8');

    const cmdCorreccion = `${PYTHON} -c "
import os, json, re, sys
from dotenv import load_dotenv
import anthropic
load_dotenv()
cliente = anthropic.Anthropic(api_key=os.getenv('ANTHROPIC_API_KEY'))
texto = open(r'${rutaCorreccion}', encoding='utf-8').read()
msg = cliente.messages.create(model='claude-sonnet-4-6', max_tokens=4000, messages=[{'role':'user','content':texto}])
r = msg.content[0].text.strip()
r = re.sub(r'^[^\`]*json\\s*', '', r)
r = re.sub(r'\\s*[^\`]*$', '', r)
print(r)
"`;

    exec(cmdCorreccion, { env: ENV_VARS, timeout: 60000, maxBuffer: 10*1024*1024 }, (err, stdout) => {
      if (err) { resolve(null); return; }
      try {
        resolve(JSON.parse(stdout.trim()));
      } catch { resolve(null); }
    });
  });
}

async function cmd_estado(chat) {
  if (!ultimaNota) {
    await chat.sendMessage('ℹ️ No hay ninguna nota reciente.');
    return;
  }
  await chat.sendMessage(
    `📊 *Estado actual:*\n\n` +
    `📰 ${ultimaNota.titulo}\n` +
    `📂 ${ultimaNota.categoria}\n` +
    `${ultimoPostId ? `🔗 Borrador ID: ${ultimoPostId}` : '⚠️ No publicada aún'}\n` +
    `${notaPendienteAprobacion ? '⏳ Pendiente de aprobación' : '✅ Aprobada'}`
  );
}

async function cmd_ayuda(chat) {
  await chat.sendMessage(
    `*📋 Comandos Acontecer Bot*\n\n` +
    `*Enviar contenido:*\n` +
    `• Audio/video → transcribe y redacta\n` +
    `• PDF/Word → extrae y redacta\n` +
    `• Link FB/IG/YT → descarga y redacta\n` +
    `• URL de web → extrae y reescribe\n` +
    `• Texto +200 chars → redacta como comunicado\n` +
    `• Imagen → imagen destacada de la última nota\n\n` +
    `*Aprobación:*\n` +
    `• !aprobar → publicar borrador\n` +
    `• !corregir [texto] → corregir y reenviar\n` +
    `• !publicar → publicar (pasar de borrador a publicado)\n\n` +
    `*Grupos de prensa:*\n` +
    `• !si [id] → procesar contenido sugerido\n` +
    `• !no [id] → ignorar\n\n` +
    `*Info:*\n` +
    `• !estado → estado de la última nota\n` +
    `• !ayuda → este menú`
  );
}

// ─── PROCESAR IMAGEN DESTACADA ────────────────────────────────────────────────
async function procesarImagenDestacada(msg, chat) {
  try {
    if (!ultimoPostId) {
      await chat.sendMessage('⚠️ No hay nota reciente. Envíe contenido primero.');
      return;
    }
    await chat.sendMessage('🖼️ Asignando imagen destacada...');
    const media = await msg.downloadMedia();
    if (!media) { await chat.sendMessage('❌ No se pudo descargar.'); return; }

    const ext = media.mimetype.includes('png') ? 'png' : 'jpg';
    const ts2 = Date.now();
    const rutaImgOriginal = path.join(CARPETA_IMAGENES, `img_${ts2}_orig.${ext}`);
    const rutaImgFinal = path.join(CARPETA_IMAGENES, `img_${ts2}_wm.jpg`);
    fs.writeFileSync(rutaImgOriginal, Buffer.from(media.data, 'base64'));

    // Aplicar marca de agua y recortar a 1296x700
    await chat.sendMessage('🎨 Aplicando marca de agua y ajustando dimensiones...');
    await new Promise(resolve => {
      const cmd = `${PYTHON} "C:\\acontecer-ia\\marca_agua.py" "${rutaImgOriginal}" "${rutaImgFinal}"`;
      exec(cmd, { env: ENV_VARS, timeout: 30000 }, (err) => {
        if (err) console.error('[ERROR marca_agua]', err.message);
        resolve();
      });
    });

    const rutaImgSubir = fs.existsSync(rutaImgFinal) ? rutaImgFinal : rutaImgOriginal;

    // Alt text con keywords de la nota
    const keywords = (ultimaNota?.keywords || []).slice(0, 3).join(', ');
    const altText = ultimaNota?.alt_imagen 
      ? `${ultimaNota.alt_imagen} | ${keywords}`
      : `${ultimaNota?.titulo || 'Acontecer.co.cr'} | ${keywords}`;
    
    const mediaId = await subirImagenWP(rutaImgSubir, altText);

    if (!mediaId) { await chat.sendMessage('❌ Error subiendo imagen.'); return; }

    const ok = await asignarImagenDestacada(ultimoPostId, mediaId);
    if (ok) {
      await chat.sendMessage(`✅ *Imagen asignada*\nAlt: _${altText}_`);
    } else {
      await chat.sendMessage('❌ Error asignando imagen.');
    }
  } catch (err) {
    console.error('[ERROR] imagen:', err.message);
  }
}

// ─── PROCESAR AUDIO/VIDEO ─────────────────────────────────────────────────────
async function procesarMedia(msg, chat) {
  try {
    await chat.sendMessage('⏳ Descargando archivo...');
    const media = await msg.downloadMedia();
    if (!media) { await chat.sendMessage('❌ No se pudo descargar.'); return; }

    const ext = (media.mimetype.split('/')[1] || 'mp4').split(';')[0];
    const ts = Date.now();
    const rutaAudio = path.join(CARPETA_AUDIOS, `audio_${ts}.${ext}`);
    fs.writeFileSync(rutaAudio, Buffer.from(media.data, 'base64'));

    await chat.sendMessage('🎙️ [1/3] Transcribiendo con Whisper...');
    const rutaTrans = await ejecutarPython('transcribir.py', rutaAudio, CARPETA_TRANSCRIPCIONES, '.txt', ts);
    if (!rutaTrans) { await chat.sendMessage('❌ Error transcribiendo.'); return; }

    await chat.sendMessage('🧹 [2/3] Limpiando con Llama...');
    const rutaLimpia = await ejecutarPython('limpiar_transcripcion.py', rutaTrans, CARPETA_LIMPIAS, '.txt', ts);

    await chat.sendMessage('✍️ [3/3] Redactando con Claude...');
    await procesarConClaude(chat, fs.readFileSync(rutaLimpia || rutaTrans, 'utf8'), ts);

  } catch (err) {
    console.error('[ERROR] media:', err.message);
    try { await chat.sendMessage(`❌ Error: ${err.message}`); } catch {}
  }
}

// ─── PROCESAR DOCUMENTO ───────────────────────────────────────────────────────
async function procesarDocumento(msg, chat) {
  try {
    await chat.sendMessage('📄 Extrayendo texto del documento...');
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
    await procesarConClaude(chat, fs.readFileSync(rutaLimpia || rutaTrans, 'utf8'), ts);

  } catch (err) {
    console.error('[ERROR] documento:', err.message);
    try { await chat.sendMessage(`❌ Error: ${err.message}`); } catch {}
  }
}

// ─── PROCESAR TEXTO ───────────────────────────────────────────────────────────
async function procesarTexto(msg, chat, texto) {
  try {
    await chat.sendMessage('✍️ Redactando nota...');
    const ts = Date.now();
    await procesarConClaude(chat, texto, ts);
  } catch (err) {
    console.error('[ERROR] texto:', err.message);
  }
}

// ─── EJECUTAR PYTHON ──────────────────────────────────────────────────────────
function ejecutarPython(script, argumento, carpetaSalida, extension, antes) {
  return new Promise(resolve => {
    const cmd = `${PYTHON} "${path.join(__dirname, script)}" "${argumento}"`;
    console.log(`[CMD] ${script}`);
    exec(cmd, { cwd: __dirname, timeout: 600000, maxBuffer: 20*1024*1024, env: ENV_VARS }, (err, stdout, stderr) => {
      if (err) {
        console.error(`[ERR ${script}]`, err.message.slice(0, 200));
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

// ─── WORDPRESS ────────────────────────────────────────────────────────────────
function leerCredenciales() {
  const env = fs.readFileSync(path.join(__dirname, '.env'), 'utf8');
  const wpUser = env.match(/WP_USER=(.+)/)?.[1]?.trim();
  const wpPass = env.match(/WP_APP_PASSWORD=(.+)/)?.[1]?.trim();
  if (!wpUser || !wpPass) return { cred: null };
  return { cred: Buffer.from(`${wpUser}:${wpPass}`).toString('base64') };
}

async function publicar(nota) {
  try {
    const { cred } = leerCredenciales();
    if (!cred) return { ok: false };

    const catId = await buscarCategoria(nota.categoria, cred);
    const tagIds = await buscarOCrearEtiquetas(nota.etiquetas || [], cred);
    const keywordPrincipal = (nota.keywords || [])[0] || '';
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
        tags: tagIds.length ? tagIds : undefined,
        meta: {
          rank_math_title: nota.titulo,
          rank_math_description: nota.meta_descripcion,
          rank_math_focus_keyword: keywordPrincipal,
        }
      })
    });

    if (r.ok) {
      const d = await r.json();
      console.log(`[✓] Borrador ID: ${d.id}`);
      return { ok: true, link: d.link, id: d.id };
    }
    const errText = await r.text();
    console.error('[ERROR WP]', errText.slice(0, 200));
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
    if (r.ok) { const d = await r.json(); return { ok: true, link: d.link }; }
    return { ok: false };
  } catch { return { ok: false }; }
}

async function subirImagenWP(rutaImg, altText) {
  try {
    const { cred } = leerCredenciales();
    const imgData = fs.readFileSync(rutaImg);
    const ext = path.extname(rutaImg).slice(1);
    const r = await fetch('https://cms.acontecer.co.cr/wp-json/wp/v2/media', {
      method: 'POST',
      headers: {
        'Authorization': `Basic ${cred}`,
        'Content-Type': ext === 'png' ? 'image/png' : 'image/jpeg',
        'Content-Disposition': `attachment; filename="img_${Date.now()}.${ext}"`,
      },
      body: imgData
    });
    if (r.ok) { const d = await r.json(); return d.id; }
    return null;
  } catch { return null; }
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

async function buscarCategoria(slug, cred) {
  try {
    const r = await fetch(`https://cms.acontecer.co.cr/wp-json/wp/v2/categories?slug=${slug}`, {
      headers: { 'Authorization': `Basic ${cred}` }
    });
    const d = await r.json();
    return d[0]?.id || null;
  } catch { return null; }
}

async function buscarOCrearEtiquetas(etiquetas, cred) {
  const ids = [];
  for (const tag of etiquetas.slice(0, 8)) {
    try {
      const r = await fetch(`https://cms.acontecer.co.cr/wp-json/wp/v2/tags?search=${encodeURIComponent(tag)}`, {
        headers: { 'Authorization': `Basic ${cred}` }
      });
      const ex = await r.json();
      const exact = ex.find(t => t.name.toLowerCase() === tag.toLowerCase());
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

console.log('\n[ACONTECER] Iniciando bot de WhatsApp...\n');
client.initialize();
