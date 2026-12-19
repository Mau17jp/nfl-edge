"""Confidence Score (0-100), alertas y clasificación de recomendaciones.

IMPORTANTE – qué es y qué NO es el Confidence Score
---------------------------------------------------
* NO es la probabilidad del evento. Una probabilidad de 75 % con datos pobres tiene confianza baja; una de 52 % con
  datos excelentes puede tener confianza alta.
* Mide qué tan *fiable* es la estimación: tamaño de muestra, estabilidad del jugador/equipo, incertidumbre de lesiones,
  volatilidad del mercado estadístico, acuerdo entre modelos, sensibilidad al guion del partido, desempeño real del
  modelo en el backtest para ese tipo de apuesta y frescura de los datos.
* Los pesos son una heurística documentada (no óptimos) y están a la vista aquí. Se pueden cambiar desde un solo lugar.
  Parte de los componentes (`backtest`) se alimenta del backtest real; el resto son reglas explícitas.
* El score NO incluye el "edge" (así que no se contamina con la probabilidad).
"""
from __future__ import annotations
import numpy as np

# ------------------------------------------------------------------ pesos (suman 1.0)
WEIGHTS_PROP = {
    "muestra": 0.10, "volatilidad": 0.28, "acuerdo_modelos": 0.10, "lesiones": 0.17,
    "guion": 0.10, "backtest": 0.15, "calidad_datos": 0.05, "recencia": 0.05,
}
WEIGHTS_GAME = {
    "muestra": 0.15, "volatilidad": 0.20, "acuerdo_modelos": 0.15, "lesiones": 0.15,
    "guion": 0.00, "backtest": 0.20, "calidad_datos": 0.10, "recencia": 0.05,
}
COMPONENT_HELP = {
    "muestra": "Cuántos partidos efectivos respaldan la estimación (más partidos = más fiable).",
    "volatilidad": "Qué tan dispersa es la distribución del resultado (coeficiente de variación): alta dispersión = menos fiable.",
    "acuerdo_modelos": "Coincidencia entre nuestro modelo y la referencia simple (promedio reciente / mercado).",
    "lesiones": "Incertidumbre por jugadores dudosos (la que más mueve las proyecciones).",
    "guion": "Sensibilidad del resultado al guion del partido (si el partido se desvía de lo esperado).",
    "backtest": "Desempeño real del modelo en el backtest para este tipo de mercado (error y calibración).",
    "calidad_datos": "Disponibilidad de datos clave (reporte de lesiones, clima, QB confirmado, etc.).",
    "recencia": "Antigüedad de los datos usados (reporte de lesiones, líneas).",
}

# Margen de error del modelo por mercado: sesgo máximo observado en el backtest (fracción de la media) + holgura.
# Se usa para decir si un "edge" es mayor que el error del propio modelo (si no, la alerta es EDGE < ERROR).
MODEL_ERROR_MARGIN = {
    "rec_yds": 0.10, "rec": 0.10, "tgt": 0.08, "rush_yds": 0.08, "rush_att": 0.09,
    "pass_yds": 0.08, "pass_att": 0.06, "cmp": 0.07, "pass_td": 0.12, "int": 0.20, "any_td": 0.10,
    "rush_td": 0.15, "rec_td": 0.15,
}

LABEL_STAT = {
    "pass_yds": "Yardas por pase", "pass_att": "Intentos de pase", "cmp": "Pases completos", "pass_td": "TD de pase",
    "int": "Intercepciones", "rush_yds": "Yardas por carrera", "rush_att": "Acarreos", "rec": "Recepciones",
    "rec_yds": "Yardas por recepción", "tgt": "Targets", "any_td": "Touchdown en cualquier momento",
    "rush_td": "TD por carrera", "rec_td": "TD por recepción",
}


def _clip01(x: float) -> float:
    return float(min(1.0, max(0.0, x)))


def traffic_light(p: float) -> dict:
    """Semáforo por probabilidad (reglas del usuario)."""
    pct = p * 100
    if pct >= 70:
        return {"color": "verde", "emoji": "🟢", "texto": "Probabilidad alta"}
    if pct >= 60:
        return {"color": "amarillo", "emoji": "🟡", "texto": "Probabilidad media-alta"}
    if pct >= 50:
        return {"color": "naranja", "emoji": "🟠", "texto": "Probabilidad media"}
    return {"color": "rojo", "emoji": "🔴", "texto": "Probabilidad baja"}


def confidence(components: dict[str, float], kind: str = "prop") -> dict:
    """components: valores 0-1 por componente. Devuelve {score, nivel, detalle}."""
    w = WEIGHTS_PROP if kind == "prop" else WEIGHTS_GAME
    tot = sum(w.values()) or 1.0
    used = {k: _clip01(v) for k, v in components.items() if k in w and v is not None and not np.isnan(v)}
    missing = [k for k in w if k not in used and w[k] > 0]
    # componentes faltantes cuentan 0.4 (neutro-pesimista) y quedan marcados: no se ignoran en silencio
    score = sum(w[k] * used.get(k, 0.4) for k in w) / tot * 100
    nivel = "Alta" if score >= 70 else "Media" if score >= 50 else "Baja"
    return {"score": round(score, 1), "nivel": nivel, "faltantes": missing,
            "detalle": [{"clave": k, "valor": round(used.get(k, 0.4) * 100, 1), "peso": w[k], "ayuda": COMPONENT_HELP[k]}
                        for k in w if w[k] > 0]}


def components_prop(*, g_eff: float, cv: float, model_mean: float, base_mean: float | None, p_active: float,
                    qb_p_active: float | None, corr_margin: float, backtest_skill: float, data_flags: dict,
                    data_age_h: float) -> dict:
    """Convierte hechos medibles en los 8 componentes (0-1). Reglas explícitas, sin números mágicos ocultos."""
    muestra = _clip01(g_eff / 12.0)
    volat = _clip01(1 - (cv - 0.30) / 0.90)              # cv<=0.30 -> 1 ; cv>=1.20 -> 0 (los TD, p. ej., quedan en 0)
    if base_mean is None or base_mean is np.nan or (isinstance(base_mean, float) and np.isnan(base_mean)):
        acuerdo = None
    else:
        rel = abs(model_mean - base_mean) / max(abs(model_mean), abs(base_mean), 1.0)
        acuerdo = _clip01(1 - rel / 0.5)                 # 0 % diferencia -> 1 ; >=50 % -> 0
    inc = 1 - 4 * p_active * (1 - p_active)
    inc_qb = 1 - 4 * qb_p_active * (1 - qb_p_active) if qb_p_active is not None else 1.0
    lesiones = _clip01(min(inc, 0.5 * (inc + inc_qb)))
    guion = _clip01(1 - abs(corr_margin) / 0.5)
    dq = _clip01(np.mean([1.0 if v else 0.0 for v in data_flags.values()]) if data_flags else 0.5)
    rec = _clip01(1 - data_age_h / 120.0)
    return {"muestra": muestra, "volatilidad": volat, "acuerdo_modelos": acuerdo, "lesiones": lesiones,
            "guion": guion, "backtest": _clip01(backtest_skill), "calidad_datos": dq, "recencia": rec}


def components_game(*, n_games_season: float, sd_total_ratio: float, model_vs_market: float, qb_p_active: float,
                    backtest_skill: float, data_flags: dict, data_age_h: float) -> dict:
    muestra = _clip01(n_games_season / 8.0)
    volat = _clip01(1 - sd_total_ratio)                 # sd/línea; NFL ~0.27 en total, ~0.9 en spread
    acuerdo = _clip01(1 - abs(model_vs_market) / 6.0)   # 0 pts de diferencia -> 1 ; >=6 pts -> 0
    lesiones = _clip01(1 - 4 * qb_p_active * (1 - qb_p_active))
    dq = _clip01(np.mean([1.0 if v else 0.0 for v in data_flags.values()]) if data_flags else 0.5)
    return {"muestra": muestra, "volatilidad": volat, "acuerdo_modelos": acuerdo, "lesiones": lesiones,
            "guion": 0.5, "backtest": _clip01(backtest_skill), "calidad_datos": dq, "recencia": _clip01(1 - data_age_h / 120.0)}


def cap_if_unproven(c: dict, skill: float, cap: float = 60.0) -> dict:
    """Si el backtest no respalda el mercado (skill < 0.5), la confianza no puede pasar de 'Media'."""
    if skill < 0.5 and c["score"] > cap:
        c = dict(c)
        c["score_sin_tope"] = c["score"]
        c["score"] = cap
        c["nivel"] = "Media"
        c["tope"] = "Limitada a 60: el backtest no ha demostrado ventaja del modelo sobre el mercado en este tipo de apuesta."
    return c


def backtest_skill_from_summary(s: dict | None) -> float:
    """0-1: combina (a) mejora del MAE frente al promedio reciente y (b) calibración del intervalo del 80 %."""
    if not s:
        return 0.4
    gain = 0.0
    if s.get("mae_baseline_ewma"):
        gain = (s["mae_baseline_ewma"] - s["mae_model_same_rows"]) / s["mae_baseline_ewma"]   # típico 0.02-0.06
    cal = 1 - min(1.0, abs(s.get("cov80", 0.8) - 0.8) / 0.15)
    return _clip01(0.35 + 5.0 * max(gain, -0.05) + 0.35 * cal)


# ------------------------------------------------------------------ recomendación
def recommend(*, p_win: float, p_lo: float, ev: float, ev_lo: float, edge: float, margin_err: float, conf: float,
              p_push: float = 0.0, market_proven: bool = True) -> dict:
    """Clasificación honesta.

    VALOR POSIBLE : el EV es positivo incluso con el modelo equivocado por su margen de error (ev_lo > 0), confianza >= 50,
                    y el tipo de mercado no tiene un historial de pérdida demostrada.
    VIGILAR       : EV positivo con la estimación central y edge mayor que el error del modelo, pero no sobrevive al margen de error
                    o la confianza es baja. No se usa en mercados donde el backtest mostró pérdidas (partidos).
    NO BET        : sin valor, o el edge es menor que el error del propio modelo.
    EVITAR        : EV negativo con claridad.
    """
    alerts = []
    if edge < margin_err:
        alerts.append("El edge estimado es menor que el margen de error del modelo en este mercado.")
    if conf < 50:
        alerts.append("Confianza baja: la estimación depende de pocos datos o de variables muy inciertas.")
    if not market_proven:
        alerts.append("El backtest NO ha demostrado ventaja del modelo en este tipo de mercado.")
    extreme = p_win >= 0.85
    if extreme:
        alerts.append("Probabilidad extrema (≥85 %) frente a una línea de mercado: casi siempre significa un dato faltante "
                      "(lesión, cambio de rol) o una línea mal escrita. Verifica antes de confiar.")
    if ev_lo > 0 and conf >= 50 and market_proven and not extreme:
        tier, why = "VALOR POSIBLE", "El EV sigue siendo positivo aun descontando el margen de error del modelo."
    elif extreme and ev > 0.01 and market_proven:
        tier, why = "VIGILAR", "Edge enorme: se limita a VIGILAR hasta confirmar que la línea y los datos del jugador son correctos."
    elif ev > 0.01 and conf >= 35 and edge >= margin_err and market_proven:
        tier, why = "VIGILAR", "EV positivo con la estimación central, pero no es robusto al error del modelo."
    elif ev < -0.05:
        tier, why = "EVITAR", "El valor esperado es claramente negativo."
    else:
        tier, why = "NO BET", "No hay evidencia suficiente de valor."
    return {"tier": tier, "motivo": why, "alertas": alerts}
