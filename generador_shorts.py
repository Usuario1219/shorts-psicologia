import base64
import html
import json
import os
import re
import shutil
import subprocess
import sys
import wave
import numpy as np
import requests
from faster_whisper import WhisperModel

# ==============================================================================
# CONFIGURACIÓN PRINCIPAL (todo se lee desde variables de entorno seguras)
# ==============================================================================
SPEECHIFY_API_KEY = os.environ.get("SPEECHIFY_API_KEY", "").strip()
SPEECHIFY_BASE_URL = os.environ.get("SPEECHIFY_BASE_URL", "https://api.speechify.ai/v1").rstrip("/")
# Por defecto probamos "guille" (voz masculina joven de España, más dinámica que "unai").
SPEECHIFY_VOICE_ID = os.environ.get("SPEECHIFY_VOICE_ID", "guille").strip()
SPEECHIFY_MODEL = os.environ.get("SPEECHIFY_MODEL", "simba-3.5").strip()
SPEECHIFY_ATEMPO = float(os.environ.get("SPEECHIFY_ATEMPO", "1.0").strip() or "1.0")  # 1.0 = velocidad natural sin distorsión

CARPETA_ESCENAS = os.environ.get("CARPETA_ESCENAS", "escenas")
CARPETA_SALIDA = os.environ.get("CARPETA_SALIDA", "salida")
RUTA_MUSICA = os.environ.get("RUTA_MUSICA", "").strip()  # Opcional: MP3 propio en Drive
GENERAR_MUSICA_PSICOLOGIA = os.environ.get("GENERAR_MUSICA_PSICOLOGIA", "1").strip() == "1"
ARCHIVO_GUIONES = os.environ.get("ARCHIVO_GUIONES", "guiones.json")
MODELO_WHISPER = os.environ.get("MODELO_WHISPER", "small")

# Tipografía moderna y gruesa para subtítulos virales (se descarga automáticamente si falta)
URL_FUENTE = "https://github.com/google/fonts/raw/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf"
URL_FUENTE_ESTATICA = "https://github.com/JulietaUla/Montserrat/raw/master/fonts/ttf/Montserrat-ExtraBold.ttf"
CARPETA_FUENTES = os.path.abspath("fuentes")
NOMBRE_FUENTE_ASS = "Montserrat ExtraBold"


# ==============================================================================
# FUNCIONES AUXILIARES
# ==============================================================================
def ejecutar(cmd):
    subprocess.run(cmd, check=True)


def duracion_media(ruta):
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            ruta,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(res.stdout.strip())


def formato_tiempo_ass(segundos):
    segundos = max(0.0, float(segundos))
    total_cs = int(round(segundos * 100))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def asegurar_fuente():
    """Descarga Montserrat ExtraBold para evitar fuentes feas por defecto."""
    global NOMBRE_FUENTE_ASS
    os.makedirs(CARPETA_FUENTES, exist_ok=True)
    ruta_ttf = os.path.join(CARPETA_FUENTES, "Montserrat-ExtraBold.ttf")

    if not os.path.exists(ruta_ttf):
        print(" -> Descargando fuente moderna Montserrat ExtraBold...")
        for url in (URL_FUENTE_ESTATICA, URL_FUENTE):
            try:
                r = requests.get(url, timeout=30)
                if r.status_code == 200 and len(r.content) > 50_000:
                    with open(ruta_ttf, "wb") as f:
                        f.write(r.content)
                    break
            except requests.RequestException:
                continue

    if os.path.exists(ruta_ttf):
        if sys.platform != "win32":
            destino_sistema = os.path.expanduser("~/.local/share/fonts")
            os.makedirs(destino_sistema, exist_ok=True)
            shutil.copy2(ruta_ttf, os.path.join(destino_sistema, "Montserrat-ExtraBold.ttf"))
            subprocess.run(["fc-cache", "-f"], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        NOMBRE_FUENTE_ASS = "Montserrat ExtraBold"
        return CARPETA_FUENTES

    print(" -> Aviso: no se pudo descargar Montserrat; se usará DejaVu Sans.")
    NOMBRE_FUENTE_ASS = "DejaVu Sans"
    return None


def escapar_filtro_ffmpeg(ruta):
    ruta_abs = os.path.abspath(ruta).replace("\\", "/")
    return ruta_abs.replace(":", r"\:").replace("'", r"\'")


# ==============================================================================
# PASO 1: GENERAR VOZ NATURAL CON SPEECHIFYAI (SIN EL BUG DE VELOCIDAD SSML)
# ==============================================================================
def llamar_speechify(entrada):
    url = f"{SPEECHIFY_BASE_URL}/audio/speech"
    headers = {
        "Authorization": f"Bearer {SPEECHIFY_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "input": entrada,
        "voice_id": SPEECHIFY_VOICE_ID,
        "model": SPEECHIFY_MODEL,
        "audio_format": "mp3",
    }
    return requests.post(url, headers=headers, json=payload, timeout=90)


def generar_voz_speechify(texto, ruta_salida):
    """
    IMPORTANTE: Enviamos texto limpio (sin etiquetas SSML <prosody rate='114%'>),
    ya que SpeechifyAI interpreta '114%' como +114% (más del doble de rápido)
    y provocaba voz acelerada y subtítulos desincronizados.
    Si se desea acelerar un poquito (p. ej. 1.05x), se aplica después con FFmpeg atempo.
    """
    print(f" -> Generando voz natural ({SPEECHIFY_VOICE_ID}) con SpeechifyAI...")
    respuesta = llamar_speechify(texto.strip())

    if respuesta.status_code >= 400:
        raise RuntimeError(
            f"Error de SpeechifyAI ({respuesta.status_code}): {respuesta.text}\n"
            f"Comprueba tu SPEECHIFY_API_KEY y que el nombre de voz '{SPEECHIFY_VOICE_ID}' sea correcto."
        )

    datos = respuesta.json()
    audio_b64 = datos.get("audio_data")
    if not audio_b64:
        raise RuntimeError(f"SpeechifyAI no devolvió audio_data. Respuesta: {list(datos.keys())}")

    ruta_cruda = ruta_salida + ".raw.mp3" if abs(SPEECHIFY_ATEMPO - 1.0) > 0.01 else ruta_salida
    with open(ruta_cruda, "wb") as f:
        f.write(base64.b64decode(audio_b64))

    if abs(SPEECHIFY_ATEMPO - 1.0) > 0.01:
        atempo_seguro = max(0.75, min(1.30, SPEECHIFY_ATEMPO))
        print(f" -> Ajustando ritmo suave con FFmpeg atempo={atempo_seguro:.2f}x...")
        ejecutar([
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", ruta_cruda,
            "-af", f"atempo={atempo_seguro:.3f}",
            "-c:a", "libmp3lame", "-q:a", "2",
            ruta_salida,
        ])
        os.remove(ruta_cruda)


# ==============================================================================
# PASO 2: MÚSICA INTEGRADA DE SHORT PSICOLÓGICO (MISTERIO / TENSIÓN SUTIL)
# ==============================================================================
def generar_musica_psicologica_wav(ruta_wav, duracion_seg):
    """
    Crea una pista atmosférica de misterio/psicología libre de copyright (sin humor):
    - Colchón grave en Re menor (D2 + A2 + F3) que alterna a Si bemol menor/misterioso.
    - Pulso tipo latido/reloj suave (~96 BPM) típico de Shorts de psicología y sesgos.
    Se sustituye automáticamente si subes tu propio 'musica.mp3' a Google Drive.
    """
    print(" -> Generando música de fondo de misterio/psicología (integrada, 0 % copyright)...")
    sr = 44100
    total = int((duracion_seg + 1.5) * sr)
    t = np.linspace(0, duracion_seg + 1.5, total, endpoint=False, dtype=np.float32)

    # 1. Colchón grave cambiante (tensión psicológica elegante)
    acorde_a = (
        0.42 * np.sin(2 * np.pi * 73.42 * t)      # D2
        + 0.25 * np.sin(2 * np.pi * 110.00 * t)   # A2
        + 0.14 * np.sin(2 * np.pi * 174.61 * t)   # F3
    )
    acorde_b = (
        0.42 * np.sin(2 * np.pi * 58.27 * t)      # Bb1
        + 0.25 * np.sin(2 * np.pi * 87.31 * t)    # F2
        + 0.14 * np.sin(2 * np.pi * 146.83 * t)   # D3
    )
    # Transición muy suave cada ~6.5 segundos entre los dos acordes
    mezcla_acorde = 0.5 + 0.5 * np.sin(2 * np.pi * (t / 13.0) - np.pi / 2)
    pad = (acorde_a * (1.0 - mezcla_acorde) + acorde_b * mezcla_acorde)

    # Respiración lenta del colchón para que no suene plano
    respiracion = 0.72 + 0.28 * np.sin(2 * np.pi * 0.22 * t)
    pad = pad * respiracion * 0.36

    # 2. Pulso suave tipo reloj / latido (96 BPM -> cada 0.625 s)
    periodo_pulso = 0.625
    fase_pulso = np.mod(t, periodo_pulso)
    bombo = np.sin(2 * np.pi * (62.0 - 18.0 * np.minimum(fase_pulso, 0.18)) * fase_pulso) * np.exp(-fase_pulso * 16.0)
    bombo *= 0.28

    # Tic sutil alternando en contratiempo (toque de reloj psicológico)
    fase_tic = np.mod(t + periodo_pulso / 2.0, periodo_pulso)
    tic = np.sin(2 * np.pi * 1680.0 * fase_tic) * np.exp(-fase_tic * 120.0)
    tic *= 0.045

    # 3. Nota aguda flotante de intriga (aparece en cada compás)
    periodo_nota = 2.5
    fase_nota = np.mod(t, periodo_nota)
    indice_compas = np.floor(t / periodo_nota).astype(np.int32) % 4
    frecuencias_intriga = np.array([293.66, 349.23, 329.63, 261.63], dtype=np.float32)  # D4, F4, E4, C4
    frec_actual = frecuencias_intriga[indice_compas]
    nota_intriga = np.sin(2 * np.pi * frec_actual * t) * np.exp(-fase_nota * 2.2) * (1.0 - np.exp(-fase_nota * 35.0))
    nota_intriga *= 0.10

    senal = np.tanh((pad + bombo + tic + nota_intriga) * 1.15) * 0.85

    # Fade-in corto y fade-out suave
    n_in = min(int(0.45 * sr), total)
    n_out = min(int(1.2 * sr), total)
    senal[:n_in] *= np.linspace(0.0, 1.0, n_in, dtype=np.float32)
    senal[-n_out:] *= np.linspace(1.0, 0.0, n_out, dtype=np.float32)

    pcm = np.clip(senal * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(ruta_wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


# ==============================================================================
# PASO 3: SUBTÍTULOS KARAOKE MÁS LARGOS (SIN PARTIR NÚMEROS COMO 6,50)
# ==============================================================================
def cargar_audio_16k(ruta_audio):
    """Lee el audio con FFmpeg directamente para evitar fallos de la librería 'av' en Colab."""
    res = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-threads",
            "0",
            "-i",
            ruta_audio,
            "-f",
            "f32le",
            "-ac",
            "1",
            "-acodec",
            "pcm_f32le",
            "-ar",
            "16000",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(res.stdout, dtype=np.float32).copy()


def limpiar_palabra_ass(texto):
    return texto.upper().replace("{", "").replace("}", "").replace("\\", "").strip()


def unir_tokens_numericos(palabras):
    """
    Evita que decimales y precios se rompan en dos subtítulos distintos:
    - "6," + "50" -> "6,50"
    - "6." + "5"  -> "6,5"
    - "6" + ",50" -> "6,50"
    - "3" + "€"   -> "3 €"
    """
    unidas = []
    i = 0
    while i < len(palabras):
        inicio, fin, texto = palabras[i]
        texto = texto.strip()

        while i + 1 < len(palabras):
            _, fin_sig, sig = palabras[i + 1]
            sig = sig.strip()

            # Caso 1: "6," + "50" o "6." + "5"
            if re.fullmatch(r"\d+[,.]", texto) and re.fullmatch(r"\d+([€%])?", sig):
                texto = texto.replace(".", ",") + sig
                fin = fin_sig
                i += 1
                continue

            # Caso 2: "6" + ",50" o "6" + ".5"
            if re.fullmatch(r"\d+", texto) and re.fullmatch(r"[,.]\d+([€%])?", sig):
                texto = texto + sig.replace(".", ",")
                fin = fin_sig
                i += 1
                continue

            # Caso 3: "6,50" + "€" o "3" + "€" o "%"
            if re.search(r"\d$", texto) and sig in ("€", "%", "$"):
                texto = f"{texto} {sig}"
                fin = fin_sig
                i += 1
                continue

            # Caso 4: "6" + "50" (cuando Whisper separa "seis cincuenta" sin coma)
            if re.fullmatch(r"\d", texto) and re.fullmatch(r"\d{2}", sig):
                texto = f"{texto},{sig}"
                fin = fin_sig
                i += 1
                continue

            break

        # Estandarizar decimales visibles con coma española (6.5 -> 6,5)
        if re.fullmatch(r"\d+\.\d+([€%])?", texto):
            texto = texto.replace(".", ",")

        unidas.append((inicio, fin, texto))
        i += 1

    return unidas


def generar_subtitulos_karaoke_ass(ruta_audio, ruta_ass):
    """
    Estilo viral equilibrado y fácil de leer:
    - Bloques más largos y naturales (4 a 6 palabras, máx. ~30 caracteres, en 1 o 2 líneas equilibradas).
    - No corta nunca números ni decimales (p. ej. 6,50 se mantiene siempre entero).
    - Fuente Montserrat ExtraBold, blanco puro + palabra activa en amarillo #FFD600 con leve efecto "pop".
    - Borde negro grueso y sombra, colocados en zona segura (520 px desde abajo).
    """
    print(" -> Sincronizando subtítulos virales (bloques largos, sin partir números)...")
    modelo = WhisperModel(MODELO_WHISPER, device="cpu", compute_type="int8")
    audio_16k = cargar_audio_16k(ruta_audio)
    segmentos, _ = modelo.transcribe(audio_16k, language="es", word_timestamps=True)

    palabras_crudas = []
    for seg in segmentos:
        if not seg.words:
            continue
        for w in seg.words:
            texto = w.word.strip()
            if texto:
                palabras_crudas.append((float(w.start), float(w.end), texto))

    if not palabras_crudas:
        raise RuntimeError("No se detectaron palabras al transcribir el audio.")

    palabras = unir_tokens_numericos(palabras_crudas)

    # Agrupar en frases cómodas (4–6 palabras, ~30 caracteres) sin cortar por comas internas ni números
    bloques = []
    grupo = []
    for idx_p, p in enumerate(palabras):
        grupo.append(p)
        largo = sum(len(x[2]) for x in grupo) + max(0, len(grupo) - 1)
        ultima_palabra = p[2]
        # Solo forzamos corte por puntuación REAL de cierre de oración (no comas ni puntos decimales)
        termina_oracion = bool(re.search(r"[.?!…]$", ultima_palabra)) and not re.fullmatch(r"\d+[.]", ultima_palabra)
        hay_siguiente = idx_p + 1 < len(palabras)
        pausa_larga = hay_siguiente and (palabras[idx_p + 1][0] - p[1] >= 0.45)

        if termina_oracion or pausa_larga or len(grupo) >= 6 or largo >= 30:
            bloques.append(grupo)
            grupo = []
    if grupo:
        bloques.append(grupo)

    color_blanco = "&H00FFFFFF"
    color_amarillo_viral = "&H0000D6FF"  # #FFD600

    # WrapStyle: 0 permite 2 líneas equilibradas si una frase es larga. Fontsize=78 se lee de lujo en móvil.
    cabecera = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Viral,{NOMBRE_FUENTE_ASS},78,{color_blanco},{color_amarillo_viral},&H00000000,&H80000000,-1,0,0,0,100,100,1,0,1,8,4,2,80,130,520,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    lineas = [cabecera]
    for bloque in bloques:
        # Si el bloque es algo largo (> 19 caracteres y >= 4 palabras), lo partimos en 2 líneas simétricas
        largo_bloque = sum(len(x[2]) for x in bloque) + max(0, len(bloque) - 1)
        punto_salto = None
        if largo_bloque > 19 and len(bloque) >= 4:
            objetivo = largo_bloque / 2.0
            acum = 0
            mejor_diff = 999
            for k in range(1, len(bloque)):
                acum += len(bloque[k - 1][2]) + (1 if k > 1 else 0)
                diff = abs(acum - objetivo)
                if diff < mejor_diff:
                    mejor_diff = diff
                    punto_salto = k

        for idx, (inicio_p, fin_p, _) in enumerate(bloque):
            inicio = inicio_p
            if idx + 1 < len(bloque):
                fin = max(fin_p, bloque[idx + 1][0])
            else:
                fin = max(fin_p, inicio_p + 0.18)

            partes = []
            for j, (_, _, palabra_raw) in enumerate(bloque):
                palabra = limpiar_palabra_ass(palabra_raw)
                if not palabra:
                    continue
                separador = r"\N" if (punto_salto is not None and j == punto_salto) else (" " if j > 0 else "")
                if j == idx:
                    partes.append(
                        f"{separador}{{\\c{color_amarillo_viral}\\fscx110\\fscy110\\t(0,85,\\fscx100\\fscy100)}}{palabra}{{\\r}}"
                    )
                else:
                    partes.append(f"{separador}{{\\c{color_blanco}}}{palabra}")

            texto_evento = "".join(partes)
            lineas.append(
                f"Dialogue: 0,{formato_tiempo_ass(inicio)},{formato_tiempo_ass(fin)},Viral,,0,0,0,,{texto_evento}\n"
            )

    with open(ruta_ass, "w", encoding="utf-8") as f:
        f.writelines(lineas)


# ==============================================================================
# PASO 4: PREPARAR LOS 3 CLIPS DE GEMINI Y SINCRONIZARLOS CON LA VOZ
# ==============================================================================
def preparar_video_base(clips, duracion_total, tmp_dir):
    rutas_clips = [os.path.join(CARPETA_ESCENAS, nombre) for nombre in clips]
    dur_objetivo_clip = (duracion_total + 0.55) / len(rutas_clips)
    lista_concat = os.path.join(tmp_dir, "lista.txt")

    with open(lista_concat, "w", encoding="utf-8") as f_list:
        for i, ruta_clip in enumerate(rutas_clips):
            dur_real = duracion_media(ruta_clip)
            salida_norm = os.path.join(tmp_dir, f"norm_{i}.mp4")
            print(f" -> Ajustando clip {i + 1}/{len(rutas_clips)}: {os.path.basename(ruta_clip)} ({dur_real:.1f}s -> {dur_objetivo_clip:.1f}s)")

            if dur_real > 0 and dur_real < dur_objetivo_clip <= dur_real * 1.45:
                factor_pts = dur_objetivo_clip / dur_real
                filtro_video = (
                    f"setpts={factor_pts:.4f}*PTS,"
                    "scale=1080:1920:force_original_aspect_ratio=increase,"
                    "crop=1080:1920,fps=30,format=yuv420p"
                )
                cmd = [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-i", ruta_clip,
                    "-t", f"{dur_objetivo_clip:.2f}",
                    "-vf", filtro_video,
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                    "-an", salida_norm,
                ]
            else:
                filtro_video = (
                    "scale=1080:1920:force_original_aspect_ratio=increase,"
                    "crop=1080:1920,fps=30,format=yuv420p"
                )
                cmd = [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-stream_loop", "-1",
                    "-i", ruta_clip,
                    "-t", f"{dur_objetivo_clip:.2f}",
                    "-vf", filtro_video,
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                    "-an", salida_norm,
                ]

            ejecutar(cmd)
            f_list.write(f"file '{os.path.abspath(salida_norm)}'\n")

    video_base = os.path.join(tmp_dir, "base.mp4")
    ejecutar([
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "concat", "-safe", "0",
        "-i", lista_concat,
        "-c", "copy",
        video_base,
    ])
    return video_base


# ==============================================================================
# PASO 5: RENDERIZAR VÍDEO FINAL (SIN CORTAR EL FINAL + AUTO-DUCKING)
# ==============================================================================
def renderizar_video_final(video_base, ruta_audio, duracion_audio, ruta_ass, ruta_fuentes, ruta_musica_final, salida_final):
    print(" -> Renderizando vídeo final en 1080x1920 con subtítulos virales...")
    ass_esc = escapar_filtro_ffmpeg(ruta_ass)
    if ruta_fuentes:
        fonts_esc = escapar_filtro_ffmpeg(ruta_fuentes)
        filtro_sub = f"ass=filename='{ass_esc}':fontsdir='{fonts_esc}'"
    else:
        filtro_sub = f"ass=filename='{ass_esc}'"

    duracion_salida = duracion_audio + 0.45
    inicio_fade = max(0.0, duracion_salida - 0.85)

    if ruta_musica_final and os.path.exists(ruta_musica_final):
        print(" -> Mezclando música de fondo psicológica con auto-ducking...")
        filter_complex = (
            f"[0:v]{filtro_sub}[vout];"
            "[1:a]loudnorm=I=-16:TP=-1.5:LRA=11,apad=pad_dur=0.5,asplit=2[voz_mix][voz_sc];"
            f"[2:a]volume=0.22,afade=t=out:st={inicio_fade:.2f}:d=0.80[mus_base];"
            "[mus_base][voz_sc]sidechaincompress=threshold=0.03:ratio=5:attack=40:release=320[mus_duck];"
            "[voz_mix][mus_duck]amix=inputs=2:duration=longest:dropout_transition=2[aout]"
        )
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", video_base,
            "-i", ruta_audio,
            "-stream_loop", "-1", "-i", ruta_musica_final,
            "-filter_complex", filter_complex,
            "-map", "[vout]", "-map", "[aout]",
            "-t", f"{duracion_salida:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            salida_final,
        ]
    else:
        filter_complex = (
            f"[0:v]{filtro_sub}[vout];"
            "[1:a]loudnorm=I=-16:TP=-1.5:LRA=11[aout]"
        )
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", video_base,
            "-i", ruta_audio,
            "-filter_complex", filter_complex,
            "-map", "[vout]", "-map", "[aout]",
            "-t", f"{duracion_salida:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            salida_final,
        ]

    ejecutar(cmd)


def producir_video(item, ruta_fuentes):
    vid_id = item["id"]
    print(f"\n=== Produciendo: {vid_id} ===")

    tmp_dir = f"tmp_{vid_id}"
    if os.path.exists(tmp_dir):
        shutil.rmtree(tmp_dir)
    os.makedirs(tmp_dir, exist_ok=True)
    os.makedirs(CARPETA_SALIDA, exist_ok=True)

    ruta_audio = os.path.join(tmp_dir, "voz.mp3")
    ruta_ass = os.path.join(tmp_dir, "subtitulos.ass")

    try:
        clips = item.get("clips", ["1.mp4", "2.mp4", "3.mp4"])
        rutas_clips = [os.path.join(CARPETA_ESCENAS, nombre) for nombre in clips]
        faltan = [r for r in rutas_clips if not os.path.exists(r)]
        if faltan:
            raise FileNotFoundError(
                "Faltan clips en la carpeta de escenas (no se han gastado créditos de voz):\n  - "
                + "\n  - ".join(faltan)
                + f"\nSube tus vídeos (por ejemplo 1.mp4, 2.mp4 y 3.mp4) dentro de: {CARPETA_ESCENAS}"
            )

        generar_voz_speechify(item["texto"], ruta_audio)
        duracion = duracion_media(ruta_audio)
        num_palabras = len(item["texto"].split())
        print(f" -> Duración de la voz: {duracion:.2f} s ({num_palabras} palabras, ~{num_palabras / max(duracion, 0.1):.1f} palabras/s)")
        if duracion < num_palabras / 5.0:
            raise RuntimeError(
                f"La voz salió demasiado rápida ({duracion:.1f} s para {num_palabras} palabras). "
                "Revisa SPEECHIFY_ATEMPO o cambia SPEECHIFY_VOICE_ID."
            )

        generar_subtitulos_karaoke_ass(ruta_audio, ruta_ass)

        ruta_musica_final = ""
        if RUTA_MUSICA and os.path.exists(RUTA_MUSICA):
            ruta_musica_final = RUTA_MUSICA
            print(f" -> Usando tu música personalizada: {ruta_musica_final}")
        elif GENERAR_MUSICA_PSICOLOGIA:
            ruta_musica_final = os.path.join(tmp_dir, "musica_psicologia.wav")
            generar_musica_psicologica_wav(ruta_musica_final, duracion)

        video_base = preparar_video_base(clips, duracion, tmp_dir)

        salida_final = os.path.join(CARPETA_SALIDA, f"{vid_id}.mp4")
        renderizar_video_final(video_base, ruta_audio, duracion, ruta_ass, ruta_fuentes, ruta_musica_final, salida_final)
        print(f" -> ¡Listo! Vídeo guardado en: {salida_final}")
    finally:
        if os.path.exists(tmp_dir):
            shutil.rmtree(tmp_dir)


def main():
    if not SPEECHIFY_API_KEY:
        print("ERROR: Falta definir la variable de entorno SPEECHIFY_API_KEY.")
        sys.exit(1)

    if not os.path.exists(ARCHIVO_GUIONES):
        print(f"ERROR: No se encontró el archivo de guiones: {ARCHIVO_GUIONES}")
        sys.exit(1)

    ruta_fuentes = asegurar_fuente()

    with open(ARCHIVO_GUIONES, "r", encoding="utf-8") as f:
        guiones = json.load(f)

    for item in guiones:
        producir_video(item, ruta_fuentes)


if __name__ == "__main__":
    main()
