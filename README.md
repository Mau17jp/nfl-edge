# Zona Edge · Plataforma de análisis predictivo de la NFL

Plataforma **privada, automática y gratuita** para analizar los partidos de cada semana de la NFL:
probabilidades, marcadores simulados (Monte Carlo), proyecciones de jugadores, comparación con las líneas del mercado,
valor esperado (EV), semáforo de riesgo, Confidence Score, parlays con correlación, escenarios y seguimiento del rendimiento real.

* Se actualiza **sola** (GitHub Actions, gratis) y se ve como una **app en tu iPhone** (PWA instalable desde Safari).
* **No apuesta por ti.** Nunca coloca apuestas.
* **No inventa datos.** Todo sale de fuentes públicas (nflverse, Open-Meteo, ESPN) o de líneas que tú escribas / The Odds API.
* **Honestidad ante todo:** el backtest muestra que el mercado iguala o supera al modelo en partidos; la app lo dice y
  limita las recomendaciones en consecuencia (ver pestaña *Rendimiento*).

## Qué hay en la carpeta

```
nfledge/            código Python (modelos, simulación, picks, exportación)
  data_download.py    descarga y caché de nflverse (calendario+líneas, jugadas, estadísticas, lesiones, snaps, plantillas)
  team_games.py       métricas por equipo/partido, contexto (viaje, descanso, techo, no-vig del mercado)
  weather.py          clima (Open-Meteo: pronóstico e histórico)
  ratings.py          ratings ajustados por rival (ridge con peso por recencia) y Elo, walk-forward
  game_model.py / game_predict.py   modelo de margen y total, ensamble con mercado, push y números clave
  players.py / props_model.py / injuries.py / week_inputs.py   capa de jugadores y disponibilidad (empírica)
  simulate.py         Monte Carlo coherente (marcador → TD/FG → volumen → jugadores)
  picks.py / risk.py  probabilidades, EV con push, semáforo, Confidence Score, alertas, clasificación
  odds_fetch.py       The Odds API (opcional, con presupuesto de créditos) y líneas manuales
  ledger.py           registro de predicciones que solo se añade + liquidación + ROI/calibración/CLV
  recalibrate.py      corrige el sesgo de las proyecciones de jugadores (aprendido del backtest)
  market_check.py     las compara con líneas reales y modera su exceso de seguridad
  espn_lines.py       líneas de props de DraftKings (feed público no oficial)
  news.py, db.py, export_excel.py, export_web.py, pipeline.py, calibrate.py
web/                la app (HTML/CSS/JS sin dependencias) + web/data (se genera sola)
tests/              pruebas automáticas (pytest)
ledger/             historial real de predicciones (CSV) – se versiona
data/models/        tabla empírica de disponibilidad y backtest de props
docs/               MANUAL.md (usuario), METODOLOGIA.md (cómo funciona y qué NO sabe hacer)
.github/workflows/  actualización automática diaria + recalibración mensual
```

## Empezar (sin programar)

Sigue **[docs/MANUAL.md](docs/MANUAL.md)**, sección “Publicar tu app y verla en el iPhone” (≈20 minutos, una sola vez).
Resumen: crear cuenta en GitHub → subir esta carpeta → activar Pages → pulsar “Run workflow” → abrir el enlace en Safari →
“Añadir a pantalla de inicio”.

## Probarlo en tu computadora (opcional)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q                       # 34 pruebas
python -m nfledge.pipeline                # descarga datos, simula y genera web/data (≈1-2 min)
python -m http.server 8765 --directory web  # abre http://localhost:8765
```

Opciones útiles: `--offline` (no descarga), `--sims 5000` (más rápido), `--no-odds` (no consulta The Odds API),
`--no-ledger` (no escribe el historial).

## Variables de entorno (nunca en archivos del repositorio)

| Variable | Para qué | Dónde |
|---|---|---|
| `ODDS_API_KEY` | líneas de casas y props (opcional) | local: archivo `.env` · GitHub: *Settings → Secrets → Actions* |
| `ODDS_MONTHLY_BUDGET` | tope de créditos al mes (por defecto 400 de 500 gratis) | `.env` o *Variables* de GitHub |
| `ODDS_BOOKMAKERS` | casas preferidas (coma) | idem |
| `ODDS_PROP_MARKETS` | mercados de props a pedir | idem |
| `N_SIMS` | simulaciones por partido (20 000 por defecto) | idem |

Copia `.env.example` a `.env` para uso local. `.env` está en `.gitignore`.

## Estado del proyecto (resumen honesto)

* ✔ Datos, modelos, simulación, picks, ledger, app, automatización, Excel y SQLite funcionando y probados.
* ✔ Backtest walk-forward de partidos (2022-2026) y de proyecciones de jugadores (2024-2026).
* ✖ **Sin ventaja demostrada sobre el mercado** en spread/ML/total. En props, frente a líneas de cierre de DraftKings (2026) la ventaja es muy pequeña y no hay momios históricos para medir ROI.
* ✖ Variables que requieren datos de pago (PFF pass-block/run-block win rate, presión/blitz, cobertura, DVOA) no están incluidas.

Más detalle en **docs/METODOLOGIA.md**.
