# watch-any-video

[English](README.md)

Una skill de Claude Code que permite a Claude entender videos de **YouTube,
Instagram, TikTok, Facebook y archivos locales**. Convierte un video en hojas de
fotogramas, una transcripción con tiempos y la descripción de la publicación, con un
consumo de tokens bajo y predecible. Sin claves de API ni servicios de transcripción
externos.

> Claude ve fotogramas fijos, no movimiento continuo. Puede perderse algo que ocurra
> entre dos fotogramas; en ese caso, pide un acercamiento a ese momento.

## Instalación

Necesitas Python 3.10 o posterior, ffmpeg y, para YouTube, Deno 2.3+ o Node.js 22+.

### 1. Programas del sistema

**Windows 11** (PowerShell)

```powershell
winget install Python.Python.3.12
winget install Gyan.FFmpeg
winget install DenoLand.Deno
```

**macOS**

```bash
brew install python ffmpeg deno
```

**Linux** (Debian o Ubuntu)

```bash
sudo apt install python3 python3-venv ffmpeg
curl -fsSL https://deno.land/install.sh | sh
```

Omite lo que ya tengas. Node.js 22+ sirve en lugar de Deno. Después abre una terminal
nueva para que se encuentren los programas.

### 2. Paquetes de Python

Van en un entorno privado que la skill encuentra por sí sola, así que no cambia nada
más en tu equipo.

**Windows**

```powershell
python -m venv "$HOME\.watch-any-video\venv"
& "$HOME\.watch-any-video\venv\Scripts\python.exe" -m pip install -U "yt-dlp[default,curl-cffi]" faster-whisper
```

**macOS y Linux**

```bash
python3 -m venv ~/.watch-any-video/venv
~/.watch-any-video/venv/bin/python -m pip install -U "yt-dlp[default,curl-cffi]" faster-whisper
```

`faster-whisper` es opcional: sin él, los videos que no tengan subtítulos quedan sin
transcripción. Repite el mismo comando `pip install` de vez en cuando, porque las
plataformas cambian y yt-dlp debe seguirles el ritmo.

### 3. La skill

**Como plugin (recomendado)**

```bash
claude plugin marketplace add p5Patricio/watch-any-video
claude plugin install watch-any-video@p5patricio
```

**O a mano:** copia la carpeta `skills/watch-any-video` de este repositorio en
`~/.claude/skills/watch-any-video`. Usa un solo método, no ambos.

Después inicia una sesión nueva de Claude Code.

### 4. Comprobación

Pídele a Claude: *"Ejecuta el doctor de watch-any-video"*. Muestra qué falta y el
comando de instalación para cada sistema. Nunca instala nada por su cuenta.

## Uso

Pega un enlace o la ruta de un archivo y pregunta:

- *Resume este video: https://www.youtube.com/watch?v=...*
- *¿Qué dice sobre los precios en este Reel? https://www.instagram.com/reel/...*
- *Lee el código que aparece en 12:40 de C:\Videos\clase.mp4*
- *Transcribe este TikTok, no necesito imágenes.*

También puedes ejecutar el script directamente. stdout contiene un solo objeto JSON y
el progreso va a stderr.

```bash
python skills/watch-any-video/scripts/watch.py "VIDEO" --mode transcript
python skills/watch-any-video/scripts/watch.py "VIDEO" --mode frames --start 12:35 --end 12:45
```

| Opción | Efecto |
| --- | --- |
| `--mode info` | Duración, título, descripción y subtítulos disponibles. No descarga el video. |
| `--mode transcript` | Sin imágenes. Si hay subtítulos, no descarga el video. |
| `--mode frames` | Sin transcripción. |
| `--mode full` | Fotogramas y transcripción (predeterminado). |
| `--start`, `--end` | Analiza solo ese tramo, con fotogramas más grandes. |
| `--max-sheets N` | Límite de imágenes, de 1 a 20. Predeterminado: 6. |
| `--grid CxF` | Fotogramas por hoja (columnas x filas). Predeterminado: `4x4`, o `2x2` con un tramo. |
| `--sheet-tokens N` | Presupuesto de tokens por hoja. Predeterminado: 1500. |
| `--cpu`, `--whisper-model NOMBRE` | Controlan la transcripción local. |
| `--doctor`, `--cleanup CARPETA` | Revisa dependencias; borra los archivos de un análisis. |

## Consumo de tokens

Cada hoja se ajusta para no pasar de 1,500 tokens, sea el video vertical u horizontal.
El límite predeterminado es de **6 hojas**: con 16 fotogramas por hoja, equivale a un
fotograma cada 2 segundos durante los primeros 192 segundos, suficiente para un video
corto de 3 minutos con toda la densidad, y a un máximo de unos 9,000 tokens de imagen.
Los videos más largos usan los mismos 96 fotogramas, repartidos de principio a fin.

**Medido con videos reales** (Windows 11, diciembre de 2026). La cantidad de imágenes,
los tamaños y las transcripciones son resultados reales. Los tokens de imagen salen de
aplicar la [fórmula publicada por Anthropic](https://platform.claude.com/docs/en/build-with-claude/vision)
al tamaño real de cada imagen. Los tokens de transcripción son una estimación
(caracteres / 3.5).

| Video | Duración | Hojas | Tamaño en disco | Tokens de imagen | Tokens de transcripción (est.) |
| --- | --- | --- | --- | --- | --- |
| Reel de Instagram, vertical | 0:14 | 1 (804x1420) | 231 KB | 1,479 | 6 |
| TikTok, vertical | 0:21 | 1 (804x1420) | 178 KB | 1,479 | 105 |
| Facebook, cuadrado | 0:44 | 2 (1060x1060) | 505 KB | 2,888 | 21 |
| Charla de YouTube, horizontal | 14:04 | 6 (1428x812) | 736 KB | 8,874 | 3,757 |
| Clase de YouTube, horizontal | 45:38 | 6 (1428x812) | 860 KB | 8,874 | 9,196 |
| Acercamiento a 8 segundos de la charla | 0:08 | 1 (1428x804) | 67 KB | 1,479 | ninguno |

**Estimado, no medido:** una charla de 1 hora costaría los mismos 8,874 tokens de
imagen más unos 12,000 a 16,000 de transcripción. Tomar un fotograma cada 2 segundos
sin límite produciría 113 hojas, unos 167,000 tokens de imagen con este tamaño de hoja.

A estas cifras se suman el razonamiento de Claude, las instrucciones de la skill y el
JSON de resultado.

## Videos que requieren iniciar sesión

La skill nunca usa tus cookies si no lo pides. Cuando una plataforma exige una sesión,
Claude te avisa y espera. Si aceptas, agrega una de estas opciones:

- `--cookies-from-browser firefox` lee la sesión de ese navegador. En Windows, Chrome
  y Edge cifran sus cookies y suelen fallar; Firefox funciona mejor.
- `--cookies ARCHIVO` usa un `cookies.txt` que hayas exportado. yt-dlp puede
  actualizar ese archivo.

Las plataformas pueden limitar o suspender cuentas usadas con herramientas
automáticas. Esta herramienta nunca muestra ni copia cookies, y no borra nada de tu
navegador.

## Limitaciones

- No admite transmisiones en vivo, publicaciones de fotos, perfiles ni listas
  completas. De una publicación con varios videos solo analiza el primero.
- Otros sitios compatibles con yt-dlp pueden funcionar, pero no están probados.
- Ignora los subtítulos incluidos en archivos locales; transcribe el audio.
- Los subtítulos automáticos y la transcripción local cometen errores, sobre todo con
  música, nombres y ruido. No se identifica a quien habla.
- La transcripción local usa una GPU NVIDIA solo si tiene al menos 3 GB de memoria
  libre. Si no, usa la CPU, que puede tardar muchos minutos en videos largos. La
  GPU también necesita las bibliotecas de CUDA 12: el CUDA Toolkit o, en Windows,
  `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12` en el mismo entorno.
- Las plataformas cambian a menudo y bloquean algunas redes. Un video que hoy funciona
  puede fallar mañana hasta que se actualice yt-dlp.

### Qué se ha verificado

| | Windows 11 | macOS | Linux |
| --- | --- | --- | --- |
| Pruebas automáticas (videos generados) | Sí | En CI | En CI |
| Videos reales de las cuatro plataformas | Sí | **Sin verificar** | **Sin verificar** |

## Privacidad y seguridad

- Los fotogramas y las transcripciones se crean en tu equipo. Lo que Claude lee
  (hojas, transcripción y descripción) se envía a Anthropic como parte de la conversación.
- El script se conecta a la plataforma del video y, la primera vez que transcribe, a
  Hugging Face para descargar el modelo de voz (unos 0.5 GB en CPU, 1.6 GB en GPU).
- Cada análisis usa su propia carpeta temporal. Las de más de 24 horas se borran en la
  siguiente ejecución, y solo si las creó esta herramienta.
- El texto de un video puede intentar darle órdenes a Claude. La skill le indica que lo
  trate como datos no confiables, lo que reduce ese riesgo pero no lo elimina.
- Respeta los derechos de autor y los términos de cada plataforma. Eres responsable de
  tener derecho a descargar y analizar un video.

## Solución de problemas

| Código de error | Qué hacer |
| --- | --- |
| `missing_ytdlp`, `missing_ffmpeg`, `missing_faster_whisper` | Sigue los pasos de instalación. Si acabas de instalar ffmpeg, abre una terminal nueva. |
| `missing_js_runtime`, `missing_youtube_solver` | Instala Deno o Node.js 22+ y reinstala `"yt-dlp[default,curl-cffi]"`, con las comillas. |
| `outdated_ytdlp`, `extraction_failed` | Repite el comando `pip install -U` del paso 2. |
| `login_required`, `private_video` | Consulta [Videos que requieren iniciar sesión](#videos-que-requieren-iniciar-sesión). |
| `instagram_unreadable` | Normalmente no es un problema de sesión: yt-dlp no sabe leer algunas versiones de la página de Instagram. Reintenta y repite el comando `pip install -U` del paso 2, que agrega `curl-cffi` para evitar esa página. |
| `bot_check`, `rate_limited`, `network_blocked` | Espera, apaga la VPN o prueba con otra red. |
| `transcription_failed` | Revisa tu conexión la primera vez; luego prueba `--cpu` o `--whisper-model tiny`. |

Si Windows no encuentra `python`, desactiva las entradas de Python en *Configuración >
Aplicaciones > Alias de ejecución de aplicaciones* y vuelve a abrir la terminal.

## Actualización

```bash
claude plugin marketplace update p5patricio
claude plugin update watch-any-video@p5patricio
```

Repite también el comando `pip install -U` del paso 2 y después inicia una sesión nueva.

## Desinstalación

```bash
claude plugin uninstall watch-any-video@p5patricio
claude plugin marketplace remove p5patricio
```

Después borra la carpeta `.watch-any-video` de tu carpeta personal. Los modelos de voz
quedan en la caché de Hugging Face (`.cache/huggingface` en tu carpeta personal).

## Desarrollo

```bash
python -m pip install pytest
python -m pytest
```

Las pruebas generan sus propios videos con ffmpeg y nunca se conectan a una plataforma.

## Licencia

[MIT](LICENSE)
