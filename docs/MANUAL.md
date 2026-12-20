# Manual de usuario · Zona Edge

> Herramienta de análisis. **No apuesta por ti** y ningún modelo garantiza ganancias. Juega solo con dinero que puedas perder.

## 1. Publicar tu app y verla en el iPhone (una sola vez, ≈20 min)

Necesitas: una cuenta gratuita de GitHub y esta carpeta. **No necesitas saber programar.**

### 1.1 Crear tu cuenta y tu repositorio (esto lo haces tú)
1. Entra a <https://github.com/signup> y crea tu cuenta (correo + contraseña + verificación). *Yo no puedo crearla por ti.*
2. Arriba a la derecha pulsa **＋ → New repository**.
   * **Repository name:** `zona-edge` (o el que quieras).
   * **Public** (explicación abajo) → **Create repository**.

> **Público vs. privado.** Con GitHub gratis, la página (GitHub Pages) solo se publica desde un repositorio **público**. La app queda en
> una dirección larga que nadie conoce salvo que se la des, pero *cualquiera con el enlace puede abrirla* y puede ver tu historial de
> predicciones. **No hay contraseñas ni claves en el repositorio** (las claves van en “Secrets”). Si quieres acceso con contraseña real:
> (a) GitHub Pro (~4 USD/mes) permite Pages desde repositorio privado, pero el sitio sigue siendo accesible con el enlace; (b) Cloudflare Pages + Cloudflare Access
> (gratis hasta 50 usuarios) sí pide inicio de sesión por correo. Puedo prepararte la variante Cloudflare cuando lo pidas. *Verifica precios vigentes antes de pagar nada.*

### 1.2 Subir la carpeta (opción fácil: GitHub Desktop)
1. Descarga **GitHub Desktop** (gratis): <https://desktop.github.com> e inicia sesión.
2. **File → Add local repository…** y elige la carpeta del proyecto (si pide “crear repositorio”, acepta).
3. Escribe un resumen (“primera versión”) → **Commit to main** → **Publish repository** (desmarca “Keep this code private” si es tu elección pública).

*(Alternativa sin instalar nada: en la página del repositorio, **Add file → Upload files** y arrastra el contenido de la carpeta. Si son muchos archivos, súbelos en varias tandas.)*

### 1.3 Activar la publicación automática
1. En tu repositorio: **Settings → Pages → Build and deployment → Source: GitHub Actions**.
2. Pestaña **Actions** → si te pide permiso, **“I understand my workflows, enable them”**.
3. Elige **“Actualizar análisis y publicar la app”** → **Run workflow** → **Run workflow**. La primera vez tarda ~10-15 minutos (descarga ~80 MB de datos).
4. Cuando termine (círculo verde ✔), tu app está en: `https://TU-USUARIO.github.io/zona-edge/`

A partir de ahí **se actualiza sola**: todos los días y con más frecuencia de miércoles a lunes (lesiones y alineaciones).
Si algo falla verás una ❌ en *Actions* (y la app mostrará un aviso naranja cuando los datos tengan más de 30 h).

### 1.4 Instalarla en el iPhone
1. Abre el enlace en **Safari** (no en Chrome).
2. Botón **Compartir** (cuadro con flecha ↑) → **Añadir a pantalla de inicio** → **Añadir**.
3. Ábrela desde el ícono “Zona Edge”: pantalla completa y, sin internet, muestra los últimos datos descargados.

## 2. Usar la app

| Pantalla | Qué hace |
|---|---|
| **Inicio** | Todos los partidos de la semana (selector arriba), probabilidad del modelo vs. mercado sin vig, clima, bajas clave, alertas, titulares. |
| **Partido** (toca uno) | *Resumen:* marcador medio, margen, total, distribuciones, Confidence Score. *Mercados:* ML/spread/total con prob., EV, cuota justa, semáforo y clasificación; calculadora con **tu** línea. *Jugadores:* proyección de cada uno; escribe la línea y la cuota de tu casa. *Análisis:* argumentos, qué mueve el margen, matchups, lo que concede cada defensa, tendencias ATS/O‑U, titulares. *Escenarios.* |
| **Props** | Todas las estadísticas de todos los jugadores; escribe línea → prob. de más/menos, EV y clasificación. Toca el nombre para la gráfica de distribución, últimos partidos y desglose de confianza. |
| **Picks** | Tabla ordenable y filtrable (mercado, clasificación, confianza, prob., EV). Incluye los props con las líneas que escribiste. Botón para descargar el **Excel** de la semana. |
| **Parlay** | Agrega selecciones desde cualquier pantalla (“＋ Parlay”). Calcula probabilidad **conjunta** (simulaciones; correlación dentro del mismo partido), pierna más débil y “¿y si quito una?”. Compara contra la cuota total que te ofrezca la casa (útil para SGP). |
| **Escenarios** | “¿Y si juega/no juega X?” (redistribución de volumen) y ajustes manuales de margen/total con probabilidades al instante. |
| **Rendimiento** | Backtest honesto (modelo vs. mercado, ROI histórico por umbral de EV, calibración, props) y tu **registro real** (ledger) con ROI, acierto, drawdown. |
| **Guía** | Metodología, pesos del Confidence Score, limitaciones y fuentes con fecha/hora de la última actualización. |

### Cómo leer un pick
* **Prob. modelo** = probabilidad estimada (con push si la línea es entera). **Prob. mercado** = la de la casa sin su margen.
* **Edge** = prob. modelo − prob. de equilibrio de la cuota. **EV** = ganancia esperada por unidad apostada (puede ser negativa).
* **Semáforo** (🟢≥70 · 🟡60-69.9 · 🟠50-59.9 · 🔴<50) = *solo* la probabilidad de acertar. **No** es rentabilidad.
* **Confidence Score** = fiabilidad de la estimación (muestra, lesiones, volatilidad, backtest, frescura). Es independiente de la probabilidad.
* **Clasificación:** `VALOR POSIBLE` (EV positivo aun con el margen de error del modelo) · `VIGILAR` · `NO BET` · `EVITAR`.
* Las **alertas** avisan si el edge es menor que el error del modelo, si la confianza es baja o si la probabilidad es sospechosamente extrema.

### Dónde conseguir líneas de props
**Las líneas de DraftKings ya vienen escritas** en *Props* y en cada partido (vienen del feed público de ESPN, con la línea de apertura).
Solo falta el momio: escríbelo y verás EV y clasificación. Sin momio solo se muestra la probabilidad. Si tu casa tiene otra línea, cámbiala.
El feed es no oficial: puede atrasarse o dejar de funcionar, así que confirma la línea en tu casa antes de apostar.

Otras formas:
1. **A mano (gratis, siempre disponible):** en *Props* o en el partido, escribe la línea y cuota que ves en tu casa. Se guarda en tu iPhone.
2. **The Odds API (opcional):** ver §3.
3. **Archivo manual:** copia `data/manual_odds.example.csv` como `data/manual_odds.csv`, edítalo y sube el cambio.

## 3. Conectar The Odds API (opcional)

1. Regístrate en <https://the-odds-api.com> (plan gratuito: **500 créditos/mes**). *Lo haces tú; yo no puedo crear cuentas.*
2. Copia tu API key de tu correo/panel.
3. En GitHub: tu repositorio → **Settings → Secrets and variables → Actions → New repository secret** → nombre **`ODDS_API_KEY`**, valor = tu clave → *Add secret*.
4. Pestaña **Variables** (mismo lugar) → *New repository variable*: `ODDS_MONTHLY_BUDGET` = `400` (tope propio para no agotar el plan).
5. Lanza el workflow otra vez. En *Guía → Fuentes* verás “The Odds API (activa)” y los créditos usados.

**Costos y qué esperar.** Cada llamada gasta créditos = mercados × regiones. Las líneas de partido (3 mercados) cuestan 3; cada mercado de props cuesta 1 *por partido*.
Una semana completa de 5 mercados de props ≈ 80 créditos + 3 → con 500 créditos alcanzan ~5-6 semanas al mes con una ejecución diaria **no**: por eso el sistema consulta props
una vez por tanda, nunca excede `ODDS_MONTHLY_BUDGET` y se detiene avisando. **No he podido verificar que el plan gratuito incluya mercados de props de jugadores**; si no los incluye
la API responderá error (se registra en *Guía → Limitaciones*) y seguirás usando líneas escritas a mano.

| Opción de pago | Beneficio | Costo (verifica en su web) | ¿Vale la pena ahora? |
|---|---|---|---|
| The Odds API plan de pago (~30 USD/mes, ~20 000 créditos) | Props de varias casas todos los días y líneas más frescas | ~30 USD/mes | Solo si confirmas que los props están disponibles y quieres líneas automáticas. Primero prueba el gratuito. |
| Datos de pago (PFF, FTN, SportsDataIO) | Presión, bloqueo, cobertura, proyecciones propias | Varía, normalmente decenas de USD/mes | **No** hasta demostrar en backtest que una variable aporta; no hay forma de comprobar su valor sin pagarla, y las pruebas con variables de contexto gratuitas no mejoraron el modelo. |
| GitHub Pro / Cloudflare Access | Acceso con contraseña | ~4 USD/mes / gratis | Si te importa que nadie vea tu historial. |

## 4. Mantenimiento

* **Actualizar la app/código:** reemplaza archivos en el repositorio (GitHub Desktop → *Fetch/Pull origin* → *Commit* → *Push*). Los cambios se aplican en la siguiente ejecución programada; para verlos ya, usa *Run workflow*.
* **Forzar una actualización:** *Actions → Actualizar análisis → Run workflow*.
* **Recalibrar proyecciones de jugadores:** automático el día 1 de cada mes (*Recalibrar…*), o a mano en *Actions*.
* **Ver el historial real:** archivo `ledger/predictions.csv` (ábrelo con Excel). Cada fila lleva fecha/hora de emisión y versión del modelo. Nunca se reescribe.
* **Base de datos SQLite local:** se crea al correr en tu computadora en `data/zona_edge.sqlite` (ábrela con *DB Browser for SQLite*).
* **Versiones del modelo:** cada ejecución guarda `model_version` (huella del código). Para volver atrás: *GitHub → historial de commits → Revert*.
* **Clima histórico:** el pipeline lo descarga poco a poco con `--wx-backfill N` (en el workflow manual, campo “weather_backfill”). Si no lo haces, usa temperatura/viento medidos que trae nflverse.

## 5. Problemas frecuentes

| Síntoma | Qué hacer |
|---|---|
| La app dice “Aún no hay datos” | El primer workflow no ha terminado o falló: revisa *Actions*. |
| Punto naranja junto a “hace X h” | Datos con más de 30 h: revisa *Actions* (¿❌?) y vuelve a lanzar. |
| No salen props | Aún no hay reporte de lesiones de esa semana (semana “preliminar”) o el partido ya terminó. |
| En el iPhone no se actualiza | Cierra la app por completo y ábrela; la caché se refresca al conectarse. |
| El workflow falla en “Pruebas automáticas” | Una prueba detectó un problema; abre el log, copia el error y pídele ayuda a Claude con ese texto. |
