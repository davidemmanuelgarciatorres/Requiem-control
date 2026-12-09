"""La ingesta de datos oficiales se prueba con un archivo FICTICIO en el formato publicado por el SESNSP."""

import subprocess
import sys
from pathlib import Path

from app.analysis import stats

ROOT = Path(__file__).resolve().parents[2]
MONTHS = "Enero,Febrero,Marzo,Abril,Mayo,Junio,Julio,Agosto,Septiembre,Octubre,Noviembre,Diciembre"


def test_ingest_sesnsp_format(tmp_path):
    header = f"Año,Clave_Ent,Entidad,Bien jurídico afectado,Tipo de delito,Subtipo de delito,Modalidad,{MONTHS}\n"
    rows = []
    for code in range(1, 33):
        vals = ",".join(["10"] * 12)
        rows.append(f"2025,{code},Entidad {code},La vida y la Integridad corporal,Homicidio,Homicidio doloso,Con arma de fuego,{vals}")
        rows.append(f"2025,{code},Entidad {code},La vida y la Integridad corporal,Homicidio,Homicidio culposo,En accidente,{vals}")
        rows.append(f"2025,{code},Entidad {code},El patrimonio,Robo a casa habitación,Robo a casa habitación,Con violencia,{vals}")
        rows.append(f"2025,{code},Entidad {code},La libertad personal,Extorsión,Extorsión,Extorsión,{vals}")
    src = tmp_path / "IDEFC_FICTICIO.csv"
    src.write_text(header + "\n".join(rows), encoding="latin-1")
    pop = tmp_path / "pob.csv"
    pop.write_text("state_code,year,population,source\n" + "\n".join(f"{c:02d},2025,1000000,FICTICIO" for c in range(1, 33)))
    out = tmp_path / "data" / "processed"
    r = subprocess.run([sys.executable, str(ROOT / "scripts/ingest_sesnsp.py"), "--estatal", str(src), "--poblacion",
                        str(pop), "--out", str(out), "--corte", "2026-01-20"], capture_output=True, text=True)  # fmt: skip
    assert r.returncode == 0, r.stderr
    ds = stats.load_dataset(tmp_path / "data", allow_demo=False)
    assert not ds.is_demo
    hom = ds.state[(ds.state.indicator == "homicidios") & (ds.state.state_code == "01")]
    assert len(hom) == 12 and int(hom["count"].sum()) == 120  # solo dolosos, no culposos
    risk = stats.state_risk(ds, ["homicidios"])
    assert risk["states"]["01"]["level"] == "moderado"  # todos iguales a la tasa nacional
