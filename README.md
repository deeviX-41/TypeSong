# TypeSong

Type trainer local: escribes la letra de una canción **en inglés** mientras ves la
**traducción al español** debajo, y mides tu velocidad.

```
  Perfect — Ed Sheeran                                  Línea 3 / 42

  I found a love, for me
  He encontrado un amor, para mí

  H e   e n c o n t r a d o   _ a m o r _   _ p a r a _ m í
  ▓▓▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░

  58 ppm · 96% · 1 err · 0:04
```

## Instalación

```bash
./setup.sh
./run.sh        # en la terminal actual
./run-gui.sh    # en una ventana de Alacritty con la fuente a 16
```

> Este Python (3.14 de Debian) viene sin `pip` ni `ensurepip`, por lo que
> `python3 -m venv` falla. `setup.sh` crea el venv con `--without-pip` e
> instala `pip` con el bootstrap oficial de PyPA.

## Uso

No hace falta usar `Tab` en ningún sitio: cada pantalla muestra abajo las
teclas que tiene disponibles.

| Pantalla | Teclas |
|---|---|
| **Inicio** | `Ctrl+S` buscar · `Ctrl+L` biblioteca · `Ctrl+P` paleta · `Ctrl+Q` salir |
| **Búsqueda** | `↑↓` elegir · `Enter` instalar · `Esc` volver |
| **Biblioteca** | `↑↓` elegir · `Enter` abrir · `d` borrar · `/` filtrar · `Esc` volver |
| **Trainer** | `Tab` saltar · `Ctrl+R` reiniciar · `F2` ritmo · `Esc` salir |

En la búsqueda el foco se queda en el cuadro de texto, así que puedes seguir
escribiendo mientras eliges con las flechas. En la biblioteca el foco arranca
en la lista y el filtro se activa con `/` (se ve atenuado para que se note).

Al abrir una pista eliges qué porcentaje practicar (25% por defecto). La
elección se guarda para esa pista.

Un error no bloquea: se marca en rojo y puedes seguir escribiendo. Si te
adelantas (p. ej. escribes `Iswould` sobre `I would`), el espacio esperado
también se marca en rojo en la letra de la canción.

Desde la terminal:

```bash
typesong buscar teenagers      # busca e imprime resultados
typesong biblioteca            # lista lo instalado
typesong                      # abre la TUI
```

## Cómo funciona

**El alineado de línea es exacto.** Es la pieza central del proyecto. En vez de
traducir línea por línea —lo que desalinea cuando el traductor reordena la
frase— se traduce el *verso completo* en una sola llamada. Los dos traductores
conservan los saltos de línea de la entrada, así que la línea *i* de la salida
corresponde a la línea *i* de la entrada. Cero heurísticas.

**El resaltado palabra a palabra es decorativo.** La verdad del trainer es
siempre la línea en inglés. El emparejamiento entre palabras de dos idiomas es
intrínsecamente frágil (`love` ≠ `amor`, `kids` ≠ `niños`), así que se resuelve
en dos pasos: primero se fijan **anclas** (los pares donde un candidato de
traducción coincide de verdad) y luego se **interpola** proporcionalmente entre
ellas. Así el resaltado nunca salta a una palabra equivocada.

## Tamaño de fuente

En una TUI de terminal el tamaño de fuente lo fija el emulador, no la
aplicación. `run-gui.sh` abre una ventana de Alacritty con `font.size=16` solo
para TypeSong, sin tocar tu configuración global. Puedes cambiarlo con
`TYPESONG_FONT_SIZE=18 ./run-gui.sh`.

## Modo ritmo

Las canciones de `lrclib` traen marcas de tiempo (`[mm:ss.xx]`), y en algunos
casos incluso sincronización **por palabra**. Con `F2` el trainer muestra una
barra con la posición dentro de la canción y cuánto falta para la siguiente
línea, para practicar al ritmo de la canción en vez de a tu propio ritmo.

## APIs (todas sin API key)

| Uso | Servicio |
|---|---|
| Buscar canción (artista, título, álbum, género) | iTunes Search API |
| Letra + marcas de tiempo | lrclib.net |
| Letra (respaldo) | lyrics.ovh |
| Traducción EN→ES | Google (`clients5.google.com/translate_a/t`) |
| Traducción (respaldo) | MyMemory |

Google es el motor principal: da mejor calidad que MyMemory y además
*descensura* las groserías, que es lo que se quiere aquí. MyMemory queda de
respaldo y se le puede subir la cuota pasando un email en la configuración.

## Estructura

```
teclas/
├── app.py            App Textual + paleta de comandos
├── http.py           cliente HTTP con reintentos
├── search.py         iTunes + lrclib, deduplicación y limpieza de títulos
├── lyrics.py         descarga y limpieza de letra (tags LRC, créditos)
├── translate.py      traducción por verso con alineado exacto
├── align.py          emparejamiento palabra a palabra (cosmético)
├── store.py          SQLite: biblioteca, caché y marcas
├── stats.py          ppm, precisión, errores
├── lrc.py            marcas de tiempo (LRC)
└── screens/          search · library · trainer
```

## Datos

Todo vive en `data/teclas.db` (ignorado por git): biblioteca, caché de
traducciones y marcas de velocidad. Una canción instalada se abre sin red y al
instante.

## Licencia

MIT
