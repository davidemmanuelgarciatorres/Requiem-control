"""Estadísticas territoriales y evaluación de riesgo estadístico (Pandas + NumPy).

Metodología completa en docs/METODOLOGIA.md. Principios:
- La clasificación describe REGISTROS OFICIALES históricos, no el peligro de un lugar concreto.
- Ningún territorio se presenta como seguro: "bajo" significa "por debajo de la tasa nacional".
- Sin población, con meses faltantes o con muy pocos eventos se informa "Información insuficiente".
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from ..core.catalogs import STATES
from .guardrails import require_allowed

INDICATORS: dict[str, str] = {
    "homicidios": "Homicidios dolosos",
    "desapariciones": "Personas desaparecidas y no localizadas",
    "extorsiones": "Extorsiones",
    "robos": "Robos (todas las modalidades)",
}

RISK_LEVELS: dict[str, dict[str, str]] = {
    "bajo": {
        "label": "Riesgo estadístico bajo",
        "meaning": "La tasa oficial registrada es menor a 0.75 veces la tasa nacional del mismo periodo. "
        "NO significa que el lugar sea seguro: pueden ocurrir delitos y existe la cifra negra "
        "(delitos no denunciados).",
    },
    "moderado": {
        "label": "Riesgo estadístico moderado",
        "meaning": "La tasa oficial registrada está entre 0.75 y 1.5 veces la tasa nacional del mismo periodo.",
    },
    "elevado": {
        "label": "Riesgo estadístico elevado",
        "meaning": "La tasa oficial registrada es mayor a 1.5 veces la tasa nacional del mismo periodo. "
        "Describe registros históricos, no a las personas que viven ahí.",
    },
    "insuficiente": {
        "label": "Información insuficiente",
        "meaning": "Faltan datos de población, faltan meses en el periodo o hay muy pocos registros para "
        "calcular una tasa estable. La ausencia de datos no indica ausencia de riesgo.",
    },
}

LOW, HIGH = 0.75, 1.5
MIN_MONTHS_FRACTION = 0.75
MIN_EVENTS = 5

NOT_SAFE_NOTICE = (
    "Ningún territorio se clasifica como seguro. Esta evaluación resume registros oficiales del pasado; "
    "no predice hechos, no garantiza rutas libres de violencia y no sustituye las indicaciones de las autoridades."
)


@dataclass
class Dataset:
    state: pd.DataFrame
    population: pd.DataFrame
    municipal: pd.DataFrame
    is_demo: bool
    sources: list[dict] = field(default_factory=list)
    updated_at: str | None = None


def _read_csv(path: Path, dtype: dict) -> pd.DataFrame:
    return pd.read_csv(path, dtype=dtype, encoding="utf-8")


def load_dataset(data_dir: Path, allow_demo: bool) -> Dataset:
    """Prefiere datos oficiales procesados (data/processed). Si no existen y se permite, usa la
    demostración FICTICIA (data/demo), que la interfaz etiqueta como tal en todo momento."""
    processed = data_dir / "processed"
    demo = data_dir / "demo"
    official = processed / "incidencia_estatal.csv"
    if official.exists():
        base, prefix, is_demo = processed, "", False
    elif allow_demo and (demo / "incidencia_estatal_demo.csv").exists():
        base, prefix, is_demo = demo, "_demo", True
    else:
        empty = pd.DataFrame(columns=["state_code", "year", "month", "indicator", "count", "source"])
        pop = pd.DataFrame(columns=["state_code", "year", "population", "source"])
        return Dataset(empty, pop, pd.DataFrame(), is_demo=False)

    dtypes = {"state_code": str, "mun_code": str}
    state = _read_csv(base / f"incidencia_estatal{prefix}.csv", dtypes)
    pop_path = base / f"poblacion_estatal{prefix}.csv"
    population = _read_csv(pop_path, dtypes) if pop_path.exists() else pd.DataFrame(
        columns=["state_code", "year", "population", "source"])  # fmt: skip
    mun_path = base / f"incidencia_municipal{prefix}.csv"
    municipal = _read_csv(mun_path, dtypes) if mun_path.exists() else pd.DataFrame()
    for df in (state, population):
        if not df.empty:
            df["state_code"] = df["state_code"].str.zfill(2)
    meta_path = base / f"metadata{prefix}.json"
    meta = json.loads(meta_path.read_text("utf-8")) if meta_path.exists() else {}
    return Dataset(state, population, municipal, is_demo, meta.get("sources", []), meta.get("updated_at"))


def _period_index(year: int, month: int) -> int:
    return year * 12 + (month - 1)


def latest_period(ds: Dataset) -> tuple[int, int] | None:
    if ds.state.empty:
        return None
    idx = int((ds.state["year"] * 12 + ds.state["month"] - 1).max())
    return idx // 12, idx % 12 + 1


def _window(df: pd.DataFrame, end: tuple[int, int], months: int) -> pd.DataFrame:
    end_idx = _period_index(*end)
    idx = df["year"] * 12 + df["month"] - 1
    return df[(idx > end_idx - months) & (idx <= end_idx)]


def _population_for(ds: Dataset, year: int) -> dict[str, float]:
    if ds.population.empty:
        return {}
    pop = ds.population
    out: dict[str, float] = {}
    for code, grp in pop.groupby("state_code"):
        eligible = grp[grp["year"] <= year]
        row = (eligible if not eligible.empty else grp).sort_values("year").iloc[-1]
        out[str(code)] = float(row["population"])
    return out


def _trend(counts: np.ndarray) -> dict:
    """Pendiente lineal mensual con su error estándar. 'Estable' si no es distinguible de cero."""
    n = len(counts)
    if n < 6 or counts.mean() == 0:
        return {"direction": "sin_datos", "monthly_change_pct": None}
    x = np.arange(n, dtype=float)
    slope, intercept = np.polyfit(x, counts, 1)
    resid = counts - (slope * x + intercept)
    se = math.sqrt((resid @ resid) / max(n - 2, 1) / ((x - x.mean()) @ (x - x.mean())))
    pct = 100 * slope / counts.mean()
    if se > 0 and abs(slope) < 2 * se:
        direction = "estable"
    else:
        direction = "al_alza" if slope > 0 else "a_la_baja"
    return {"direction": direction, "monthly_change_pct": round(pct, 2), "significant": direction != "estable"}


def _classify(ratio: float) -> str:
    if ratio < LOW:
        return "bajo"
    if ratio <= HIGH:
        return "moderado"
    return "elevado"


def state_risk(
    ds: Dataset,
    indicators: list[str],
    end: tuple[int, int] | None = None,
    months: int = 12,
    source: str | None = None,
) -> dict:
    require_allowed("riesgo_territorial")
    indicators = [i for i in indicators if i in INDICATORS] or list(INDICATORS)
    end = end or latest_period(ds)
    if end is None:
        return {"period": None, "states": {code: _insufficient(code, "No hay datos cargados.") for code in STATES},
                "levels": RISK_LEVELS, "notice": NOT_SAFE_NOTICE, "is_demo": ds.is_demo}  # fmt: skip
    df = ds.state
    if source:
        df = df[df["source"] == source]
    win = _window(df, end, months)
    pop = _population_for(ds, end[0])
    # Tasa nacional de referencia: solo con los estados que tienen población (mismo universo).
    with_pop = [c for c in STATES if pop.get(c)]
    total_pop = sum(pop[c] for c in with_pop)
    national: dict[str, float | None] = {}
    for ind in indicators:
        total = win.loc[(win["indicator"] == ind) & (win["state_code"].isin(with_pop)), "count"].sum()
        national[ind] = (float(total) / total_pop * 1e5) if total_pop and len(with_pop) >= 16 else None

    result: dict[str, dict] = {}
    for code, meta in STATES.items():
        per_ind = {}
        ratios: list[float] = []
        reasons: list[str] = []
        for ind in indicators:
            sub = win[(win["state_code"] == code) & (win["indicator"] == ind)].sort_values(["year", "month"])
            months_present = int(sub["count"].notna().sum())
            events = float(sub["count"].sum())
            population = pop.get(code)
            entry: dict = {"indicator": ind, "events": int(events), "months_with_data": months_present,
                           "months_expected": months}  # fmt: skip
            if not population:
                reasons.append(f"{INDICATORS[ind]}: falta población")
            elif months_present < MIN_MONTHS_FRACTION * months:
                reasons.append(f"{INDICATORS[ind]}: solo {months_present} de {months} meses con datos")
            elif events < MIN_EVENTS:
                reasons.append(f"{INDICATORS[ind]}: menos de {MIN_EVENTS} registros (tasa inestable)")
            elif not national[ind]:
                reasons.append(f"{INDICATORS[ind]}: sin tasa nacional de referencia")
            else:
                rate = events / population * 1e5
                half = 1.96 * math.sqrt(events) / population * 1e5  # IC 95 % (Poisson, aprox. normal)
                ratio = rate / national[ind]
                lo, hi = (rate - half) / national[ind], (rate + half) / national[ind]
                entry.update({
                    "rate_per_100k": round(rate, 2),
                    "ci95_per_100k": [round(max(rate - half, 0), 2), round(rate + half, 2)],
                    "national_rate_per_100k": round(national[ind], 2),
                    "ratio_to_national": round(ratio, 2),
                    "level": _classify(ratio),
                    "level_is_stable": _classify(lo) == _classify(hi),
                    "trend": _trend(sub["count"].fillna(0).to_numpy(dtype=float)),
                })  # fmt: skip
                ratios.append(ratio)
            per_ind[ind] = entry
        if len(ratios) != len(indicators):
            result[code] = _insufficient(code, "; ".join(reasons), per_ind)
            continue
        composite = float(np.exp(np.mean(np.log(np.maximum(ratios, 1e-6)))))
        level = _classify(composite)
        result[code] = {
            "state_code": code,
            "state_name": meta["name"],
            "level": level,
            "label": RISK_LEVELS[level]["label"],
            "composite_ratio": round(composite, 2),
            "indicators": per_ind,
            "explanation": explain(meta["name"], level, composite, per_ind),
        }
    return {
        "period": {"end": f"{end[0]:04d}-{end[1]:02d}", "months": months},
        "indicators": indicators,
        "national_rates_per_100k": {k: (round(v, 2) if v else None) for k, v in national.items()},
        "states": result,
        "levels": RISK_LEVELS,
        "notice": NOT_SAFE_NOTICE,
        "is_demo": ds.is_demo,
    }


def _insufficient(code: str, reason: str, per_ind: dict | None = None) -> dict:
    return {
        "state_code": code,
        "state_name": STATES[code]["name"],
        "level": "insuficiente",
        "label": RISK_LEVELS["insuficiente"]["label"],
        "composite_ratio": None,
        "indicators": per_ind or {},
        "explanation": f"No se calcula una clasificación para {STATES[code]['name']}: {reason}. "
        + RISK_LEVELS["insuficiente"]["meaning"],
    }


def explain(name: str, level: str, composite: float, per_ind: dict) -> str:
    """Explicación en lenguaje claro, con las cifras que la justifican."""
    require_allowed("tendencia_territorial")
    parts = []
    for ind, e in per_ind.items():
        trend = e.get("trend", {}).get("direction")
        trend_txt = {"al_alza": "con tendencia al alza", "a_la_baja": "con tendencia a la baja",
                     "estable": "sin tendencia clara"}.get(trend or "", "")  # fmt: skip
        stab = "" if e.get("level_is_stable") else " (clasificación poco estable por el margen de error)"
        parts.append(
            f"{INDICATORS[ind]}: {e['rate_per_100k']} por cada 100 mil habitantes, "
            f"{e['ratio_to_national']} veces la tasa nacional, {trend_txt}{stab}"
        )
    return (
        f"{name}: {RISK_LEVELS[level]['label'].lower()} (índice combinado {composite:.2f} veces la tasa nacional). "
        + ". ".join(parts)
        + ". "
        + RISK_LEVELS[level]["meaning"]
    )


def national_summary(ds: Dataset, months: int = 12) -> dict:
    end = latest_period(ds)
    if end is None:
        return {"available": False, "indicators": {}, "is_demo": ds.is_demo}
    out = {}
    prev_end_idx = _period_index(*end) - months
    prev_end = (prev_end_idx // 12, prev_end_idx % 12 + 1)
    for ind, label in INDICATORS.items():
        cur = _window(ds.state[ds.state["indicator"] == ind], end, months)["count"].sum()
        prev = _window(ds.state[ds.state["indicator"] == ind], prev_end, months)["count"].sum()
        change = round(100 * (cur - prev) / prev, 1) if prev else None
        monthly = (
            _window(ds.state[ds.state["indicator"] == ind], end, months)
            .groupby(["year", "month"])["count"].sum().reset_index()
        )  # fmt: skip
        out[ind] = {
            "label": label,
            "total": int(cur),
            "previous_total": int(prev),
            "change_pct": change,
            "series": [{"period": f"{int(r.year):04d}-{int(r.month):02d}", "count": int(r["count"])}
                       for _, r in monthly.iterrows()],  # fmt: skip
        }
    return {
        "available": True,
        "period": {"end": f"{end[0]:04d}-{end[1]:02d}", "months": months},
        "indicators": out,
        "is_demo": ds.is_demo,
        "sources": ds.sources,
        "updated_at": ds.updated_at,
    }


def state_series(ds: Dataset, state_code: str, indicator: str) -> list[dict]:
    sub = ds.state[(ds.state["state_code"] == state_code) & (ds.state["indicator"] == indicator)]
    sub = sub.sort_values(["year", "month"])
    return [{"period": f"{int(r.year):04d}-{int(r.month):02d}", "count": None if pd.isna(r["count"]) else int(r["count"]),
             "source": r["source"]} for _, r in sub.iterrows()]  # fmt: skip


def municipal_table(ds: Dataset, state_code: str, indicator: str, months: int = 12) -> dict:
    if ds.municipal.empty:
        return {"available": False, "rows": [],
                "note": "No se han cargado estadísticas municipales. Use scripts/ingest_sesnsp.py con el archivo "
                "municipal oficial del SESNSP."}  # fmt: skip
    df = ds.municipal
    df = df[(df["state_code"].astype(str).str.zfill(2) == state_code) & (df["indicator"] == indicator)]
    end = latest_period(ds)
    if df.empty or end is None:
        return {"available": True, "rows": [], "note": "Sin registros para el filtro elegido."}
    win = _window(df, end, months)
    grouped = win.groupby(["mun_code", "mun_name"])["count"].sum().reset_index().sort_values("count", ascending=False)
    return {"available": True, "rows": [{"mun_code": r.mun_code, "mun_name": r.mun_name, "count": int(r["count"])}
                                        for _, r in grouped.iterrows()],
            "note": "Conteos absolutos de carpetas de investigación; sin población municipal no se calculan tasas."}  # fmt: skip


def sources_available(ds: Dataset) -> list[str]:
    return sorted(ds.state["source"].dropna().unique().tolist()) if not ds.state.empty else []
