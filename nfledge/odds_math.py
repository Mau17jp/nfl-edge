"""Matemática de momios y valor esperado (con manejo correcto de push).

Convenciones
------------
- Momio decimal d > 1 (incluye la apuesta devuelta). Momio americano A (+150 / -110).
- p_win, p_push, p_loss suman 1.
- EV por 1 unidad apostada = p_win*(d-1) - p_loss.   (cuando p_push = 0 equivale a p*d - 1)
- Momio justo (EV=0) = 1 + p_loss/p_win.             (cuando p_push = 0 equivale a 1/p)
- Probabilidad de equilibrio = (1 - p_push)/d.        (cuando p_push = 0 equivale a 1/d)
- Edge = p_win - probabilidad de equilibrio.
"""
from __future__ import annotations
import math
from typing import Iterable


# ---------------------------------------------------------------- conversiones
def american_to_decimal(a: float) -> float:
    a = float(a)
    if a == 0:
        raise ValueError("Momio americano no puede ser 0")
    return 1 + a / 100 if a > 0 else 1 + 100 / abs(a)


def decimal_to_american(d: float) -> int:
    d = float(d)
    if d <= 1:
        raise ValueError("Momio decimal debe ser > 1")
    return int(round((d - 1) * 100)) if d >= 2 else int(round(-100 / (d - 1)))


def parse_odds(x) -> float:
    """Acepta americano (+150, -110, '−110') o decimal (1.91, '2.50') y devuelve decimal."""
    if isinstance(x, str):
        x = x.strip().replace("−", "-").replace(",", ".")
        if x.lower() in ("ev", "even", "pk"):
            return 2.0
    v = float(x)
    if abs(v) >= 100:          # americano
        return american_to_decimal(v)
    if 1.0 < v < 100:          # decimal
        return v
    raise ValueError(f"Momio no reconocido: {x}")


def implied_prob(decimal_odds: float) -> float:
    return 1.0 / decimal_odds


# ---------------------------------------------------------------- quitar margen (no-vig)
def devig_multiplicative(probs: Iterable[float]) -> list[float]:
    p = list(probs)
    s = sum(p)
    return [x / s for x in p]


def devig_power(probs: Iterable[float], tol: float = 1e-10) -> list[float]:
    """Método de potencia: encuentra k tal que sum(p_i^k) = 1. Reduce el sesgo favorito/longshot."""
    p = list(probs)
    lo, hi = 0.0, 1.0
    if sum(p) <= 1:
        return devig_multiplicative(p)
    # k > 1 reduce las probabilidades
    lo, hi = 1.0, 10.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if sum(x ** mid for x in p) > 1:
            lo = mid
        else:
            hi = mid
        if hi - lo < tol:
            break
    k = (lo + hi) / 2
    return [x ** k for x in p]


def two_way_no_vig(odds_a: float, odds_b: float, method: str = "power") -> tuple[float, float, float]:
    """Dados dos momios decimales de un mercado a dos vías devuelve (pA, pB, margen)."""
    pa, pb = implied_prob(odds_a), implied_prob(odds_b)
    vig = pa + pb - 1
    f = devig_power if method == "power" else devig_multiplicative
    a, b = f([pa, pb])
    return a, b, vig


# ---------------------------------------------------------------- valor esperado
def breakeven_prob(decimal_odds: float, p_push: float = 0.0) -> float:
    return (1 - p_push) / decimal_odds


def edge(p_win: float, decimal_odds: float, p_push: float = 0.0) -> float:
    return p_win - breakeven_prob(decimal_odds, p_push)


def ev(p_win: float, decimal_odds: float, p_push: float = 0.0) -> float:
    p_loss = 1 - p_win - p_push
    return p_win * (decimal_odds - 1) - p_loss


def fair_odds(p_win: float, p_push: float = 0.0) -> float:
    p_loss = 1 - p_win - p_push
    if p_win <= 0:
        return float("inf")
    return 1 + p_loss / p_win


def kelly_fraction(p_win: float, decimal_odds: float, p_push: float = 0.0, fraction: float = 0.25, cap: float = 0.02) -> float:
    """Kelly fraccionario con tope. Solo informativo; 0 si no hay valor esperado positivo."""
    b = decimal_odds - 1
    p_loss = 1 - p_win - p_push
    f = (p_win * b - p_loss) / b if b > 0 else 0
    return max(0.0, min(cap, f * fraction))


def pick_summary(p_win: float, decimal_odds: float, p_push: float = 0.0, p_market_novig: float | None = None) -> dict:
    return {
        "p_win": p_win,
        "p_push": p_push,
        "p_loss": 1 - p_win - p_push,
        "odds_decimal": decimal_odds,
        "odds_american": decimal_to_american(decimal_odds),
        "p_implied": implied_prob(decimal_odds),
        "p_breakeven": breakeven_prob(decimal_odds, p_push),
        "p_market_novig": p_market_novig,
        "fair_decimal": fair_odds(p_win, p_push),
        "fair_american": decimal_to_american(max(1.0001, fair_odds(p_win, p_push))) if p_win > 0 else None,
        "edge": edge(p_win, decimal_odds, p_push),
        "ev": ev(p_win, decimal_odds, p_push),
        "kelly": kelly_fraction(p_win, decimal_odds, p_push),
    }


# ---------------------------------------------------------------- semáforo de riesgo
def risk_tier(p_win: float) -> tuple[str, str]:
    """Semáforo inicial por probabilidad de acierto (definido por el usuario)."""
    if p_win >= 0.70:
        return "green", "Riesgo bajo"
    if p_win >= 0.60:
        return "yellow", "Riesgo moderado"
    if p_win >= 0.50:
        return "orange", "Riesgo elevado"
    return "red", "Riesgo muy elevado"


def parlay_odds(decimals: Iterable[float]) -> float:
    out = 1.0
    for d in decimals:
        out *= d
    return out
