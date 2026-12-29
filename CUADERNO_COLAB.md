# Guía rápida para Google Colab

La forma más cómoda es abrir directamente **`Generar_Shorts.ipynb`** desde Google Drive (`Shorts_Psicologia`).

## Guardar tu clave una sola vez (Secretos de Colab)

1. Abre **`Generar_Shorts.ipynb`** en Google Colab.
2. En el menú izquierdo, pulsa el icono de la **llave**.
3. Pulsa **+ Añadir nuevo secreto**:
   - **Nombre:** `SPEECHIFY_API_KEY`
   - **Valor:** tu clave privada de SpeechifyAI.
4. Activa el interruptor **Acceso desde el cuaderno**.

Desde entonces, solo tendrás que pulsar **Play** en la **Celda 1** y en la **Celda 2** (no te pedirá la clave nunca más).

## Ajustes opcionales en la Celda 2

- `SPEECHIFY_VOICE_ID`: `"guille"` (o `"unai"` si quieres comparar).
- `SPEECHIFY_ATEMPO`: `"1.0"` (velocidad natural; si quieres un toque más rápido prueba `"1.06"`).
- `musica.mp3`: si subes un MP3 propio a `Shorts_Psicologia`, sustituye automáticamente a la música de misterio integrada.
