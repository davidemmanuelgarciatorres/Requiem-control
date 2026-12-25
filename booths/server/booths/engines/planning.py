"""Proyectos y tareas: subtareas, dependencias, prioridades, calendario e informes de avance."""

from datetime import UTC, timedelta
from typing import Any, Literal

from booths import clock
from booths.db import DB, Row, new_id

Status = Literal["pendiente", "en_curso", "bloqueada", "hecha", "descartada"]
OPEN = ("pendiente", "en_curso", "bloqueada")


class PlanError(ValueError):
    pass


class Planning:
    def __init__(self, db: DB) -> None:
        self.db = db

    # --- proyectos ---
    def projects(self) -> list[Row]:
        rows = self.db.all("SELECT * FROM projects ORDER BY status='activo' DESC, updated_at DESC")
        return [{**p, **self._progress(self.tasks(p["id"]))} for p in rows]

    def project(self, id_: str) -> Row:
        p = self.db.one("SELECT * FROM projects WHERE id=?", id_)
        if not p:
            raise PlanError("No existe ese proyecto.")
        tasks = self.tasks(id_)
        return {**p, **self._progress(tasks), "tasks": tasks}

    def create_project(self, title: str, goal: str, tasks: list[dict[str, Any]] | None = None) -> Row:
        """`tasks` puede referirse a otras de la misma lista por su posición (1, 2, 3…)."""
        id_, t = new_id(), clock.iso()
        with self.db.tx():
            self.db.insert("projects", {
                "id": id_, "title": title, "goal": goal, "status": "activo", "created_at": t, "updated_at": t,
            })  # fmt: skip
            ids: list[str] = []
            for spec in tasks or []:
                parent = self._position(spec.get("parent"), ids)
                row = self.create_task(
                    title=spec["title"], notes=spec.get("notes") or "", priority=spec.get("priority") or 2,
                    due=spec.get("due"), estimate_hours=spec.get("estimate_hours"), project_id=id_, parent_id=parent,
                )  # fmt: skip
                ids.append(row["id"])
            for i, spec in enumerate(tasks or []):
                for d in spec.get("depends_on") or []:
                    target = self._position(d, ids)
                    assert target
                    self.add_dependency(ids[i], target)
        return self.project(id_)

    @staticmethod
    def _position(n: int | None, ids: list[str]) -> str | None:
        if n is None:
            return None
        if not 1 <= n <= len(ids):
            raise PlanError(f"La tarea número {n} no existe en la lista (o aparece después).")
        return ids[n - 1]

    def update_project(self, id_: str, **changes: Any) -> Row:
        self.project(id_)
        self.db.update("projects", id_, {**{k: v for k, v in changes.items() if v}, "updated_at": clock.iso()})
        return self.project(id_)

    def delete_project(self, id_: str) -> bool:
        return self.db.run("DELETE FROM projects WHERE id=?", id_) > 0

    # --- tareas ---
    def tasks(self, project_id: str | None = None, only_open: bool = False) -> list[Row]:
        where, args = ["1=1"], []
        if project_id:
            where.append("project_id=?")
            args.append(project_id)
        if only_open:
            where.append(f"status IN {OPEN}")
        rows = self.db.all(f"SELECT * FROM tasks WHERE {' AND '.join(where)} ORDER BY position", *args)
        deps: dict[str, list[str]] = {}
        for d in self.db.all("SELECT * FROM task_deps"):
            deps.setdefault(d["task_id"], []).append(d["depends_on"])
        state = {r["id"]: r["status"] for r in self.db.all("SELECT id, status FROM tasks")}
        for r in rows:
            r["depends_on"] = deps.get(r["id"], [])
            r["waiting_for"] = [d for d in r["depends_on"] if state.get(d) in OPEN]
            r["overdue"] = bool(r["due"] and r["status"] in OPEN and r["due"] < clock.iso())
        return rows

    def task(self, id_: str) -> Row:
        found = next((t for t in self.tasks() if t["id"] == id_), None)
        if not found:
            raise PlanError("No existe esa tarea.")
        return found

    def create_task(
        self, *, title: str, notes: str = "", priority: int = 2, due: str | None = None,
        estimate_hours: float | None = None, project_id: str | None = None, parent_id: str | None = None,
        depends_on: list[str] | None = None,
    ) -> Row:  # fmt: skip
        id_, t = new_id(), clock.iso()
        with self.db.tx():
            if parent_id:
                project_id = self.task(parent_id)["project_id"]
            if project_id and not self.db.one("SELECT 1 FROM projects WHERE id=?", project_id):
                raise PlanError("No existe ese proyecto.")
            pos = int(self.db.value("SELECT COALESCE(MAX(position),0)+1 FROM tasks"))
            self.db.insert("tasks", {
                "id": id_, "project_id": project_id, "parent_id": parent_id, "title": title, "notes": notes,
                "status": "pendiente", "priority": priority, "due": due, "estimate_hours": estimate_hours,
                "position": pos, "created_at": t, "updated_at": t, "done_at": None,
            })  # fmt: skip
            for d in depends_on or []:
                self.add_dependency(id_, d)
            self._touch(project_id)
        return self.task(id_)

    def update_task(self, id_: str, *, force: bool = False, **changes: Any) -> Row:
        """Una tarea no se da por hecha si le quedan dependencias o subtareas abiertas, salvo `force`."""
        with self.db.tx():
            t = self.task(id_)
            new = {k: v for k, v in changes.items() if v is not None}
            if new.get("status") == "hecha" and not force:
                kids = self.db.value(f"SELECT COUNT(*) FROM tasks WHERE parent_id=? AND status IN {OPEN}", id_)
                if t["waiting_for"] or kids:
                    raise PlanError("Aún tiene dependencias o subtareas abiertas.")
            if "status" in new:
                new["done_at"] = clock.iso() if new["status"] == "hecha" else None
            self.db.update("tasks", id_, {**new, "updated_at": clock.iso()})
            self._touch(t["project_id"])
        return self.task(id_)

    def delete_task(self, id_: str) -> bool:
        return self.db.run("DELETE FROM tasks WHERE id=?", id_) > 0

    def _touch(self, project_id: str | None) -> None:
        if project_id:
            self.db.update("projects", project_id, {"updated_at": clock.iso()})

    def add_dependency(self, task_id: str, depends_on: str) -> None:
        self.task(task_id)
        self.task(depends_on)
        # ¿`depends_on` ya espera (directa o indirectamente) a `task_id`?
        graph: dict[str, list[str]] = {}
        for d in self.db.all("SELECT * FROM task_deps"):
            graph.setdefault(d["task_id"], []).append(d["depends_on"])
        stack, seen = [depends_on], set()
        while stack:
            cur = stack.pop()
            if cur == task_id:
                raise PlanError("Esa dependencia crea un círculo: las dos tareas se esperarían entre sí.")
            if cur not in seen:
                seen.add(cur)
                stack.extend(graph.get(cur, []))
        self.db.run("INSERT OR IGNORE INTO task_deps(task_id, depends_on) VALUES(?,?)", task_id, depends_on)

    # --- seguimiento ---
    @staticmethod
    def _progress(tasks: list[Row]) -> Row:
        parents = {t["parent_id"] for t in tasks}
        leaves = [t for t in tasks if t["id"] not in parents and t["status"] != "descartada"]
        done = sum(t["status"] == "hecha" for t in leaves)
        return {"total": len(leaves), "done": done, "progress": round(100 * done / len(leaves)) if leaves else 0}

    def next_actions(self, project_id: str | None = None, limit: int = 5) -> list[Row]:
        """Lo que se puede hacer ya: abierto, sin esperar a nada y sin subtareas pendientes."""
        tasks = self.tasks(project_id, only_open=True)
        parents = {t["parent_id"] for t in tasks}
        ready = [t for t in tasks if not t["waiting_for"] and t["id"] not in parents and t["status"] != "bloqueada"]
        ready.sort(key=lambda t: (t["status"] != "en_curso", t["due"] or "9999", t["priority"], t["position"]))
        return ready[:limit]

    def report(self, project_id: str) -> Row:
        p = self.project(project_id)
        titles = {t["id"]: t["title"] for t in p["tasks"]}
        week = clock.iso(clock.now() - timedelta(days=7))
        return {
            "project": p["title"], "goal": p["goal"], "progress": p["progress"], "done": p["done"], "total": p["total"],
            "done_last_7_days": [t["title"] for t in p["tasks"] if t["done_at"] and t["done_at"] > week],
            "in_progress": [t["title"] for t in p["tasks"] if t["status"] == "en_curso"],
            "overdue": [{"title": t["title"], "due": t["due"]} for t in p["tasks"] if t["overdue"]],
            "obstacles": [
                {"title": t["title"], "waiting_for": [titles.get(d, "otra tarea") for d in t["waiting_for"]],
                 "notes": t["notes"]}
                for t in p["tasks"] if t["status"] == "bloqueada" or (t["waiting_for"] and t["status"] in OPEN)
            ],
            "next": [t["title"] for t in self.next_actions(project_id)],
        }  # fmt: skip

    def schedule(self, project_id: str, start: str, hours_per_day: float, tz: str) -> list[Row]:
        """Reparte las tareas por días laborables respetando dependencias. Sin estimación se suponen 2 h."""
        if not 0.5 <= hours_per_day <= 24:
            raise PlanError("Las horas por día deben estar entre 0.5 y 24.")
        tasks = [t for t in self.tasks(project_id, only_open=True)]
        parents = {t["parent_id"] for t in tasks}
        left = [t for t in tasks if t["id"] not in parents]
        day = clock.parse(start).astimezone(clock.zone(tz)).replace(hour=0, minute=0, second=0, microsecond=0)
        free, placed, out = hours_per_day, set[str](), []

        def next_day() -> None:
            nonlocal day, free
            day, free = day + timedelta(days=1), hours_per_day
            while day.weekday() >= 5:
                day += timedelta(days=1)

        while day.weekday() >= 5:
            day += timedelta(days=1)
        while left:
            ids = {t["id"] for t in left}
            ready = [t for t in left if not any(d in ids for d in t["depends_on"])]
            ready = ready or left  # dependencia en una tarea madre: no bloquea el reparto
            task = min(ready, key=lambda t: (t["priority"], t["due"] or "9999", t["position"]))
            left.remove(task)
            placed.add(task["id"])
            need = task["estimate_hours"] or 2.0
            if free <= 0:
                next_day()
            first = day
            while need > free:
                need -= free
                next_day()
            free -= need
            out.append({
                "task_id": task["id"], "title": task["title"], "from": first.strftime("%Y-%m-%d"),
                "to": day.strftime("%Y-%m-%d"), "assumed_estimate": task["estimate_hours"] is None,
                "late": bool(task["due"] and day.astimezone(UTC) > clock.parse(task["due"])),
            })  # fmt: skip
        return out
