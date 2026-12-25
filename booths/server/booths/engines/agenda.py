"""Agenda propia: eventos, recordatorios y avisos. Los clientes la muestran y la llevan al dispositivo."""

from datetime import datetime, timedelta

from booths import clock
from booths.db import DB, Row, new_id


def _ics(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


class Agenda:
    def __init__(self, db: DB) -> None:
        self.db = db

    def notify(self, kind: str, title: str, body: str, ref: str | None = None) -> None:
        self.db.insert("notifications", {
            "kind": kind, "title": title, "body": body, "ref": ref, "created_at": clock.iso(), "read_at": None,
        })  # fmt: skip

    # --- eventos ---
    def add_event(self, title: str, starts_at: str, ends_at: str | None, location: str = "", notes: str = "") -> Row:
        end = ends_at or clock.iso(clock.parse(starts_at) + timedelta(hours=1))
        if end <= starts_at:
            raise ValueError("El evento termina antes de empezar.")
        row = {
            "id": new_id(), "title": title, "starts_at": starts_at, "ends_at": end, "location": location,
            "notes": notes, "created_at": clock.iso(),
        }  # fmt: skip
        overlap = self.events(starts_at, end)
        self.db.insert("events", row)
        return {**row, "overlaps": [e["title"] for e in overlap]}

    def events(self, start: str, end: str) -> list[Row]:
        return self.db.all("SELECT * FROM events WHERE starts_at<? AND ends_at>? ORDER BY starts_at", end, start)

    def delete_event(self, id_: str) -> bool:
        return self.db.run("DELETE FROM events WHERE id=?", id_) > 0

    def ics(self) -> str:
        def stamp(v: str) -> str:
            return clock.parse(v).strftime("%Y%m%dT%H%M%SZ")

        lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//BOOTHS//ES", "CALSCALE:GREGORIAN"]
        for e in self.db.all("SELECT * FROM events ORDER BY starts_at"):
            lines += [
                "BEGIN:VEVENT", f"UID:{e['id']}@booths", f"DTSTAMP:{stamp(e['created_at'])}",
                f"DTSTART:{stamp(e['starts_at'])}", f"DTEND:{stamp(e['ends_at'])}", f"SUMMARY:{_ics(e['title'])}",
                f"LOCATION:{_ics(e['location'])}", f"DESCRIPTION:{_ics(e['notes'])}", "END:VEVENT",
            ]  # fmt: skip
        return "\r\n".join([*lines, "END:VCALENDAR", ""])

    # --- recordatorios ---
    def add_reminder(self, text: str, due_at: str, repeat: str | None = None) -> Row:
        if due_at <= clock.iso():
            raise ValueError("Esa hora ya pasó.")
        row = {
            "id": new_id(), "text": text, "due_at": due_at, "repeat": repeat, "status": "activo",
            "created_at": clock.iso(),
        }  # fmt: skip
        self.db.insert("reminders", row)
        return row

    def reminders(self) -> list[Row]:
        return self.db.all("SELECT * FROM reminders WHERE status='activo' ORDER BY due_at")

    def cancel_reminder(self, id_: str) -> bool:
        return self.db.run("UPDATE reminders SET status='cancelado' WHERE id=? AND status='activo'", id_) > 0

    def fire_due(self, tz: str) -> int:
        due = self.db.all("SELECT * FROM reminders WHERE status='activo' AND due_at<=?", clock.iso())
        for r in due:
            with self.db.tx():
                when: datetime = clock.parse(r["due_at"])
                late = (clock.now() - when).total_seconds() > 300
                body = f"Era para las {clock.human(r['due_at'], tz)}; el servidor estaba apagado." if late else ""
                self.notify("recordatorio", r["text"], body, r["id"])
                if r["repeat"]:
                    self.db.update("reminders", r["id"], {"due_at": clock.iso(clock.advance(when, r["repeat"], tz))})
                else:
                    self.db.update("reminders", r["id"], {"status": "avisado"})
        return len(due)

    def notifications(self, unread: bool = True, after: int = 0) -> list[Row]:
        extra = "AND read_at IS NULL" if unread else ""
        return self.db.all(f"SELECT * FROM notifications WHERE id>? {extra} ORDER BY id DESC LIMIT 100", after)

    def mark_read(self, ids: list[int]) -> None:
        with self.db.tx():
            for i in ids:
                self.db.run("UPDATE notifications SET read_at=? WHERE id=? AND read_at IS NULL", clock.iso(), i)
