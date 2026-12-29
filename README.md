# Shorts de Psicología — Línea 1 (Vídeo estrella diario)

Generador automático de vídeos verticales (`1080x1920`) para **YouTube Shorts, TikTok e Instagram Reels** con estilo de **comedia cinematográfica caótica + psicología real**.

## Qué es cada archivo

- `guiones.json` — Guarda el guion de cada vídeo y la lista de clips (`1.mp4`, `2.mp4`, `3.mp4`).
- `generador_shorts.py` — El programa principal en Python:
  1. Genera la voz natural de España (**`guille`** por defecto) con **SpeechifyAI** a velocidad humana (con `SPEECHIFY_ATEMPO` opcional mediante FFmpeg).
  2. Sincroniza **subtítulos virales tipo karaoke** con `faster-whisper` (4–6 palabras en 1–2 líneas equilibradas, fuente `Montserrat ExtraBold`, blanco + palabra activa en **amarillo `#FFD600`**, borde negro grueso, **sin partir números como `6,50`** y en zona segura).
  3. Añade **música de misterio/psicología integrada** (libre de derechos) o usa tu propio `musica.mp3` en Drive, con *auto-ducking* suave (baja cuando habla la voz) y fundido final.
  4. Ajusta tus 3 clips (`1.mp4`, `2.mp4`, `3.mp4`) a `1080x1920` sin cortar el final.
- `Generar_Shorts.ipynb` — Cuaderno listo para abrir en **Google Colab** (lee tu clave de forma segura desde el icono de la llave **Secretos de Colab**).
- `HERRAMIENTAS_VIDEO_GRATIS.md` — Guía de plataformas web gratuitas complementarias (**Muse**, **Kapy**, **ToolNow**, **TAAFT**) y técnicas de *prompt cronológico*, *storyboard* y *personaje consistente*.
- `CUADERNO_COLAB.md` — Guía rápida en texto por si prefieres copiar las celdas manualmente.
- `requirements.txt` — Dependencias mínimas de Python (`faster-whisper`, `requests`, `numpy`).

## Seguridad

- **Nunca** subas claves API ni archivos `.mp4`/`.mp3` a GitHub (ya está protegido por `.gitignore`).
- Guarda `SPEECHIFY_API_KEY` únicamente en **Secretos de Colab** (icono de la llave en la barra izquierda).

## Flujo diario (0 € en la nube)

1. Genera **`1.mp4`**, **`2.mp4`** y **`3.mp4`** (en Gemini Pro o en las plataformas extra de `HERRAMIENTAS_VIDEO_GRATIS.md`).
2. Guárdalos en `Shorts_Psicologia/escenas` en tu Google Drive.
3. Abre **`Generar_Shorts.ipynb`** en Google Colab y pulsa **Play** en la Celda 1 y en la Celda 2.
4. Recoge el MP4 terminado en `Shorts_Psicologia`.
