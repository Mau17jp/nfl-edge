# Metodología y límites · Zona Edge

Este documento explica **cómo** se calcula cada número y, sobre todo, **qué no sabe hacer** el sistema.

## 1. Flujo de datos

nflverse (calendario + líneas de consenso, jugadas, estadísticas, snaps, lesiones, plantillas) → métricas por equipo/partido →
ratings ajustados por rival → modelo de margen/total → simulación Monte Carlo coherente → probabilidades de mercados y props →
EV/semáforo/Confidence → archivos JSON estáticos → app. Clima: Open-Meteo. Titulares: feed público de ESPN. Líneas de casas: The Odds API (opcional) o escritas por ti.

Cada archivo exportado lleva fecha/hora (UTC) de generación y la app muestra la antigüedad de cada fuente (botón “hace X”).

## 2. Modelo de partidos

* **Ratings por equipo** (EPA por pase/carrera, success rate, puntos, ritmo, sacks…): regresión ridge ajustada por rival, con peso por recencia (vida media 10 semanas) y efecto QB aparte. Elo como referencia.
* **Margen y total:** ridge “puro” y ensamble con la línea del mercado (stacking). El spread de nflverse usa `spread_line > 0` = local favorito.
* **Marcadores simulados** → PMF de margen y total con **números clave** (3, 6, 7, 10, 14) y resolución de empates por tiempo extra (empate 0,3 %).
* **Push:** líneas enteras tienen probabilidad de push; el EV la trata como devolución, no como derrota.

### Resultado del backtest walk-forward 2022-2026 (1 348 partidos, sin fuga de información)

| Predictor | Error margen (MAE) | Error total (MAE) | Brier (gana local) |
|---|---|---|---|
| Mercado (cierre) | 9,51 | 10,25 | 0,2095 |
| Modelo + mercado | 9,53 | 10,24 | 0,2106 |
| Modelo solo | 9,87 | 10,46 | 0,2205 |

**Conclusión honesta:** el modelo no supera al mercado. Apostar todos los “edges” históricos del modelo (spread y total, 2022+) tuvo **ROI negativo**, y empeora con umbrales de EV más altos
(los edges grandes son ruido). Ninguna variable de contexto (descanso, viaje, clima, superficie, horario) mejoró de forma medible el margen.
Por eso, en partidos la app solo puede clasificar `NO BET` o `EVITAR`.

## 3. Proyecciones de jugadores

Volumen (intentos, acarreos, targets) × participación × eficiencia, condicionado al “guion” del partido (puntos de cada equipo), con:

* disponibilidad como Bernoulli, con probabilidades **empíricas** por (estado de lesión × práctica × posición) y una tabla para jugadores sin reporte;
* participaciones con ruido Dirichlet, yardas con gamma, QB = suma de sus receptores, factor latente de equipo correlacionado con los puntos;
* distribuciones guardadas como 101 cuantiles (yardas) o PMF (conteos).

**Backtest 2024-2026 (rolling):** el MAE del modelo es menor que el de un promedio móvil exponencial en todas las estadísticas; sesgo medio entre −5,3 % y +4,4 %;
cobertura del intervalo 80 % entre 75 % y 83 %. El score de confianza se validó: el error relativo crece con la volatilidad y baja con más muestra
(`data/models/props_backtest.json → validacion_confianza`).

**Lo que NO se puede probar gratis:** rentabilidad de props. Hay líneas de la temporada en curso (vía ESPN) pero no sus momios. La app lo avisa en cada pick de props.

### Corrección de sesgo y moderación frente a líneas reales (2026-12-19)

1. **Sesgo (`recalibrate.py`).** En el backtest, lo real superaba la mediana del modelo en 53-57 % de los casos en recepciones y carreras.
   Se corrige cada distribución con la curva aprendida del backtest. Ajustando con 2024-25 y midiendo en 2026 quedó en 49-51 %.
2. **Exceso de seguridad (`market_check.py`).** Contra líneas de **cierre** de DraftKings (2026, semanas 1-15, 5 799 casos con
   resultado), "Más" salió 47,6 % (el modelo corregido decía 46,8 %), pero sus probabilidades eran demasiado extremas:
   peor que una moneda (Brier 0,258 en la 2ª mitad contra 0,250). Se modera con `logit(P) = a + b·logit(modelo)`
   (a ≈ −0,07, b ≈ 0,18). Ajustando en la primera mitad y midiendo en la segunda: Brier 0,2489, contra 0,2495 de decir
   siempre la frecuencia histórica de "Más". **La ventaja es casi nula**; lo que sí aciertan las cifras moderadas es su
   nivel (dijo 56 %, pasó 58 %, 163 casos).
3. Si el modelo discrepa del mercado en 80 % o más, o no hay línea de referencia, nunca pasa de `NO BET`.

Límites de la prueba: una sola temporada; solo jugadores que jugaron; no hay momios históricos (no se puede medir ROI);
las horas del feed van ~3 h adelantadas y se corrigen antes de descartar movimientos en vivo.

### Props recomendados por hit rate y matchup (2026-12-27)

La app recomienda props sin mirar cuotas (`trends.py`). Para cada jugador con línea de DraftKings se calculan dos señales:

* **Hit rate:** en cuántos de sus últimos 8 partidos superó la línea (se exigen 5 partidos válidos; 5 de 8 o más = alto, 3 de 8 o menos = bajo).
* **Matchup:** cuánto concede la defensa rival a esa posición frente al promedio de la liga (últimos 8 partidos de la defensa; ±8 % = flojo/duro).

Se recomienda «Más» o «Menos» solo cuando las dos señales apuntan al mismo lado. Se ignoran líneas muy bajas (jugadores de poco uso).

**Medición (`trends_backtest.py`, líneas de cierre de DraftKings 2026, semanas 4-16, solo datos anteriores a cada partido):**
837 recomendaciones, acierto 52,7 % (intervalo 49-56 %). «Menos»: 55,2 % (sin ninguna señal ya acierta 52,8 %); «Más»: 48,0 % (base 47,2 %).
Primera mitad de la temporada 55 %, segunda 49 %. Solo hit rate: «Más» salió 49 % cuando era alto y 47 % cuando era bajo. Solo matchup: 47,1 % contra
defensas flojas y 46,9 % contra duras, es decir, **el matchup por sí solo no predijo nada** (la línea de la casa ya lo incluye).
Conclusión: con cuota −110 hace falta 52,4 %; esto es una guía de tendencias, **no una ventaja demostrada**. La medición se actualiza con `python -m nfledge.calibrate`.

### Marcadores en vivo
La app consulta el marcador público de ESPN directamente desde el navegador (cada 20 s con partidos en juego o por empezar; cada 3 min si no).
Si ESPN no responde se muestran los últimos datos publicados. Las proyecciones y los props siguen actualizándose con el flujo automático.

## 4. Probabilidad, EV y robustez

* `EV = p·(cuota decimal − 1) − (1 − p − p_push)·1` por unidad apostada.
* `Edge = p_modelo − p_equilibrio` (1/cuota decimal). No-vig de dos vías con normalización proporcional.
* **Robustez:** se repite el cálculo desplazando la media ±*margen de error del modelo* (`MODEL_ERROR_MARGIN` por estadística, en `risk.py`). Si el EV pasa a negativo con ese desplazamiento → no es “valor robusto”.

## 5. Semáforo y Confidence Score

* **Semáforo (solo probabilidad):** 🟢 ≥ 70 % · 🟡 60–69,99 · 🟠 50–59,99 · 🔴 < 50.
* **Confidence Score 0–100 (independiente de la probabilidad):** combinación ponderada y transparente de 8 componentes: muestra, volatilidad, acuerdo entre modelos, lesiones, guion de partido,
  backtest, calidad de datos y recencia. Los pesos están en `risk.py` (`WEIGHTS_PROP`, `WEIGHTS_GAME`); son **heurísticos documentados**, no “óptimos”. No son una probabilidad.
  En partidos se limita a 60 mientras el modelo no supere al mercado en el backtest.
* **Clasificación:** `VALOR POSIBLE` (EV robusto > 0, confianza ≥ 50, mercado “probado”), `VIGILAR`, `NO BET`, `EVITAR`.
  Una probabilidad ≥ 85 % frente a una línea de mercado se trata como sospecha de dato faltante y nunca pasa de `VIGILAR`.
* **Alertas:** edge menor que el error del modelo, dependencia de una variable incierta, jugador dudoso, datos viejos, falta de backtest de rentabilidad.

## 6. Parlays

Se evalúan sobre las **mismas simulaciones** del partido, de modo que la correlación entre piernas del mismo partido (QB ↔ receptores ↔ total ↔ margen) queda incluida.
Piernas de partidos distintos se tratan como independientes (aproximación; hay correlación pequeña por clima/semana que no se modela).
Se muestran: probabilidad conjunta, comparación con independencia, cuota justa, EV (con push), pierna más débil y “¿y si quito una?”.

## 7. Registro de predicciones (ledger)

`ledger/predictions.csv` solo se **añade**: cada fila lleva fecha/hora, versión del modelo y probabilidad; se liquida con el resultado real (`settle`).
El rendimiento mostrado como “real” sale únicamente de ahí. **No se mezcla con simulaciones ni backtests.**
Pendiente de mejora: actualización automática de la línea de cierre para medir CLV.

## 8. Variables que se pidieron y no están (y por qué)

| Variable | Estado |
|---|---|
| Pass-block / run-block win rate (PFF), presión, blitz, esquemas de cobertura, DVOA | No disponibles gratis. Se usan EPA/success rate/tasa de sacks ajustados por rival como sustitutos. |
| Líneas de apertura, movimiento de línea, CLV histórico | Solo hay línea de cierre/consenso gratuita; CLV se medirá hacia adelante con el ledger. |
| Líneas históricas de props | No gratuitas → no hay backtest de ROI de props. Las líneas actuales son de DraftKings vía el feed no oficial de ESPN (sin momios; puede dejar de funcionar). |
| Efecto de “jugador X fuera” sobre el marcador | Sin datos gratuitos fiables que lo validen; los escenarios redistribuyen volumen y el ajuste del marcador es manual. |
| Lesiones en juego, clima exacto del kickoff futuro | Se usa el último reporte y el pronóstico disponible; ambos cambian. |

## 9. Reglas del sistema

No apuesta automáticamente · no garantiza ganancias · no inventa datos · muestra “NO BET” cuando no hay evidencia · marca como preliminares las semanas futuras · cada número lleva fuente y fecha.
