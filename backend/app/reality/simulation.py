"""Motor de simulación: decisiones hipotéticas SIN tocar los datos reales.

Método (determinista y reproducible):
1. Línea base mensual a partir de la instantánea del negocio: ingresos promedio (R0), gastos (E0), costos fijos
   (F0) y razón de costo variable (v); tendencia mensual (g) solo si hay ≥ 4 meses de historia.
2. Una decisión = plantilla → SUPUESTOS explícitos (cada uno con rango bajo/base/alto y su procedencia) →
   PALANCAS genéricas (factor de volumen, de precio, de costo variable, costo fijo, ingreso nuevo con rampa,
   inversión, compra de inventario, retraso de cobranza). Cualquier decisión nueva se arma con estas palancas.
3. Proyección mes a mes de ingresos, costos, utilidad y efectivo; se compara contra la línea base.
4. Escenarios conservador / esperado / optimista = extremos EXPLÍCITOS de los rangos de supuestos.
5. Sensibilidad: cuánto mueve cada supuesto el resultado (de su valor bajo al alto).
6. Monte Carlo: SOLO si hay ≥ 6 meses de historia; usa la variabilidad real de las ventas (semilla fija).

La IA puede interpretar la pregunta y explicar resultados, pero nunca produce las cifras.
"""

import math
import random
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

ENGINE_VERSION = "1.0"
MIN_H, MAX_H = 3, 36


@dataclass
class Lever:
    kind: str  # volume | price | variable_cost | fixed_cost | added_revenue | one_time | inventory | collection_delay
    value: float
    start: int = 1
    ramp: int = 1


# --- Supuestos ------------------------------------------------------------------------------------------------
def A(
    key: str,
    unit: str,
    base: float | None,
    *,
    low: float | None = None,
    high: float | None = None,
    source: str = "default",
    required: bool = False,
    better: str = "higher",
    note: str | None = None,
) -> dict[str, Any]:
    return {
        "key": key,
        "unit": unit,
        "base": base,
        "low": low if low is not None else base,
        "high": high if high is not None else base,
        "source": source if base is not None else "missing",
        "required": required,
        "better": better,
        "note": note,
    }


def _baseline_assumptions(state: dict[str, Any]) -> list[dict[str, Any]]:
    fin = state.get("financial")
    prof = state.get("profile") or {}
    out: list[dict[str, Any]] = []
    if not fin:  # sin datos importados: la persona debe dar la base
        out.append(A("base_revenue", "money", None, required=True))
        out.append(A("base_expenses", "money", None, required=True, better="lower"))
    if "fixed_costs_monthly" not in prof and "variable_cost_ratio" not in prof:
        out.append(
            A("variable_share", "ratio", 0.6, low=0.4, high=0.8, better="lower", note="share_of_expenses_variable")
        )
    out.append(
        A(
            "cash_available",
            "money",
            prof.get("cash_available"),
            source="profile" if "cash_available" in prof else "missing",
            note="cash_relative_if_missing",
        )
    )
    return out


def _per_branch_revenue(state: dict[str, Any]) -> tuple[float | None, int]:
    fin = state.get("financial")
    prof = state.get("profile") or {}
    branches = int(prof.get("branches") or (state.get("entities") or {}).get("branch") or 1)
    return (fin["avg_revenue"] / max(1, branches) if fin else None), branches


def _salary(state: dict[str, Any]) -> tuple[float | None, str]:
    prof = state.get("profile") or {}
    return (prof.get("avg_salary_monthly"), "profile" if "avg_salary_monthly" in prof else "missing")


def _branch_template(state: dict[str, Any], *, city: bool) -> list[dict[str, Any]]:
    prof = state.get("profile") or {}
    per_branch, branches = _per_branch_revenue(state)
    salary, salary_src = _salary(state)
    staff = None
    if prof.get("employees") and branches:
        staff = max(1, round(prof["employees"] / branches))
    fin = state.get("financial")
    inv_default = None
    if fin and per_branch:
        inv_default = round(per_branch * 0.6, -2)  # ~1 mes de costo de mercancía de una sucursal (supuesto)
    items = [
        A("investment", "money", None, required=True, better="lower"),
        A("branch_fixed_costs", "money", None, required=True, better="lower", note="rent_utilities"),
        A("staff", "int", staff, source="derived" if staff else "missing", required=True, better="lower"),
        A("salary", "money", salary, source=salary_src, required=True, better="lower"),
        A("payroll_burden", "ratio", 0.3, low=0.25, high=0.35, better="lower", note="social_security_estimate"),
        A(
            "revenue_ratio",
            "ratio",
            0.5 if city else 0.7,
            low=0.3 if city else 0.4,
            high=0.8 if city else 1.0,
            note="vs_current_branch",
        ),
        A("ramp_months", "months", 6, low=4, high=9 if city else 8, better="lower"),
        A("initial_inventory", "money", inv_default, source="derived" if inv_default else "missing", better="lower"),
    ]
    if city:
        items.append(A("launch_marketing", "money", 0, low=0, high=0, better="lower"))
    if per_branch is not None:
        items.append(A("per_branch_revenue", "money", round(per_branch, 2), source="data"))
    else:  # sin datos: se deriva de la base que da la persona (ingresos ÷ sucursales)
        items.append(A("per_branch_revenue", "money", None, note="derived_from_base_revenue"))
    return items


def _branch_levers(v: dict[str, float], *, city: bool) -> list[Lever]:
    levers = [
        Lever("one_time", v["investment"] + (v.get("launch_marketing") or 0), 1),
        Lever("fixed_cost", v["branch_fixed_costs"] + v["staff"] * v["salary"] * (1 + v["payroll_burden"])),
        Lever(
            "added_revenue",
            (v.get("per_branch_revenue") or v["_r0"] / max(1, v["_branches"])) * v["revenue_ratio"],
            1,
            max(1, round(v["ramp_months"])),
        ),
    ]
    if v.get("initial_inventory"):
        levers.append(Lever("inventory", v["initial_inventory"], 1))
    return levers


# Plantilla → (supuestos por omisión, constructor de palancas). Agregar una decisión = agregar una entrada.
TEMPLATES: dict[
    str, tuple[Callable[[dict[str, Any]], list[dict[str, Any]]], Callable[[dict[str, float]], list[Lever]]]
] = {
    "open_branch": (lambda s: _branch_template(s, city=False), lambda v: _branch_levers(v, city=False)),
    "expand_city": (lambda s: _branch_template(s, city=True), lambda v: _branch_levers(v, city=True)),
    "hire": (
        lambda s: [
            A("count", "int", None, required=True, better="lower"),
            A("salary", "money", _salary(s)[0], source=_salary(s)[1], required=True, better="lower"),
            A("payroll_burden", "ratio", 0.3, low=0.25, high=0.35, better="lower", note="social_security_estimate"),
            A("revenue_uplift", "pct", 0.0, low=0.0, high=0.0, note="no_productivity_assumed"),
        ],
        lambda v: [
            Lever("fixed_cost", v["count"] * v["salary"] * (1 + v["payroll_burden"])),
            Lever("volume", 1 + v["revenue_uplift"]),
        ],
    ),
    "price_change": (
        lambda s: [
            A("price_pct", "pct", None, required=True),
            A("elasticity", "ratio", -1.0, low=-1.5, high=-0.5, note="price_elasticity_estimate"),
        ],
        lambda v: [Lever("price", 1 + v["price_pct"]), Lever("volume", max(0.0, 1 + v["elasticity"] * v["price_pct"]))],
    ),
    "supplier_increase": (
        lambda s: [
            A("cost_pct", "pct", None, required=True, better="lower"),
            A("affected_share", "ratio", 1.0, low=0.5, high=1.0, better="lower", note="share_from_supplier"),
            A("pass_through", "ratio", 0.0, low=0.0, high=0.0, note="price_pass_through"),
        ],
        lambda v: [
            Lever("variable_cost", 1 + v["cost_pct"] * v["affected_share"]),
            Lever("price", 1 + v["cost_pct"] * v["affected_share"] * v["pass_through"] * v["_v"]),
        ],
    ),
    "demand_change": (
        lambda s: [A("demand_pct", "pct", None, required=True)],
        lambda v: [Lever("volume", max(0.0, 1 + v["demand_pct"]))],
    ),
    "lose_customer": (
        lambda s: [A("customer_share", "ratio", None, required=True, better="lower", note="top20_hint")],
        lambda v: [Lever("volume", max(0.0, 1 - v["customer_share"]))],
    ),
    "expand_inventory": (
        lambda s: [
            A("amount", "money", None, required=True, better="lower"),
            A("revenue_uplift", "pct", 0.02, low=0.0, high=0.05, note="uplift_estimate"),
            A("holding_cost", "ratio", 0.02, low=0.01, high=0.03, better="lower", note="monthly_holding"),
        ],
        lambda v: [
            Lever("inventory", v["amount"], 1),
            Lever("fixed_cost", v["amount"] * v["holding_cost"]),
            Lever("volume", 1 + v["revenue_uplift"]),
        ],
    ),
    "marketing": (
        lambda s: [
            A("spend_monthly", "money", None, required=True, better="lower"),
            A("revenue_uplift", "pct", 0.03, low=0.0, high=0.08, note="uplift_estimate"),
        ],
        lambda v: [Lever("fixed_cost", v["spend_monthly"]), Lever("volume", 1 + v["revenue_uplift"])],
    ),
    "cost_reduction": (
        lambda s: [
            A("savings_monthly", "money", None, required=True),
            A("one_time_cost", "money", 0, better="lower"),
        ],
        lambda v: [Lever("fixed_cost", -v["savings_monthly"]), Lever("one_time", v["one_time_cost"], 1)],
    ),
    "payment_delay": (
        lambda s: [A("delay_days", "days", None, required=True, better="lower")],
        lambda v: [Lever("collection_delay", v["delay_days"])],
    ),
    "custom": (
        lambda s: [
            A("volume_pct", "pct", 0.0),
            A("price_pct", "pct", 0.0),
            A("variable_cost_pct", "pct", 0.0, better="lower"),
            A("fixed_cost_monthly", "money", 0.0, better="lower"),
            A("one_time", "money", 0.0, better="lower"),
        ],
        lambda v: [
            Lever("volume", 1 + v["volume_pct"]),
            Lever("price", 1 + v["price_pct"]),
            Lever("variable_cost", 1 + v["variable_cost_pct"]),
            Lever("fixed_cost", v["fixed_cost_monthly"]),
            Lever("one_time", v["one_time"], 1),
        ],
    ),
}


def default_assumptions(template: str, state: dict[str, Any]) -> list[dict[str, Any]]:
    if template not in TEMPLATES:
        raise KeyError(template)
    return _baseline_assumptions(state) + TEMPLATES[template][0](state)


def merge_assumptions(defaults: list[dict[str, Any]], overrides: dict[str, Any]) -> list[dict[str, Any]]:
    """Los valores que da la persona sustituyen a los de omisión (y se marcan como «user»)."""
    out = []
    for a in defaults:
        o = overrides.get(a["key"])
        a = dict(a)
        if isinstance(o, dict):
            for k in ("low", "base", "high"):
                if o.get(k) is not None:
                    a[k] = float(o[k])
            if o.get("base") is not None and o.get("low") is None and o.get("high") is None:
                a["low"] = a["high"] = a["base"]
            if any(o.get(k) is not None for k in ("low", "base", "high")):
                a["source"] = "user"
        elif o is not None:
            a["base"] = a["low"] = a["high"] = float(o)
            a["source"] = "user"
        if a["base"] is not None:
            lo, hi = sorted(
                (a["low"] if a["low"] is not None else a["base"], a["high"] if a["high"] is not None else a["base"])
            )
            a["low"], a["high"] = min(lo, a["base"]), max(hi, a["base"])
        out.append(a)
    return out


# --- Proyección -----------------------------------------------------------------------------------------------
def _baseline(state: dict[str, Any], v: dict[str, float]) -> dict[str, float]:
    fin = state.get("financial")
    prof = state.get("profile") or {}
    r0 = fin["avg_revenue"] if fin else v["base_revenue"]
    e0 = fin["avg_expenses"] if fin else v["base_expenses"]
    if "fixed_costs_monthly" in prof:
        f0 = min(float(prof["fixed_costs_monthly"]), e0)
    elif "variable_cost_ratio" in prof:
        f0 = max(0.0, e0 - float(prof["variable_cost_ratio"]) * r0)
    else:
        f0 = e0 * (1 - v["variable_share"])
    var_ratio = (e0 - f0) / r0 if r0 > 0 else 0.0
    return {
        "revenue": r0,
        "expenses": e0,
        "fixed": f0,
        "var_ratio": var_ratio,
        "growth": float((fin or {}).get("growth_monthly") or 0.0),
        "cash": float(v.get("cash_available") or 0.0),
        "debt": float(prof.get("debt_payments_monthly") or 0.0),
    }


def project(b: dict[str, float], levers: list[Lever], horizon: int, noise: list[float] | None = None) -> dict[str, Any]:
    months = []
    cash = b["cash"]
    receivables_prev = 0.0
    for t in range(1, horizon + 1):
        active = [lv for lv in levers if t >= lv.start]
        vol = math.prod(lv.value for lv in active if lv.kind == "volume")
        price = math.prod(lv.value for lv in active if lv.kind == "price")
        vcf = math.prod(lv.value for lv in active if lv.kind == "variable_cost")
        added = sum(lv.value * min(1.0, (t - lv.start + 1) / lv.ramp) for lv in active if lv.kind == "added_revenue")
        base_rev = b["revenue"] * (1 + b["growth"]) ** t * (noise[t - 1] if noise else 1.0)
        revenue = base_rev * vol * price + added
        variable = b["var_ratio"] * (base_rev * vol + added) * vcf  # el costo sigue al volumen, no al precio
        fixed = b["fixed"] + sum(lv.value for lv in active if lv.kind == "fixed_cost")
        profit = revenue - variable - fixed
        capex = sum(lv.value for lv in levers if lv.kind == "one_time" and lv.start == t)
        inventory = sum(lv.value for lv in levers if lv.kind == "inventory" and lv.start == t)
        delay = sum(lv.value for lv in active if lv.kind == "collection_delay")
        receivables = revenue * delay / 30
        cash += profit - (receivables - receivables_prev) - capex - inventory - b["debt"]
        receivables_prev = receivables
        months.append(
            {
                "month": t,
                "revenue": round(revenue, 2),
                "costs": round(variable + fixed, 2),
                "profit": round(profit, 2),
                "cash": round(cash, 2),
                "investment": round(capex + inventory, 2),
            }
        )
    return {"months": months}


def _kpis(run: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    ms, bs = run["months"], base["months"]
    inc = [m["profit"] - b["profit"] for m, b in zip(ms, bs, strict=True)]
    investment = sum(m["investment"] for m in ms)
    cum, payback = 0.0, None
    for i, x in enumerate(inc, 1):
        cum += x
        if payback is None and investment > 0 and cum >= investment:
            payback = i
    breakeven = next((i for i, x in enumerate(inc, 1) if x > 0), None)
    min_cash = min(ms, key=lambda m: m["cash"])
    negative = [m["month"] for m in ms if m["cash"] < 0]
    total_inc = sum(inc)
    return {
        "incremental_profit": round(total_inc, 2),
        "total_profit": round(sum(m["profit"] for m in ms), 2),
        "investment": round(investment, 2),
        "roi": round((total_inc - investment) / investment, 4) if investment > 0 else None,
        "payback_month": payback,
        "breakeven_month": breakeven,
        "min_cash": min_cash["cash"],
        "min_cash_month": min_cash["month"],
        "first_negative_cash_month": negative[0] if negative else None,
        "monthly_incremental_profit_end": round(inc[-1], 2),
    }


def _pick(assumptions: list[dict[str, Any]], scenario: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for a in assumptions:
        if a["base"] is None:
            continue
        worse, better = (a["low"], a["high"]) if a["better"] == "higher" else (a["high"], a["low"])
        out[a["key"]] = {"conservative": worse, "expected": a["base"], "optimistic": better}[scenario]
    return out


def _confidence(state: dict[str, Any], assumptions: list[dict[str, Any]], cash_known: bool) -> dict[str, Any]:
    fin = state.get("financial") or {}
    hist = int(fin.get("history_months") or 0)
    grounded = sum(1 for a in assumptions if a["source"] in ("data", "profile", "user", "derived", "calibrated"))
    share = grounded / len(assumptions) if assumptions else 0
    score = (
        (2 if hist >= 12 else 1 if hist >= 6 else 0)
        + (2 if share >= 0.7 else 1 if share >= 0.4 else 0)
        + int(cash_known)
    )
    reasons = [
        {"code": "history", "params": {"months": hist}},
        {"code": "grounded_assumptions", "params": {"share": round(share, 2)}},
        {"code": "cash_known" if cash_known else "cash_unknown", "params": {}},
    ]
    return {"level": "high" if score >= 4 else "medium" if score >= 2 else "low", "reasons": reasons}


def run(
    template: str, state: dict[str, Any], assumptions: list[dict[str, Any]], horizon: int, seed: int = 7
) -> dict[str, Any]:
    horizon = max(MIN_H, min(MAX_H, int(horizon)))
    missing = [a["key"] for a in assumptions if a["required"] and a["base"] is None]
    if missing:
        return {"status": "needs_input", "missing": missing}
    build = TEMPLATES[template][1]
    branches = _per_branch_revenue(state)[1]
    expected_vals = _pick(assumptions, "expected")
    b = _baseline(state, expected_vals)

    def simulate(values: dict[str, float], noise: list[float] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
        bb = _baseline(state, values)
        levers = build({**values, "_v": bb["var_ratio"], "_r0": bb["revenue"], "_branches": branches})
        base_run = project({**bb}, [], horizon, noise)
        return project(bb, levers, horizon, noise), base_run

    scenarios = {}
    for name in ("conservative", "expected", "optimistic"):
        values = _pick(assumptions, name)
        sc, base_run = simulate(values)
        scenarios[name] = {"values": values, "months": sc["months"], "kpis": _kpis(sc, base_run)}
    baseline = project(b, [], horizon)

    # Sensibilidad (escenario esperado): mover un supuesto de su valor bajo al alto, el resto fijo.
    sensitivity = []
    for a in assumptions:
        if a["base"] is None or a["low"] == a["high"]:
            continue
        outs = []
        for end in ("low", "high"):
            sc, base_run = simulate({**expected_vals, a["key"]: a[end]})
            outs.append(_kpis(sc, base_run)["incremental_profit"])
        sensitivity.append(
            {"key": a["key"], "low": outs[0], "high": outs[1], "swing": round(abs(outs[1] - outs[0]), 2)}
        )
    sensitivity.sort(key=lambda x: -x["swing"])

    # Monte Carlo solo con evidencia: variabilidad histórica real de las ventas.
    fin = state.get("financial") or {}
    sigma = fin.get("volatility")
    montecarlo: dict[str, Any]
    if sigma and int(fin.get("history_months") or 0) >= 6:
        rng = random.Random(seed)  # noqa: S311 - simulación reproducible, no criptografía
        totals, mins, negatives = [], [], 0
        for _ in range(500):
            noise = [math.exp(rng.gauss(0, sigma) - sigma * sigma / 2) for _ in range(horizon)]
            sc, base_run = simulate(expected_vals, noise)
            k = _kpis(sc, base_run)
            totals.append(sum(m["profit"] for m in sc["months"]))
            mins.append(k["min_cash"])
            negatives += k["first_negative_cash_month"] is not None
        totals.sort()
        mins.sort()

        def q(xs: list[float], p: float) -> float:
            return round(xs[int(p * (len(xs) - 1))], 2)

        montecarlo = {
            "available": True,
            "runs": 500,
            "seed": seed,
            "sigma": sigma,
            "total_profit": {"p10": q(totals, 0.1), "p50": q(totals, 0.5), "p90": q(totals, 0.9)},
            "min_cash": {"p10": q(mins, 0.1), "p50": q(mins, 0.5), "p90": q(mins, 0.9)},
            "prob_negative_cash": round(negatives / 500, 3),
        }
    else:
        montecarlo = {
            "available": False,
            "reason": "insufficient_history",
            "history_months": fin.get("history_months") or 0,
        }

    cash_known = expected_vals.get("cash_available") is not None and any(
        a["key"] == "cash_available" and a["base"] is not None for a in assumptions
    )
    return {
        "status": "ok",
        "horizon": horizon,
        "baseline": {k: round(v, 4) for k, v in b.items()} | {"months": baseline["months"]},
        "scenarios": scenarios,
        "sensitivity": sensitivity,
        "montecarlo": montecarlo,
        "confidence": _confidence(state, assumptions, cash_known),
        "calculations": [
            "revenue_t = R0·(1+g)^t·volume·price + new_revenue·min(1, t/ramp)",
            "variable_costs_t = v·(R0·(1+g)^t·volume + new_revenue)·cost_factor",
            "profit_t = revenue_t − variable_costs_t − (F0 + new_fixed_costs)",
            "cash_t = cash_(t−1) + profit_t − investment_t − inventory_t − Δreceivables_t − debt_payments",
        ],
        "invalidators": [s["key"] for s in sensitivity[:3]],
        "data_used": _data_used(state),
    }


def _data_used(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"key": f["key"], "value": f["value"], "provenance": f["provenance"], "source": f["source"]}
        for f in state["facts"]
    ]


# --- Interpretación de preguntas -------------------------------------------------------------------------------
_RULES: list[tuple[str, str]] = [
    (r"otra ciudad|nueva ciudad|otro estado|another city|new city|new market|nuevo mercado", "expand_city"),
    (r"sucursal|branch|tienda nueva|otro local|nuevo local|new store|new location", "open_branch"),
    (r"contratar|contrato|emplead|personal nuevo|\bhire|employees|staff", "hire"),
    (r"proveedor|supplier|insumo", "supplier_increase"),
    (r"precio|price", "price_change"),
    (
        r"perd\w* (a )?(un |mi )?cliente|cliente importante|lose (a|my)? ?(big |key |important )?customer",
        "lose_customer",
    ),
    (r"inventario|inventory|stock|mercanc", "expand_inventory"),
    (r"marketing|publicidad|anuncio|advertis", "marketing"),
    (r"reduc\w* (los )?costos|recort|ahorr|cut costs|reduce costs", "cost_reduction"),
    (
        r"pag\w* (con )?retraso|pagan tarde|atras\w* (en )?(los )?pagos|cobranza|delayed payment|late payment",
        "payment_delay",
    ),
    (r"ventas|demanda|sales|demand", "demand_change"),
]


def interpret(question: str) -> dict[str, Any] | None:
    """Detecta si una pregunta es una DECISIÓN simulable y extrae los números que trae (sin inventar)."""
    q = question.lower()
    is_decision = re.search(
        r"qu[eé] pasa\w* si|y si |what if|what would happen|puedo pagar|me alcanza|can i afford|conviene|should i|"
        r"cu[aá]nto .* comprar|how much .* (buy|purchase)",
        q,
    )
    template = next((t for pat, t in _RULES if re.search(pat, q)), None)
    if not template or not is_decision:
        return None
    overrides: dict[str, Any] = {}
    pct = re.search(r"(\d+(?:[.,]\d+)?)\s*%", q)
    p = float(pct.group(1).replace(",", ".")) / 100 if pct else None
    down = re.search(r"baj|ca[ei]|disminu|reduc|decrease|drop|fall|lower|pierd", q)
    if template == "price_change" and p is not None:
        overrides["price_pct"] = -p if down else p
    elif template == "supplier_increase" and p is not None:
        overrides["cost_pct"] = p
    elif template == "demand_change" and p is not None:
        overrides["demand_pct"] = -p if down else p
    elif template == "lose_customer" and p is not None:
        overrides["customer_share"] = p
    elif template == "marketing" and p is not None:
        overrides["revenue_uplift"] = p
    if template == "hire":
        n = re.search(r"\b(\d{1,3})\b(?!\s*%)", q)
        if n:
            overrides["count"] = int(n.group(1))
    if template == "payment_delay":
        d = re.search(r"(\d{1,3})\s*d[ií]as|(\d{1,3})\s*days", q)
        if d:
            overrides["delay_days"] = int(d.group(1) or d.group(2))
    return {"template": template, "overrides": overrides}
