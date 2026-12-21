"""DataUpdateCoordinator for the Hidroelectrica / iHidro Romania integration."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import IhidroApiClient, IhidroApiError, IhidroAuthError
from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    HEAVY_REFRESH_EVERY,
    _LOGGER,
)
from .helpers import (
    extract_monthly_consumption,
    format_date_ro,
    get_active_counter_series,
    get_bill_history_list,
    get_current_bill_data,
    get_data_dict,
    get_data_list,
    get_meter_index_cascading,
    get_payment_list,
    is_prosumer,
    is_reading_window_open,
    parse_date,
    safe_float,
    sort_by_date_desc,
    split_payments_by_channel,
)


class IhidroDataUpdateCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Coordinate updates across all utility accounts (UANs) for one iHidro login."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        api: IhidroApiClient,
    ) -> None:
        """Initialize the coordinator."""
        self.entry = entry
        self.api = api
        self._refresh_count = 0
        self._force_heavy = False

        minutes = entry.options.get(
            CONF_SCAN_INTERVAL,
            entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        )
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} ({entry.title})",
            update_interval=timedelta(minutes=minutes),
        )

    async def async_force_heavy_refresh(self) -> None:
        """Request a full refresh including historical endpoints."""
        self._force_heavy = True
        await self.async_request_refresh()

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        """Fetch and normalize data for all accounts belonging to the login."""
        try:
            await self.api.ensure_authenticated()
        except IhidroAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except IhidroApiError as err:
            raise UpdateFailed(str(err)) from err

        accounts = self.api.utility_accounts
        if not accounts:
            raise UpdateFailed("No utility accounts found in iHidro account")

        self._refresh_count += 1
        is_heavy = (
            self._force_heavy
            or self._refresh_count == 1
            or (self._refresh_count % HEAVY_REFRESH_EVERY) == 1
        )
        self._force_heavy = False

        previous_data = self.data or {}
        result: dict[str, dict[str, Any]] = {}

        for account in accounts:
            uan = account["UtilityAccountNumber"]
            try:
                result[uan] = await self._fetch_account_data(
                    account=account,
                    prev=previous_data.get(uan, {}),
                    is_heavy=is_heavy,
                )
            except IhidroAuthError as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except IhidroApiError as err:
                _LOGGER.warning("Failed refreshing UAN %s: %s", uan, err)
                if uan in previous_data:
                    result[uan] = previous_data[uan]
                else:
                    raise UpdateFailed(f"Error fetching UAN {uan}: {err}") from err

        return result

    async def _fetch_account_data(
        self,
        account: dict[str, Any],
        prev: dict[str, Any],
        is_heavy: bool,
    ) -> dict[str, Any]:
        """Fetch Phase 1, Phase 2, and optional heavy endpoints for one UAN."""
        uan = account["UtilityAccountNumber"]
        an = account["AccountNumber"]

        # Phase 1: independent endpoints in parallel
        p1_keys = ("current_bill", "meter_window", "pods", "multi_meter")
        p1_results = await asyncio.gather(
            self.api.get_current_bill(uan, an),
            self.api.get_window_dates(uan, an),
            self.api.get_pods(uan, an),
            self.api.get_multi_meter(uan, an),
            return_exceptions=True,
        )
        raw: dict[str, Any] = dict(prev.get("_raw", {}))
        for key, value in zip(p1_keys, p1_results):
            if isinstance(value, IhidroAuthError):
                raise value
            if isinstance(value, Exception):
                _LOGGER.warning("UAN %s %s failed: %s", uan, key, value)
            else:
                raw[key] = value

        # Extract POD / installation identifiers for Phase 2 and heavy endpoints
        installation_number = ""
        pod_value = ""
        customer_number = ""
        pods_list = get_data_list(raw.get("pods"))
        if pods_list:
            first_pod = pods_list[0]
            installation_number = str(
                first_pod.get("installation")
                or first_pod.get("InstallationNumber")
                or ""
            )
            pod_value = str(first_pod.get("pod") or first_pod.get("podValue") or "")
            customer_number = str(first_pod.get("accountID") or "")

        # Phase 2: previous meter read (may return None on HTTP 400 when closed)
        try:
            prev_read = await self.api.get_previous_meter_read(
                uan=uan,
                installation_number=installation_number,
                pod_value=pod_value,
                customer_number=customer_number,
            )
            if prev_read is not None:
                raw["previous_meter_read"] = prev_read
        except IhidroAuthError:
            raise
        except Exception as err:
            _LOGGER.warning("UAN %s previous_meter_read failed: %s", uan, err)

        # Heavy refresh: history & usage
        if is_heavy:
            to_dt = datetime.now()
            from_dt = to_dt.replace(year=to_dt.year - 1)
            from_str = from_dt.strftime("%m/%d/%Y")
            to_str = to_dt.strftime("%m/%d/%Y")

            h_tasks: dict[str, Any] = {
                "bill_history": self.api.get_bill_history(uan, an, from_str, to_str),
                "usage_generation": self.api.get_usage_generation(uan, an),
            }
            if installation_number and pod_value:
                h_tasks["meter_counter_series"] = self.api.get_meter_counter_series(
                    uan, installation_number, pod_value
                )
                h_tasks["meter_read_history"] = self.api.get_meter_read_history(
                    uan, installation_number, pod_value
                )

            h_keys = list(h_tasks.keys())
            h_results = await asyncio.gather(*h_tasks.values(), return_exceptions=True)
            for key, value in zip(h_keys, h_results):
                if isinstance(value, IhidroAuthError):
                    raise value
                if isinstance(value, Exception):
                    _LOGGER.warning("UAN %s %s failed: %s", uan, key, value)
                else:
                    raw[key] = value

        # Normalize data
        bill_data = get_current_bill_data(raw.get("current_bill")) or {}
        bill_amount = round(safe_float(bill_data.get("billamount")), 2)
        balance = round(safe_float(bill_data.get("rembalance")), 2)
        due_date_raw = bill_data.get("duedate")
        due_date_dt = parse_date(due_date_raw)
        due_date_fmt = format_date_ro(due_date_raw)
        invoice_number = str(bill_data.get("invoicenumber") or "")

        if balance > 0:
            balance_status = "Da"
        elif balance < 0:
            balance_status = "Credit"
        else:
            balance_status = "Nu"

        is_overdue = bool(
            balance > 0
            and due_date_dt is not None
            and due_date_dt.date() < datetime.now().date()
        )

        invoices = sort_by_date_desc(
            get_bill_history_list(raw.get("bill_history")), "invoiceDate"
        )[:12]
        all_payments = get_payment_list(raw.get("bill_history"))
        payments, anre_compensations = split_payments_by_channel(all_payments)
        payments = sort_by_date_desc(payments, "paymentDate")
        anre_compensations = sort_by_date_desc(anre_compensations, "paymentDate")
        current_year = datetime.now().year
        payments_total = round(
            sum(safe_float(p.get("amount")) for p in payments), 2
        )
        payments_total_current_year = round(
            sum(
                safe_float(p.get("amount"))
                for p in payments
                if (p_dt := parse_date(p.get("paymentDate")))
                and p_dt.year == current_year
            ),
            2,
        )
        anre_total = round(
            sum(safe_float(p.get("amount")) for p in anre_compensations), 2
        )

        invoice_date_fmt: str | None = None
        if invoices:
            if bill_amount == 0.0:
                bill_amount = round(safe_float(invoices[0].get("amount")), 2)
            if invoices[0].get("exbel"):
                invoice_number = str(invoices[0]["exbel"])
            invoice_date_fmt = format_date_ro(invoices[0].get("invoiceDate"))

        window_info = get_data_dict(raw.get("meter_window")) or {}
        window_open = is_reading_window_open(raw.get("meter_window"))

        prosumer = is_prosumer(raw.get("meter_read_history"))
        active_meter = get_active_counter_series(raw.get("meter_counter_series"))
        active_index, active_source = get_meter_index_cascading(
            raw.get("meter_read_history"),
            raw.get("previous_meter_read"),
            raw.get("meter_counter_series"),
            register="1.8.0",
            active_meter=active_meter,
        )
        prod_index: float | None = None
        prod_source = "none"
        if prosumer:
            prod_index, prod_source = get_meter_index_cascading(
                raw.get("meter_read_history"),
                raw.get("previous_meter_read"),
                raw.get("meter_counter_series"),
                register="1.8.0_P",
                active_meter=active_meter,
            )

        consumption = extract_monthly_consumption(
            raw.get("usage_generation"), raw.get("meter_read_history")
        )

        return {
            "account_info": {
                "uan": uan,
                "account_number": an,
                "customer_name": account.get("CustomerName") or "",
                "address": account.get("Address") or "",
                "pod": pod_value,
                "installation_number": installation_number,
                "customer_number": customer_number,
            },
            "bill": {
                "bill_amount": bill_amount,
                "balance": balance,
                "balance_status": balance_status,
                "due_date": due_date_fmt,
                "due_date_raw": due_date_raw,
                "invoice_number": invoice_number,
                "invoice_date": invoice_date_fmt,
                "is_overdue": is_overdue,
            },
            "invoices": invoices,
            "payments": payments,
            "payments_total": payments_total,
            "payments_total_current_year": payments_total_current_year,
            "anre_compensations": anre_compensations,
            "anre_total": anre_total,
            "window": {
                "is_open": window_open,
                "opening_date": format_date_ro(window_info.get("OpeningDate")),
                "closing_date": format_date_ro(window_info.get("ClosingDate")),
                "next_opening_date": format_date_ro(
                    window_info.get("NextMonthOpeningDate")
                ),
                "next_closing_date": format_date_ro(
                    window_info.get("NextMonthClosingDate")
                ),
            },
            "meter": {
                "active_meter": active_meter or "",
                "active_index": active_index,
                "active_index_source": active_source,
                "produced_index": prod_index,
                "produced_index_source": prod_source,
                "read_history": get_data_list(raw.get("meter_read_history"))[:24],
            },
            "consumption": consumption,
            "is_prosumer": prosumer,
            "raw_previous_meter_read": raw.get("previous_meter_read"),
            "last_update": datetime.now().isoformat(),
            "_raw": raw,
        }

    async def async_submit_reading(
        self, uan: str, reading: float, register: str = "1.8.0"
    ) -> dict[str, Any]:
        """Submit a self-read index for a given UAN and trigger a heavy refresh on success."""
        account_data = (self.data or {}).get(uan)
        if not account_data:
            raise UpdateFailed(f"Unknown utility account: {uan}")

        info = account_data["account_info"]
        meter_number = account_data["meter"].get("active_meter") or ""
        res = await self.api.submit_self_meter_read(
            uan=uan,
            account_number=info["account_number"],
            meter_number=meter_number,
            meter_reading=reading,
            register=register,
            previous_meter_read_data=account_data.get("raw_previous_meter_read"),
        )
        if res.get("success"):
            await self.async_force_heavy_refresh()
        return res
