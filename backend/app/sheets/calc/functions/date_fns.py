"""Fecha y hora. Las fechas son números de serie de Excel (1 = 1/1/1900) y las horas, fracciones de día."""

import calendar
import math
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from app.sheets import values as typed
from app.sheets.calc import xl
from app.sheets.calc.functions.base import (
    Arg,
    Evaluator,
    Result,
    XlError,
    area,
    integer,
    num,
    opt_int,
    present,
    register,
    text,
)


def _today(ev: Evaluator) -> tuple[date, float]:
    now = ev.ctx.now()
    tz = ev.settings.get("timezone") or "America/Mexico_City"
    try:
        local = now.astimezone(ZoneInfo(str(tz)))
    except (KeyError, ValueError):
        local = now
    return local.date(), xl.datetime_serial(local.replace(tzinfo=None))


@register("TODAY", "HOY", "date", 0, 0, volatile=True)
def TODAY(ev: Evaluator, a: list[Arg]) -> Result:
    return xl.date_serial(_today(ev)[0])


@register("NOW", "AHORA", "date", 0, 0, volatile=True)
def NOW(ev: Evaluator, a: list[Arg]) -> Result:
    return _today(ev)[1]


def _make_date(y: int, m: int, d: int) -> float:
    if 0 <= y < 1900:
        y += 1900
    if y < 0 or y > 9999:
        raise xl.NUM
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    if not 1 <= y <= 9999:
        raise xl.NUM
    first = xl.date_serial(date(y, m, 1))
    serial = first + d - 1
    if serial < 0 or serial > 2958465:
        raise xl.NUM
    return serial


@register("DATE", "FECHA", "date", 3, 3)
def DATE(ev: Evaluator, a: list[Arg]) -> Result:
    return _make_date(integer(ev, a[0]), integer(ev, a[1]), integer(ev, a[2]))


@register("TIME", "NSHORA", "date", 3, 3)
def TIME(ev: Evaluator, a: list[Arg]) -> Result:
    total = integer(ev, a[0]) * 3600 + integer(ev, a[1]) * 60 + integer(ev, a[2])
    if total < 0:
        raise xl.NUM
    return (total % 86400) / 86400


def _serial(ev: Evaluator, arg: Arg) -> float:
    n = num(ev, arg)
    if n < 0:
        raise xl.NUM
    return n


@register("YEAR", "AÑO", "date", 1, 1)
def YEAR(ev: Evaluator, a: list[Arg]) -> Result:
    return float(xl.serial_ymd(_serial(ev, a[0]))[0])


@register("MONTH", "MES", "date", 1, 1)
def MONTH(ev: Evaluator, a: list[Arg]) -> Result:
    return float(xl.serial_ymd(_serial(ev, a[0]))[1])


@register("DAY", "DIA", "date", 1, 1)
def DAY(ev: Evaluator, a: list[Arg]) -> Result:
    return float(xl.serial_ymd(_serial(ev, a[0]))[2])


@register("HOUR", "HORA", "date", 1, 1)
def HOUR(ev: Evaluator, a: list[Arg]) -> Result:
    return float(xl.time_parts(_serial(ev, a[0]))[0])


@register("MINUTE", "MINUTO", "date", 1, 1)
def MINUTE(ev: Evaluator, a: list[Arg]) -> Result:
    return float(xl.time_parts(_serial(ev, a[0]))[1])


@register("SECOND", "SEGUNDO", "date", 1, 1)
def SECOND(ev: Evaluator, a: list[Arg]) -> Result:
    return float(xl.time_parts(_serial(ev, a[0]))[2])


def _weekday0(serial: float) -> int:
    """0 = domingo … 6 = sábado, con el calendario de Excel."""
    return (math.floor(serial) + 6) % 7


@register("WEEKDAY", "DIASEM", "date", 1, 2)
def WEEKDAY(ev: Evaluator, a: list[Arg]) -> Result:
    w = _weekday0(_serial(ev, a[0]))
    kind = opt_int(ev, a, 1, 1)
    if kind == 1:
        return float(w + 1)
    if kind == 2:
        return float((w + 6) % 7 + 1)
    if kind == 3:
        return float((w + 6) % 7)
    if 11 <= kind <= 17:  # 11 = lunes es 1 … 17 = domingo es 1
        start = (kind - 10) % 7
        return float((w - start) % 7 + 1)
    raise xl.NUM


@register("WEEKNUM", "NUM.DE.SEMANA", "date", 1, 2)
def WEEKNUM(ev: Evaluator, a: list[Arg]) -> Result:
    serial = _serial(ev, a[0])
    kind = opt_int(ev, a, 1, 1)
    if kind == 21:
        return float(xl.serial_date(serial).isocalendar()[1])
    starts = {1: 0, 2: 1, 11: 1, 12: 2, 13: 3, 14: 4, 15: 5, 16: 6, 17: 0}
    if kind not in starts:
        raise xl.NUM
    y = xl.serial_ymd(serial)[0]
    jan1 = xl.date_serial(date(y, 1, 1))
    offset = (_weekday0(jan1) - starts[kind]) % 7
    return float((math.floor(serial) - jan1 + offset) // 7 + 1)


@register("ISOWEEKNUM", "ISO.NUM.DE.SEMANA", "date", 1, 1)
def ISOWEEKNUM(ev: Evaluator, a: list[Arg]) -> Result:
    return float(xl.serial_date(_serial(ev, a[0])).isocalendar()[1])


def _add_months(serial: float, months: int, end_of_month: bool) -> float:
    d = xl.serial_date(serial)
    total = d.year * 12 + d.month - 1 + months
    y, m = divmod(total, 12)
    m += 1
    if not 1900 <= y <= 9999:
        raise xl.NUM
    last = calendar.monthrange(y, m)[1]
    day = last if end_of_month else min(d.day, last)
    return xl.date_serial(date(y, m, day))


@register("EDATE", "FECHA.MES", "date", 2, 2)
def EDATE(ev: Evaluator, a: list[Arg]) -> Result:
    return _add_months(_serial(ev, a[0]), integer(ev, a[1]), False)


@register("EOMONTH", "FIN.MES", "date", 2, 2)
def EOMONTH(ev: Evaluator, a: list[Arg]) -> Result:
    return _add_months(_serial(ev, a[0]), integer(ev, a[1]), True)


@register("DAYS", "DIAS", "date", 2, 2)
def DAYS(ev: Evaluator, a: list[Arg]) -> Result:
    return float(math.floor(num(ev, a[0])) - math.floor(num(ev, a[1])))


@register("DATEDIF", "SIFECHA", "date", 3, 3)
def DATEDIF(ev: Evaluator, a: list[Arg]) -> Result:
    s, e = _serial(ev, a[0]), _serial(ev, a[1])
    unit = text(ev, a[2]).upper()
    if s > e:
        raise xl.NUM
    d0, d1 = xl.serial_date(s), xl.serial_date(e)
    months = (d1.year - d0.year) * 12 + d1.month - d0.month - (1 if d1.day < d0.day else 0)
    if unit == "D":
        return float(math.floor(e) - math.floor(s))
    if unit == "M":
        return float(months)
    if unit == "Y":
        return float(months // 12)
    if unit == "YM":
        return float(months % 12)
    if unit == "MD":
        prev = d1.replace(day=1) - timedelta(days=1)
        return float(d1.day - d0.day if d1.day >= d0.day else prev.day - d0.day + d1.day)
    if unit == "YD":
        try:
            anchor = d0.replace(year=d1.year)
        except ValueError:
            anchor = date(d1.year, 3, 1)
        if anchor > d1:
            try:
                anchor = d0.replace(year=d1.year - 1)
            except ValueError:
                anchor = date(d1.year - 1, 3, 1)
        return float((d1 - anchor).days)
    raise xl.NUM


def _holidays(ev: Evaluator, a: list[Arg], i: int) -> set[int]:
    if not present(a, i):
        return set()
    out = set()
    for v in area(ev, a[i]).values():
        if isinstance(v, XlError):
            raise v
        if isinstance(v, float):
            out.add(math.floor(v))
    return out


def _workday(serial: int, holidays: set[int]) -> bool:
    return _weekday0(serial) not in (0, 6) and serial not in holidays


@register("NETWORKDAYS", "DIAS.LAB", "date", 2, 3)
def NETWORKDAYS(ev: Evaluator, a: list[Arg]) -> Result:
    s, e = math.floor(num(ev, a[0])), math.floor(num(ev, a[1]))
    holidays = _holidays(ev, a, 2)
    sign = 1
    if s > e:
        s, e, sign = e, s, -1
    if e - s > 400_000:
        raise xl.NUM
    return float(sign * sum(1 for d in range(s, e + 1) if _workday(d, holidays)))


@register("WORKDAY", "DIA.LAB", "date", 2, 3)
def WORKDAY(ev: Evaluator, a: list[Arg]) -> Result:
    d = math.floor(num(ev, a[0]))
    days = integer(ev, a[1])
    holidays = _holidays(ev, a, 2)
    step = 1 if days >= 0 else -1
    remaining = abs(days)
    if remaining > 400_000:
        raise xl.NUM
    while remaining:
        d += step
        if _workday(d, holidays):
            remaining -= 1
    if d < 0:
        raise xl.NUM
    return float(d)


def _parse(ev: Evaluator, arg: Arg) -> float:
    s = text(ev, arg).strip()
    parsed = typed.parse_input(s, decimal=ev.settings.get("decimal", "."), dmy=ev.settings.get("dmy", True))
    nf = parsed.numfmt or ""
    if not parsed.value or parsed.value.get("t") != "n" or not any(k in nf for k in ("yy", "hh", "mm")):
        raise xl.VALUE
    return float(parsed.value["v"])


@register("DATEVALUE", "FECHANUMERO", "date", 1, 1)
def DATEVALUE(ev: Evaluator, a: list[Arg]) -> Result:
    v = _parse(ev, a[0])
    if v < 1:
        raise xl.VALUE
    return float(math.floor(v))


@register("TIMEVALUE", "HORANUMERO", "date", 1, 1)
def TIMEVALUE(ev: Evaluator, a: list[Arg]) -> Result:
    v = _parse(ev, a[0])
    return v - math.floor(v)
