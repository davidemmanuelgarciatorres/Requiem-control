"""Datos de EJEMPLO para probar REQUIEM o enseñarlo a un cliente en un minuto.

Genera (de forma reproducible) movimientos de 12 meses, inventario y ventas por cliente para tres giros, y
llena el perfil del negocio. Todo queda marcado como «(ejemplo)» y se puede borrar como cualquier conjunto.
No cuenta como importación del plan.
"""

import random
import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.errors import ApiError
from app.ingestion import service
from app.models import Dataset
from app.reality import model as bmodel

KINDS = ("hardware", "restaurant", "store")
SUFFIX = " (ejemplo)"

_PROFILES: dict[str, dict[str, Any]] = {
    "hardware": {
        "business_type": "retail",
        "base": 180000,
        "cash_available": 320000,
        "fixed_costs_monthly": 52000,
        "employees": 6,
        "avg_salary_monthly": 11000,
        "branches": 1,
        "products": [
            "Tornillo 1/4",
            "Cemento 50kg",
            "Pintura vinílica 19L",
            "Taladro 1/2",
            "Cable calibre 12",
            "Tubo PVC 1/2",
            "Llave Stilson",
            "Martillo",
            "Lija 100",
            "Foco LED 9W",
            "Silicón",
            'Brocha 3"',
        ],
        "concepts": {"Renta": 18000, "Nómina": 66000, "Proveedores": 85000, "Luz y agua": 4500},
    },
    "restaurant": {
        "business_type": "restaurant",
        "base": 240000,
        "cash_available": 150000,
        "fixed_costs_monthly": 70000,
        "employees": 9,
        "avg_salary_monthly": 9500,
        "branches": 1,
        "products": [
            "Tortilla (kg)",
            "Carne de res (kg)",
            "Pollo (kg)",
            "Aceite (L)",
            "Queso (kg)",
            "Refresco",
            "Aguacate (kg)",
            "Cebolla (kg)",
            "Jitomate (kg)",
            "Café (kg)",
        ],
        "concepts": {"Renta": 25000, "Nómina": 85000, "Insumos": 96000, "Gas": 7000},
    },
    "store": {
        "business_type": "retail",
        "base": 130000,
        "cash_available": 90000,
        "fixed_costs_monthly": 32000,
        "employees": 3,
        "avg_salary_monthly": 9000,
        "branches": 1,
        "products": [
            "Refresco 600ml",
            "Galletas",
            "Leche 1L",
            "Pan de caja",
            "Huevo (kg)",
            "Papas",
            "Detergente",
            "Papel higiénico",
            "Atún",
            "Arroz 1kg",
            "Frijol 1kg",
            "Aceite 1L",
        ],
        "concepts": {"Renta": 9000, "Nómina": 27000, "Proveedores": 70000, "Luz": 2500},
    },
}


def _movements(kind: str, rng: random.Random, today: date) -> bytes:
    p = _PROFILES[kind]
    lines = ["Fecha;Concepto;Monto"]
    for i in range(12, 0, -1):
        month = (today.replace(day=1) - timedelta(days=30 * i)).replace(day=15)
        season = 1 + 0.12 * (1 if month.month in (11, 12) else -1 if month.month in (1, 2) else 0)
        sales = p["base"] * season * (1 + 0.015 * (12 - i)) * rng.uniform(0.93, 1.07)
        lines.append(f"{month.strftime('%d/%m/%Y')};Ventas;{sales:.2f}")
        for concept, amount in p["concepts"].items():
            lines.append(f"{month.strftime('%d/%m/%Y')};{concept};-{amount * rng.uniform(0.95, 1.08):.2f}")
    return ("\n".join(lines) + "\n").encode()


def _inventory(kind: str, rng: random.Random, today: date) -> bytes:
    lines = ["Producto;Categoría;Existencia;Costo unitario;Último movimiento"]
    for i, name in enumerate(_PROFILES[kind]["products"]):
        qty = 0 if i % 7 == 3 else rng.choice([2, 4, 6, 15, 40, 120, 300])
        days = rng.choice([3, 10, 25, 60, 120])
        lines.append(
            f"{name};{'General' if i % 2 else 'Básicos'};{qty};{rng.uniform(8, 900):.2f};{(today - timedelta(days=days)).strftime('%d/%m/%Y')}"
        )
    return ("\n".join(lines) + "\n").encode()


def _customers(rng: random.Random, today: date) -> bytes:
    names = [
        "Constructora Pérez",
        "María López",
        "Taller El Rayo",
        "Hotel Azul",
        "Juan Ramírez",
        "Escuela Sol",
        "Ana Torres",
        "Grupo Norte",
        "Luis Gómez",
        "Cafetería Luna",
        "Pedro Díaz",
        "Clínica Vida",
    ]
    lines = ["Cliente;Fecha;Importe"]
    for i, name in enumerate(names):
        last = rng.choice([5, 15, 40, 80, 150, 220]) if i % 4 else rng.choice([5, 12])
        for k in range(rng.randint(1, 9)):
            d = today - timedelta(days=last + k * rng.randint(12, 35))
            lines.append(f"{name};{d.strftime('%d/%m/%Y')};{rng.uniform(300, 9000) * (3 if i < 2 else 1):.2f}")
    return ("\n".join(lines) + "\n").encode()


_ROLES = {
    "movements": {"Fecha": "date", "Concepto": "category", "Monto": "amount"},
    "inventory": {
        "Producto": "product",
        "Categoría": "category",
        "Existencia": "quantity",
        "Costo unitario": "amount",
        "Último movimiento": "date",
    },
    "customers": {"Cliente": "customer", "Fecha": "date", "Importe": "amount"},
}
_NAMES = {"movements": "Movimientos", "inventory": "Inventario", "customers": "Ventas por cliente"}


def load(db: Session, org_id: uuid.UUID, user_id: uuid.UUID, kind: str, ip: str | None) -> list[str]:
    if kind not in KINDS:
        raise ApiError(422, "samples.unknown_kind", "Giro de ejemplo desconocido.")
    existing = db.execute(
        select(Dataset.id).where(Dataset.organization_id == org_id, Dataset.name.like(f"%{SUFFIX}"))
    ).first()
    if existing:
        raise ApiError(409, "samples.already_loaded", "Ya cargaste datos de ejemplo. Bórralos antes de cargar otros.")
    rng = random.Random(f"{kind}:{org_id}")  # noqa: S311 - datos de ejemplo, no criptografía
    today = date.today()
    files = {
        "movements": _movements(kind, rng, today),
        "inventory": _inventory(kind, rng, today),
        "customers": _customers(rng, today),
    }
    created = []
    for key, content in files.items():
        up, table = service.create_upload(
            db, org_id=org_id, user_id=user_id, filename=f"{key}-ejemplo.csv", content=content, sheet=None, ip=ip
        )
        preview = service.preview(db, up, table)
        mapping = [
            {
                "key": c["key"],
                "name": c["name"],
                "type": "text" if c["type"] == "empty" else c["type"],
                "role": _ROLES[key].get(c["name"], c["suggested_role"]),
                "include": True,
            }
            for c in preview["report"]["columns"]
        ]
        ds = service.confirm(db, up, name=_NAMES[key] + SUFFIX, mapping=mapping, user_id=user_id, ip=ip)
        created.append(str(ds.id))
    p = _PROFILES[kind]
    if bmodel.get_profile(db, org_id) is None:  # nunca pisa un perfil real
        bmodel.save_profile(
            db,
            org_id,
            user_id,
            {
                k: p[k]
                for k in (
                    "business_type",
                    "cash_available",
                    "fixed_costs_monthly",
                    "employees",
                    "avg_salary_monthly",
                    "branches",
                )
            },
        )
    audit.record(db, "data.samples_loaded", organization_id=org_id, user_id=user_id, details={"kind": kind})
    return created
