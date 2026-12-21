"""Helper functions for parsing Hidroelectrica / iHidro SEW API responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any


def safe_get(data: Any, *keys: str, default: Any = None) -> Any:
    """Safely traverse nested dicts."""
    current = data
    for key in keys:
        if not isinstance(current, dict):
            return default
        current = current.get(key)
        if current is None:
            return default
    return current


def safe_float(value: Any, default: float = 0.0) -> float:
    """Parse a float from numeric values or localized currency strings."""
    if value is None:
        return default
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        cleaned = value.strip()
        for token in ("RON", "EUR", "LEI", "lei", "ron", "eur", "kWh", "kwh"):
            cleaned = cleaned.replace(token, "")
        cleaned = cleaned.strip()
        if not cleaned:
            return default
        if "," in cleaned and "." in cleaned:
            if cleaned.rfind(",") > cleaned.rfind("."):
                # European format: 1.234,56
                cleaned = cleaned.replace(".", "").replace(",", ".")
            else:
                # US format: 1,234.56
                cleaned = cleaned.replace(",", "")
        elif "," in cleaned:
            cleaned = cleaned.replace(",", ".")
        try:
            return float(cleaned)
        except ValueError:
            return default
    return default


def parse_date(date_str: Any) -> datetime | None:
    """Parse a date string from various SEW API formats."""
    if not date_str or not isinstance(date_str, str):
        return None
    raw = date_str.strip()
    if not raw:
        return None
    for fmt in (
        "%Y%m%d",
        "%d/%m/%Y",
        "%m/%d/%Y",
        "%Y-%m-%d",
        "%d/%m/%Y %H:%M:%S",
        "%m/%d/%Y %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%d %H:%M:%S",
        "%d.%m.%Y",
    ):
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return None


def format_date_ro(date_str: Any) -> str | None:
    """Format a date string into DD.MM.YYYY (or DD.MM.YYYY HH:MM if non-midnight)."""
    if not date_str or not isinstance(date_str, str):
        return None
    dt = parse_date(date_str)
    if dt is None:
        return date_str.strip() or None
    if dt.hour == 0 and dt.minute == 0:
        return dt.strftime("%d.%m.%Y")
    return dt.strftime("%d.%m.%Y %H:%M")


def get_current_bill_data(current_bill: dict[str, Any] | None) -> dict[str, Any] | None:
    """Extract normalized current bill fields from GetBill response."""
    if not isinstance(current_bill, dict):
        return None
    result = current_bill.get("result")
    if not isinstance(result, dict):
        return None
    if not any(
        result.get(k) is not None
        for k in ("billamount", "rembalance", "duedate", "invoicenumber")
    ):
        return None
    return result


def get_bill_history_list(bill_history: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Extract invoice list from GetBillingHistoryList response."""
    bills = safe_get(bill_history, "result", "objBillingHistoryEntity", default=[])
    return bills if isinstance(bills, list) else []


def get_payment_list(bill_history: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Extract payment list embedded in GetBillingHistoryList response."""
    payments = safe_get(
        bill_history, "result", "objBillingPaymentHistoryEntity", default=[]
    )
    return payments if isinstance(payments, list) else []


def split_payments_by_channel(
    payments: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split payment entries into normal payments (Incasari-*) and ANRE compensations (Comp ANRE-*)."""
    regular: list[dict[str, Any]] = []
    anre: list[dict[str, Any]] = []
    for entry in payments:
        if not isinstance(entry, dict):
            continue
        channel = str(entry.get("channel") or "").strip()
        channel_lower = channel.lower()
        if channel_lower.startswith("comp anre") or "anre" in channel_lower:
            anre.append(entry)
        else:
            regular.append(entry)
    return regular, anre


def get_data_list(response: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Extract result.Data when it is a list."""
    data = safe_get(response, "result", "Data", default=None)
    return data if isinstance(data, list) else []


def get_data_dict(response: dict[str, Any] | None) -> dict[str, Any] | None:
    """Extract result.Data when it is a dict."""
    data = safe_get(response, "result", "Data", default=None)
    return data if isinstance(data, dict) else None


def is_reading_window_open(meter_window: dict[str, Any] | None) -> bool:
    """Return True if the self-reading window is currently open."""
    info = get_data_dict(meter_window)
    if not info:
        return False
    flag = info.get("Is_Window_Open")
    if isinstance(flag, bool):
        return flag
    if isinstance(flag, (int, float)):
        return bool(flag)
    if isinstance(flag, str):
        return flag.strip().lower() in ("true", "1", "yes", "da")
    return False


def is_prosumer(meter_read_history: dict[str, Any] | None) -> bool:
    """Detect prosumer account via production register suffix (_P) in read history."""
    for entry in get_data_list(meter_read_history):
        register = str(entry.get("Registers") or entry.get("Register") or "")
        if "_P" in register.upper():
            return True
    return False


def get_active_counter_series(
    meter_counter_series: dict[str, Any] | None,
) -> str | None:
    """Identify the active meter counter series by the latest MrDate."""
    best_meter: str | None = None
    best_date: datetime | None = None
    for entry in get_data_list(meter_counter_series):
        meter_num = entry.get("CounterSeries") or entry.get("MeterNumber")
        mr_date = parse_date(entry.get("MrDate"))
        if not meter_num or mr_date is None:
            continue
        if best_date is None or mr_date > best_date:
            best_date = mr_date
            best_meter = str(meter_num)
    return best_meter


def get_meter_index_cascading(
    meter_read_history: dict[str, Any] | None,
    previous_meter_read: dict[str, Any] | None,
    meter_counter_series: dict[str, Any] | None,
    register: str = "1.8.0",
    active_meter: str | None = None,
) -> tuple[float | None, str]:
    """Resolve the current meter index using 3-tier fallback.

    Order:
    1. GetMeterReadHistory (max Index for active meter + register)
    2. GetPreviousMeterRead (prevMRResult)
    3. GetMeterCounterSeries (max value from comma-separated Index)
    """
    # Tier 1: GetMeterReadHistory
    history_entries = get_data_list(meter_read_history)
    if history_entries:
        max_reading = 0.0
        for entry in history_entries:
            entry_reg = str(entry.get("Registers") or entry.get("Register") or "")
            entry_meter = str(
                entry.get("CounterSeries") or entry.get("MeterNumber") or ""
            )
            if entry_reg != register:
                continue
            if active_meter and entry_meter and entry_meter != str(active_meter):
                continue
            reading = safe_float(entry.get("Index") or entry.get("MeterReading"))
            if reading > max_reading:
                max_reading = reading
        if max_reading > 0:
            return max_reading, "meter_read_history"

    # Tier 2: GetPreviousMeterRead
    prev_entries = get_data_list(previous_meter_read)
    if prev_entries:
        for entry in prev_entries:
            entry_reg = str(entry.get("registerCat") or "")
            if entry_reg and entry_reg != register:
                continue
            entry_meter = str(entry.get("serialNumber") or "")
            if active_meter and entry_meter and entry_meter != str(active_meter):
                continue
            reading = safe_float(
                entry.get("prevMRResult") or entry.get("MeterReading")
            )
            if reading > 0:
                return reading, "previous_meter_read"

    # Tier 3: GetMeterCounterSeries
    series_entries = get_data_list(meter_counter_series)
    if series_entries:
        for entry in series_entries:
            entry_meter = str(
                entry.get("CounterSeries") or entry.get("MeterNumber") or ""
            )
            if active_meter and entry_meter and entry_meter != str(active_meter):
                continue
            raw_index = entry.get("Index")
            if isinstance(raw_index, str) and "," in raw_index:
                values = [
                    safe_float(part.strip())
                    for part in raw_index.split(",")
                    if part.strip()
                ]
                positive = [val for val in values if val > 0]
                if positive:
                    return max(positive), "meter_counter_series"
            else:
                reading = safe_float(
                    raw_index or entry.get("LastIndex") or entry.get("MeterReading")
                )
                if reading > 0:
                    return reading, "meter_counter_series"

    return None, "none"


def sort_by_date_desc(
    items: list[dict[str, Any]], date_key: str
) -> list[dict[str, Any]]:
    """Return a new list sorted newest-first using the given date field."""
    return sorted(
        items,
        key=lambda item: parse_date(item.get(date_key)) or datetime.min,
        reverse=True,
    )


def extract_monthly_consumption(
    usage_response: dict[str, Any] | None,
    meter_read_history: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract genuine monthly electricity consumption in kWh.

    Priority:
    1. Smart-meter current cycle data from ``getTentativeData[0].SoFar``.
    2. Real consumption intervals derived from consecutive ``1.8.0`` readings
       in ``meter_read_history`` (normalized to 30 days when interval is
       outside 20–40 days).

    Note: ``objUsageGenerationResultSetTwo`` is intentionally NOT used because
    the Hidroelectrica SEW API populates ``UsageValue`` with RON invoice
    amounts rather than kWh.
    """
    tentative_first: dict[str, Any] | None = None
    data = get_data_dict(usage_response)
    if data:
        tentative = data.get("getTentativeData")
        if isinstance(tentative, list) and tentative and isinstance(tentative[0], dict):
            tentative_first = tentative[0]

    latest_val: float | None = None
    latest_label: str | None = None
    last_interval_kwh: float | None = None
    last_interval_days: int | None = None
    annual_total = 0.0
    months: list[dict[str, Any]] = []

    # Priority 1: smart-meter SoFar kWh
    if isinstance(tentative_first, dict):
        so_far = safe_float(tentative_first.get("SoFar"), default=-1.0)
        if so_far > 0:
            latest_val = round(so_far, 2)
            latest_label = str(tentative_first.get("UsageCycle") or "")

    # Priority 2: derive intervals from 1.8.0 meter_read_history
    if meter_read_history:
        dated_reads: list[tuple[datetime, float]] = []
        for entry in get_data_list(meter_read_history):
            reg = str(entry.get("Registers") or entry.get("Register") or "")
            if reg and reg != "1.8.0":
                continue
            dt = parse_date(entry.get("Date"))
            idx = safe_float(entry.get("Index") or entry.get("MeterReading"))
            if dt is not None and idx > 0:
                dated_reads.append((dt, idx))
        dated_reads.sort(key=lambda item: item[0])

        intervals: list[tuple[datetime, datetime, float, int]] = []
        for i in range(1, len(dated_reads)):
            prev_dt, prev_idx = dated_reads[i - 1]
            curr_dt, curr_idx = dated_reads[i]
            delta = curr_idx - prev_idx
            days = (curr_dt.date() - prev_dt.date()).days
            if delta > 0 and days > 0:
                intervals.append((prev_dt, curr_dt, delta, days))

        cutoff = datetime.now().date()
        annual_total = round(
            sum(
                delta
                for _, curr_dt, delta, _ in intervals
                if (cutoff - curr_dt.date()).days <= 365
            ),
            2,
        )
        months = [
            {
                "label": f"{prev_dt.strftime('%d.%m.%Y')} - {curr_dt.strftime('%d.%m.%Y')}",
                "kwh": round(delta, 2),
                "days": days,
            }
            for prev_dt, curr_dt, delta, days in intervals
        ]

        if intervals and (latest_val is None or latest_val == 0.0):
            prev_dt, curr_dt, delta, days = intervals[-1]
            last_interval_kwh = round(delta, 2)
            last_interval_days = days
            if 20 <= days <= 40:
                latest_val = round(delta, 2)
            else:
                latest_val = round(delta * 30.0 / days, 2)
            latest_label = f"{prev_dt.strftime('%d.%m.%Y')} - {curr_dt.strftime('%d.%m.%Y')}"

    return {
        "latest": latest_val,
        "latest_label": latest_label,
        "last_interval_kwh": last_interval_kwh,
        "last_interval_days": last_interval_days,
        "annual_total": annual_total,
        "months": months,
        "tentative": tentative_first,
    }
