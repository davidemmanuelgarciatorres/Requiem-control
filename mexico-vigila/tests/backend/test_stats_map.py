import json
from pathlib import Path

from app.analysis import stats
from app.core.catalogs import STATES

ROOT = Path(__file__).resolve().parents[2]


def test_geojson_has_32_states_with_inegi_codes():
    for path in (ROOT / "data/geo/mexico_estados.geojson", ROOT / "frontend/public/data/mexico_estados.geojson"):
        gj = json.loads(path.read_text("utf-8"))
        codes = sorted(f["properties"]["cve_ent"] for f in gj["features"])
        assert codes == sorted(STATES)
        for f in gj["features"]:
            assert f["geometry"]["type"] == "MultiPolygon"
            for poly in f["geometry"]["coordinates"]:
                for ring in poly:
                    assert ring[0] == ring[-1] and len(ring) >= 4
                    assert all(-119 < x < -86 and 14 < y < 33 for x, y in ring)


def test_risk_has_every_state_and_never_says_safe(client):
    body = client.get("/api/stats/risk", params={"indicators": "homicidios,extorsiones"}).json()
    assert set(body["states"]) == set(STATES)
    assert body["is_demo"] is True
    text = json.dumps(body, ensure_ascii=False).lower()
    assert "ningún territorio se clasifica como seguro" in text
    assert "no significa que el lugar sea seguro" in text
    for s in body["states"].values():
        assert s["level"] in {"bajo", "moderado", "elevado", "insuficiente"}
        assert s["explanation"]


def test_missing_population_means_insufficient(client):
    body = client.get("/api/stats/risk", params={"indicators": "homicidios"}).json()
    colima = body["states"]["06"]
    assert colima["level"] == "insuficiente" and "población" in colima["explanation"]


def test_missing_months_means_insufficient(client):
    body = client.get("/api/stats/risk", params={"indicators": "desapariciones"}).json()
    assert body["states"]["04"]["level"] == "insuficiente"
    assert "meses" in body["states"]["04"]["explanation"]


def test_classification_thresholds():
    assert stats._classify(0.5) == "bajo"
    assert stats._classify(1.0) == "moderado"
    assert stats._classify(1.5) == "moderado"
    assert stats._classify(1.51) == "elevado"


def test_trend_detection():
    import numpy as np

    assert stats._trend(np.array([10, 12, 14, 16, 18, 20, 22, 24], dtype=float))["direction"] == "al_alza"
    assert stats._trend(np.array([10, 11, 10, 11, 10, 11, 10, 11], dtype=float))["direction"] == "estable"
    assert stats._trend(np.array([1, 2], dtype=float))["direction"] == "sin_datos"


def test_no_data_means_insufficient_everywhere(tmp_path):
    ds = stats.load_dataset(tmp_path, allow_demo=False)
    result = stats.state_risk(ds, ["homicidios"])
    assert all(s["level"] == "insuficiente" for s in result["states"].values())


def test_official_data_takes_precedence(tmp_path):
    (tmp_path / "processed").mkdir()
    (tmp_path / "processed/incidencia_estatal.csv").write_text(
        "state_code,year,month,indicator,count,source\n01,2025,1,homicidios,5,FUENTE FICTICIA DE PRUEBA\n", "utf-8")
    ds = stats.load_dataset(tmp_path, allow_demo=True)
    assert ds.is_demo is False


def test_period_and_source_filters(client):
    r = client.get("/api/stats/risk", params={"indicators": "robos", "end": "2024-12", "months": 6})
    assert r.json()["period"] == {"end": "2024-12", "months": 6}
    assert client.get("/api/stats/risk", params={"end": "2024-13"}).status_code == 422
    assert client.get("/api/stats/risk", params={"indicators": "inventado"}).status_code == 422
    r = client.get("/api/stats/risk", params={"source": "otra fuente"})
    assert all(s["level"] == "insuficiente" for s in r.json()["states"].values())


def test_summary_series_and_municipal(client):
    s = client.get("/api/stats/summary").json()
    assert s["available"] and len(s["indicators"]["homicidios"]["series"]) == 12
    series = client.get("/api/stats/series/09", params={"indicator": "robos"}).json()["series"]
    assert len(series) == 36
    mun = client.get("/api/stats/municipal/09").json()
    assert mun["available"] is False and "municipales" in mun["note"]
    assert client.get("/api/stats/series/99").status_code == 422
