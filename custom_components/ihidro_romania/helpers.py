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
    """Extract monthly consumption breakdown, latest month, and annual total."""
    preferred_keys = (
        "UsageValue",
        "ActualUsage",
        "TotalUsage",
        "UsageKWh",
        "ActiveUsage",
        "Usage",
        "Consumption",
        "usage",
        "KWH",
        "kwh",
    )
    fallback_substrings = ("kwh", "usage", "cons", "energy")
    excluded_substrings = ("amount", "cost", "bill", "ron", "lei", "price")

    months: list[dict[str, Any]] = []
    tentative_first: dict[str, Any] | None = None
    data = get_data_dict(usage_response)
    if data:
        rows = data.get("objUsageGenerationResultSetTwo")
        if isinstance(rows, list):
            for row in rows:
                if not isinstance(row, dict):
                    continue
                label = (
                    row.get("Month")
                    or row.get("UsageMonth")
                    or row.get("month")
                    or row.get("Label")
                    or row.get("Date")
                )
                raw_val: Any = None
                for key in preferred_keys:
                    if row.get(key) is not None:
                        raw_val = row.get(key)
                        break
                if raw_val is None:
                    for key, val in row.items():
                        key_lower = str(key).lower()
                        if val is None:
                            continue
                        if any(ex in key_lower for ex in excluded_substrings):
                            continue
                        if any(sub in key_lower for sub in fallback_substrings):
                            parsed = safe_float(val, default=-1.0)
                            if parsed >= 0:
                                raw_val = val
                                break
                value = safe_float(raw_val)
                months.append({"label": str(label or ""), "kwh": round(value, 2)})

        tentative = data.get("getTentativeData")
        if isinstance(tentative, list) and tentative and isinstance(tentative[0], dict):
            tentative_first = tentative[0]

    annual_total = round(sum(item["kwh"] for item in months), 2)
    latest_item = None
    for item in reversed(months):
        if item["kwh"] > 0:
            latest_item = item
            break
    if latest_item is None and months:
        latest_item = months[-1]

    latest_val = latest_item["kwh"] if latest_item else None
    latest_label = latest_item["label"] if latest_item else None

    if (latest_val is None or latest_val == 0.0) and isinstance(tentative_first, dict):
        so_far = safe_float(tentative_first.get("SoFar"), default=-1.0)
        if so_far > 0:
            latest_val = round(so_far, 2)
            latest_label = str(tentative_first.get("UsageCycle") or "")

    # Fallback: derive latest consumption delta from 1.8.0 meter_read_history
    if (latest_val is None or latest_val == 0.0) and meter_read_history:
        dated_reads: list[tuple[datetime, float, str]] = []
        for entry in get_data_list(meter_read_history):
            reg = str(entry.get("Registers") or entry.get("Register") or "")
            if reg and reg != "1.8.0":
                continue
            dt = parse_date(entry.get("Date"))
            idx = safe_float(entry.get("Index") or entry.get("MeterReading"))
            if dt is not None and idx > 0:
                dated_reads.append((dt, idx, str(entry.get("Date") or "")))
        dated_reads.sort(key=lambda item: item[0])
        for i in range(len(dated_reads) - 1, 0, -1):
            curr_dt, curr_idx, curr_raw = dated_reads[i]
            prev_dt, prev_idx, _ = dated_reads[i - 1]
            delta = curr_idx - prev_idx
            if delta > 0:
                latest_val = round(delta, 2)
                latest_label = f"{prev_dt.strftime('%d.%m.%Y')} - {curr_dt.strftime('%d.%m.%Y')}"
                break

    return {
        "latest": latest_val,
        "latest_label": latest_label,
        "annual_total": annual_total,
        "months": months,
        "tentative": tentative_first,
    }
