---
name: motion-kit
description: "Referencia de los motores de creación del kit (Remotion, HyperFrames, Prompt Motion): cuál usar, dónde están y qué skills cargar para escribir una composición, y el bucle render → verificación → exportación. Usar después de universal-motion-director, cuando el vídeo se crea desde cero. Para tratar un vídeo entregado: video-workflows; para montar: media-ingestion-and-edit."
---

# Motion Design Kit — enrutador

El kit tiene varios motores de vídeo y ElevenLabs como opción de audio de pago. Este archivo
decide **qué usar** y luego delega. Raíz del kit: la carpeta que contiene `CLAUDE.md` (ver `LEEME.md`). El audio es local por defecto; ElevenLabs solo con un «sí» para cada llamada.

## 0. Enrutar y dirección creativa

Si aún no hay `project.json`, empieza por **`universal-motion-director`**: lee los archivos y elige el camino. Este archivo detalla el camino Remotion.


Para cualquier brief nuevo, aplicar primero la skill **`motion-director`**: preguntas que
falten → **3 direcciones creativas** → elección del usuario → storyboard (`video-storyboard`)
→ especificaciones (`motion-fundamentals`, `ui-microinteractions`), versión sobria + audaz.
Solo pasar a la producción tras la validación (salvo que el usuario diga «ve directo»).

## 1. Brief mínimo

Plataforma · objetivo · duración · assets (logo, imágenes, vídeos, música, voz, URL) · tono /
paleta. Si falta algo no bloqueante, elegir un valor por defecto y decirlo.
Formatos y duraciones: `references/formats.md`. Estructuras narrativas: `references/storytelling.md`.

## 2. Elegir el motor

| Necesidad | Motor | Dónde | Skills |
|---|---|---|---|
| Promo, Reel de texto, logo, datos, varios formatos desde un mismo código, props editables | **Remotion** (React) | `template/` | `remotion-motion-graphics`, `remotion-best-practices` (+ `remotion-captions`, `remotion-render`…) |
| Vídeo HTML/CSS/GSAP, lanzamiento de producto, explainer, presentación, web → vídeo | **HyperFrames** (HeyGen) | `hyperframes-starter/` | `hyperframes`, `general-video`, `product-launch-video`, `motion-graphics`, `faceless-explainer`, `music-to-video`… |
| Estilo **prompt-motion.com**: UI que se transforma con un cursor, showreel, HUD negro/naranja, bucle al BPM | **Prompt Motion** (HTML `seek(t)`) | `prompt-motion/` | `prompt-motion-style` (+ `claude-motion-design` para proyectos largos) |
| **Tratar un vídeo entregado** (pódcast, entrevista, tutorial, cara a cámara): quitar silencios, extractos, vertical, subtítulos, traducciones, capítulos | **Tratamientos del kit** (FFmpeg, local) | raíz del kit | `video-workflows` |
| Montaje de cara a cámara con tomas repetidas y errores que quitar, B-roll | **Herk Edit Kit** (opcional) | `workspaces/herk-edit-kit/` → abrir Claude **dentro de esa carpeta** | `make-a-video`, `short-form-edit`, `cut-mistakes`, `video-storytelling` |
| Film de lanzamiento «de agencia», remake de un vídeo de referencia | **HTML + Playwright + ffmpeg** | skill global | `claude-motion-design` |
| Explainer con voz en off sincronizada | Remotion o HyperFrames | — | `explainer-default` / `explainer-engaging` / `explainer-high-energy`, `motion-broll` |

Principios transversales: `motion-fundamentals`, `motion-design` (LottieFiles), `gsap-*` al escribir GSAP.

**Por defecto**: Remotion para diseño puro y varios formatos; HyperFrames si se quiere
HTML/GSAP o una de sus skills encaja exactamente; Prompt Motion para el look «Dribbble / showreel».

## 3. Audio y voz con ElevenLabs

Audio local gratuito: `python -m universal.cli voice`. **ElevenLabs** es de pago: cada llamada necesita un «sí» (conector de Claude o API key, ver `LEEME.md`):

| Necesidad | Skill / herramienta |
|---|---|
| Voz en off | `text-to-speech` (o la herramienta de voz del conector ElevenLabs) |
| Música de fondo | `music` (requiere API key o el conector ElevenLabs completo) |
| Efectos de sonido (whoosh, clic, impacto) | `sound-effects` |
| Transcripción → subtítulos | `speech-to-text` |
| Configurar / comprobar la API key | `setup-api-key` |

**Precio antes del «sí»**, sea cual sea la herramienta de voz: `python -m universal.cli voice-cost --voice-id <id> --text-file <guion> --language <es|fr|en>` es gratis y da los créditos con la tarifa de la voz (algunas voces de la biblioteca cuestan dos o tres veces más por carácter; `--voice-id` se repite para comparar). Pide el «sí» con esa cifra y genera con `voice --provider elevenlabs --approve --max-credits <cifra>` (en Python, `max_credits=`): el kit no llama si la estimación la supera y lee el cargo real en el historial de la cuenta (`credits_billed_now`). Medido en 2026: efectos de sonido, 10 créditos por segundo pedido; música, 30 créditos por segundo.

Flujo: escribir el guion con los tiempos del storyboard → generar la voz → medir su duración
(`ffprobe`) y ajustar las escenas a ella → generar música (BPM del storyboard) y efectos →
mezclar con `template/scripts/ffmpeg/add-audio.ps1` (ducking automático) o con `<Audio>` en Remotion.
Guardar los archivos en `template/public/audio/` (`voz/`, `musica/`, `sfx/`).
Sin conector ni API key: voz local si existe en el idioma, si no, avisar y renderizar sin sonido.

## 4. Bibliotecas de animación en `template/`

| Librería | Uso | Componente / helper |
|---|---|---|
| Remotion `spring`/`interpolate` | base de todo | `KineticText`, `CTA`, `Background`, `Grain` |
| **GSAP** | timelines complejas, letra a letra, easings ricos | `src/lib/gsap.ts` → `useGsapTimeline()` (timeline en pausa + `seek(frame/fps)`), ejemplo `GsapTitle` |
| **Motion** (motion.dev) | springs físicos, `interpolate` con varios keyframes, `backOut`/`anticipate` | `MotionStats` — solo funciones puras, nunca `<motion.div>` (tiempo real ≠ render por fotograma) |
| **lottie-web** con `@remotion/lottie` | iconos/ilustraciones animadas de After Effects o LottieFiles | `LottieClip src="lottie/x.json"` |

Regla de oro: **toda animación depende del fotograma actual**. Nada de `setTimeout`,
`transition`/`animation` CSS ni `requestAnimationFrame`.

## 5. Flujo Remotion (template)

1. **Una película propia va en `template/src/proyectos/<proyecto>/`**, nunca en `src/compositions/` (la plantilla que se comparte).
   Un `registro.tsx` que exporta `Registro` con sus `<Composition>` basta: aparece sola, sin tocar `Root.tsx`. Medios en
   `template/public/universal/<proyecto>/`. Las dos carpetas quedan fuera de git y del ZIP.
2. Punto de partida: copiar una composición de `src/compositions/` o cambiar sus props
   (esquema zod → editable en el Studio). Paleta con la prop `palette` (`src/theme.ts`).
3. Desde la raíz del kit, no con `npx remotion`: el kit prepara el proyecto una sola vez (cada llamada directa vuelve a copiar
   todos los medios) y limpia los temporales. `python -m universal.cli creation list` da los identificadores.
4. **Verificar antes de entregar**: `python -m universal.cli creation still <Id> --at 0.5,3,12 -o out/<proyecto>/cuadros`
   (segundos: hook, mitad, CTA; todas las imágenes salen juntas) y **mirarlas**. Corregir. Repetir.
5. Renderizar: `python -m universal.cli creation render <Id> -o out/<proyecto>/<nombre>.mp4 --profile draft|review|final`
   (`--props datos.json` para cambiar el contenido). Varios formatos a la vez: `.\scripts\render-all.ps1 -Filtro Promo`.
6. El render termina con el control de calidad y sus pruebas en `<nombre>-preuves/`: mirar la planche y los fotogramas.
   Un negro, una pausa o un silencio buscado se declara: `--intended black,freeze,silence,no-audio`.
7. Exportar: `.\scripts\ffmpeg\social-export.ps1 <vídeo>.mp4 -Plataforma instagram` (normaliza a -14 LUFS).
8. Control de calidad: `.\scripts\control-calidad.ps1 out\<nombre>-instagram.mp4 -Proyecto "<nombre>" -Plataforma instagram`
   → corregir lo que salga en MEJORAR, luego retrospectiva y perfil (skill `motion-memoria`, parte B).

## 6. Assets

- **Web / app que promocionar** → skill `playwright-capture` o `python -m universal.cli hyperframes capture <url>`.
- **Grabaciones** → `scripts/ffmpeg/prepare-footage.ps1` (recorte al formato + 30 fps).
- **Audio** → sección 3 (ElevenLabs).
- **Subtítulos** → `remotion-captions` (Remotion) o `embedded-captions` (HyperFrames).
- Comandos ffmpeg avanzados → skill `ffmpeg-video`.

## 7. Checklist de calidad (no entregar si falla un punto)

- Hook legible en los **2 primeros segundos**, texto ≥ 5 % de la altura en móvil.
- HyperFrames: siempre con `python -m universal.cli hyperframes <orden> <carpeta>` (`check`, `render`, `add <bloque> --dir <carpeta>`…), nunca `npx hyperframes`: sin eso descarga su propio navegador (129 MB) sin preguntar. `check` avisa también del primer fotograma vacío, de una última línea que no da tiempo a leer y del contraste. Corregir, no ignorar.
- Texto fuera de las zonas tapadas (Reels/TikTok: 14 % arriba, 20 % abajo, 12 % derecha).
- Ninguna animación lineal, entradas en stagger, salidas más rápidas que las entradas.
- Nunca fondo plano: degradado animado + grano/viñeta.
- Final con CTA claro (≥ 2 s en pantalla) en todo vídeo promocional.
- Audio: voz inteligible, música por debajo de la voz, subtítulos (la mayoría lo ve sin sonido).
- Exportación H.264 / yuv420p / AAC / faststart (el script lo hace).
