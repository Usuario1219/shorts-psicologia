import json
import os
import shutil
import subprocess
import sys
import numpy as np
import requests
from faster_whisper import WhisperModel

PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY", "").strip()
VOZ = os.environ.get("VOZ_TTS", "es-ES-AlvaroNeural")
CARPETA_SALIDA = os.environ.get("CARPETA_SALIDA", "salida")
RUTA_MUSICA = os.environ.get("RUTA_MUSICA", "")  # Opcional: ruta a un MP3 sin copyright


def ejecutar(cmd):
    subprocess.run(cmd, check=True)


def duracion_audio(ruta_audio):
    res = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            ruta_audio,
        ],
        capture_output=True, text=True, check=True,
    )
    return float(res.stdout.strip())


def formato_tiempo_ass(segundos):
    total_cs = int(round(segundos * 100))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def cargar_audio_16k(ruta_audio):
    res = subprocess.run(
        [
            "ffmpeg", "-nostdin", "-threads", "0",
            "-i", ruta_audio,
            "-f", "f32le", "-ac", "1", "-acodec", "pcm_f32le", "-ar", "16000",
            "-",
        ],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(res.stdout, dtype=np.float32).copy()


def generar_subtitulos_ass(ruta_audio, ruta_ass):
    print("  -> Generando subtítulos palabra por palabra con faster-whisper...")
    modelo = WhisperModel("small", device="cpu", compute_type="int8")
    audio_16k = cargar_audio_16k(ruta_audio)
    segmentos, _ = modelo.transcribe(audio_16k, language="es", word_timestamps=True)

    palabras = []
    for seg in segmentos:
        if seg.words:
            for w in seg.words:
                texto = w.word.strip()
                if texto:
                    palabras.append((w.start, w.end, texto))

    bloques = []
    grupo = []
    for p in palabras:
        grupo.append(p)
        largo_texto = sum(len(x[2]) for x in grupo) + len(grupo) - 1
        termina_frase = p[2][-1] in ".?!,"
        if len(grupo) >= 3 or largo_texto >= 17 or termina_frase:
            bloques.append((grupo[0][0], grupo[-1][1], " ".join(x[2] for x in grupo)))
            grupo = []
    if grupo:
        bloques.append((grupo[0][0], grupo[-1][1], " ".join(x[2] for x in grupo)))

    cabecera = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,76,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,3,2,60,60,460,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    with open(ruta_ass, "w", encoding="utf-8") as f:
        f.write(cabecera)
        for inicio, fin, texto in bloques:
            texto_limpio = texto.upper().replace("{", "").replace("}", "")
            f.write(
                f"Dialogue: 0,{formato_tiempo_ass(inicio)},{formato_tiempo_ass(fin)},"
                f"Default,,0,0,0,,{texto_limpio}\n"
            )


def es_vertical(video_item):
    variantes = video_item.get("videos", {})
    for calidad in ("large", "medium", "small"):
        info = variantes.get(calidad, {})
        w = info.get("width") or 0
        h = info.get("height") or 0
        if w > 0 and h > 0:
            return h >= w
    return False


def descargar_clip_pixabay(consulta, destino, usados):
    palabras_consulta = consulta.strip().split()
    terminos = [consulta]
    if len(palabras_consulta) > 2:
        terminos.append(" ".join(palabras_consulta[:2]))
    terminos.extend(["city night", "thinking", "money", "abstract"])

    headers = {"User-Agent": "Mozilla/5.0"}

    for termino in terminos:
        r = requests.get(
            "https://pixabay.com/api/videos/",
            params={
                "key": PIXABAY_API_KEY,
                "q": termino,
                "video_type": "all",
                "per_page": 20,
                "safesearch": "true",
            },
            headers=headers,
            timeout=20,
        )
        r.raise_for_status()
        videos = r.json().get("hits", [])
        videos.sort(key=lambda v: 0 if es_vertical(v) else 1)

        for v in videos:
            if v["id"] in usados:
                continue
            variantes = v.get("videos", {})
            elegido = None
            for calidad in ("large", "medium", "small"):
                info = variantes.get(calidad, {})
                if info.get("url") and (info.get("size") or 0) < 60_000_000:
                    elegido = info["url"]
                    break
            if not elegido:
                for calidad in ("medium", "small", "large"):
                    info = variantes.get(calidad, {})
                    if info.get("url"):
                        elegido = info["url"]
                        break
            if not elegido:
                continue
            with requests.get(elegido, stream=True, headers=headers, timeout=45) as resp:
                resp.raise_for_status()
                with open(destino, "wb") as out:
                    for chunk in resp.iter_content(chunk_size=262144):
                        if chunk:
                            out.write(chunk)
            usados.add(v["id"])
            return True

    raise RuntimeError(f"No se encontró clip en Pixabay para: {consulta}")


def producir_video(item):
    vid_id = item["id"]
    print(f"\n=== Produciendo: {vid_id} ===")
    tmp_dir = f"tmp_{vid_id}"
    if os.path.exists(tmp_dir):
        shutil.rmtree(tmp_dir)
    os.makedirs(tmp_dir, exist_ok=True)
    os.makedirs(CARPETA_SALIDA, exist_ok=True)

    ruta_audio = os.path.join(tmp_dir, "voz.mp3")
    print("  -> Generando voz neuronal...")
    ejecutar([
        "edge-tts",
        "--voice", VOZ,
        "--rate", "+8%",
        "--text", item["texto"],
        "--write-media", ruta_audio,
    ])

    duracion = duracion_audio(ruta_audio)
    print(f"  -> Duración del audio: {duracion:.2f} s")

    ruta_ass = "tmp_subtitulos.ass"
    generar_subtitulos_ass(ruta_audio, ruta_ass)

    escenas = item["escenas_en"]
    dur_clip = (duracion + 0.3) / len(escenas)
    usados = set()
    lista_concat = os.path.join(tmp_dir, "lista.txt")

    with open(lista_concat, "w", encoding="utf-8") as f_list:
        for i, consulta in enumerate(escenas):
            print(f"  -> Descargando clip {i + 1}/{len(escenas)}: '{consulta}'")
            bruto = os.path.join(tmp_dir, f"raw_{i}.mp4")
            norm = os.path.join(tmp_dir, f"norm_{i}.mp4")
            descargar_clip_pixabay(consulta, bruto, usados)
            ejecutar([
                "ffmpeg", "-y", "-loglevel", "error",
                "-stream_loop", "-1", "-i", bruto,
                "-t", f"{dur_clip:.2f}",
                "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,eq=brightness=-0.07:contrast=1.08",
                "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                "-an", norm,
            ])
            f_list.write(f"file '{os.path.abspath(norm)}'\n")

    video_base = os.path.join(tmp_dir, "base.mp4")
    ejecutar([
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", lista_concat,
        "-c", "copy", video_base,
    ])

    salida_final = os.path.join(CARPETA_SALIDA, f"{vid_id}.mp4")
    print("  -> Renderizando vídeo final con subtítulos...")

    if RUTA_MUSICA and os.path.exists(RUTA_MUSICA):
        ejecutar([
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", video_base,
            "-i", ruta_audio,
            "-stream_loop", "-1", "-i", RUTA_MUSICA,
            "-filter_complex",
            f"[0:v]ass={ruta_ass}[vout];[1:a]volume=1.0[voz];[2:a]volume=0.09[mus];[voz][mus]amix=inputs=2:duration=first:dropout_transition=2[aout]",
            "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest",
            salida_final,
        ])
    else:
        ejecutar([
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", video_base,
            "-i", ruta_audio,
            "-vf", f"ass={ruta_ass}",
            "-map", "0:v", "-map", "1:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest",
            salida_final,
        ])

    os.remove(ruta_ass)
    shutil.rmtree(tmp_dir)
    print(f"  -> ¡Listo! Guardado en: {salida_final}")


def main():
    if not PIXABAY_API_KEY:
        print("ERROR: Falta definir la variable de entorno PIXABAY_API_KEY.")
        sys.exit(1)

    with open("guiones.json", "r", encoding="utf-8") as f:
        guiones = json.load(f)

    for item in guiones:
        producir_video(item)


if __name__ == "__main__":
    main()
