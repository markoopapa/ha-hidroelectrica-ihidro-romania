"""Async API client for the Hidroelectrica / iHidro SEW mobile service."""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime
from typing import Any

import aiohttp

from .const import (
    API_BASE_URL,
    API_PATH_GET_BILL,
    API_PATH_GET_BILL_HISTORY,
    API_PATH_GET_ID,
    API_PATH_GET_METER_COUNTER_SERIES,
    API_PATH_GET_METER_READ_HISTORY,
    API_PATH_GET_METER_VALUE,
    API_PATH_GET_MULTI_METER,
    API_PATH_GET_PODS,
    API_PATH_GET_PREVIOUS_METER_READ,
    API_PATH_GET_USAGE_GENERATION,
    API_PATH_GET_USER_SETTING,
    API_PATH_GET_WINDOW_DATES,
    API_PATH_SUBMIT_SELF_METER_READ,
    API_PATH_VALIDATE_LOGIN,
    HEADERS_POST_AUTH_BASE,
    HEADERS_PRE_AUTH,
    _LOGGER,
)


class IhidroApiError(Exception):
    """General API error for Hidroelectrica / iHidro."""


class IhidroAuthError(IhidroApiError):
    """Authentication error for Hidroelectrica / iHidro."""


class IhidroApiClient:
    """Async client for the official iHidro SEW REST API."""

    def __init__(
        self,
        username: str,
        password: str,
        session: aiohttp.ClientSession,
    ) -> None:
        """Initialize the API client."""
        self._username = username
        self._password = password
        self._session = session

        self._user_id: str | None = None
        self._session_token: str | None = None
        self._auth_header: dict[str, str] | None = None
        self._utility_accounts: list[dict[str, Any]] = []
        self._auth_lock = asyncio.Lock()

    @property
    def user_id(self) -> str | None:
        """Return the authenticated UserID."""
        return self._user_id

    @property
    def utility_accounts(self) -> list[dict[str, Any]]:
        """Return normalized utility accounts (UAN/POD entries)."""
        return list(self._utility_accounts)

    def _build_basic_header(
        self, base_headers: dict[str, str], user: str, secret: str
    ) -> dict[str, str]:
        """Build a Basic Authorization header dict."""
        encoded = base64.b64encode(f"{user}:{secret}".encode()).decode()
        return {**base_headers, "Authorization": f"Basic {encoded}"}

    async def authenticate(self, force: bool = False) -> bool:
        """Authenticate via GetId -> ValidateUserLogin -> GetUserSetting.

        Serialized with an asyncio lock so concurrent refreshes do not stampede.
        """
        async with self._auth_lock:
            if force:
                self._session_token = None
                self._auth_header = None

            if self._session_token and self._auth_header and self._utility_accounts:
                return True

            # Step 1: Obtain initial key and tokenId
            id_resp = await self._post_request(
                API_PATH_GET_ID,
                payload={},
                headers=HEADERS_PRE_AUTH,
                description="GetId",
            )
            id_data = (id_resp.get("result") or {}).get("Data") or {}
            key = id_data.get("key")
            token_id = id_data.get("tokenId")
            if not key or not token_id:
                raise IhidroAuthError("GetId response missing key or tokenId")

            # Step 2: Validate user credentials
            now_str = datetime.now().strftime("%m/%d/%Y %H:%M:%S")
            login_headers = self._build_basic_header(HEADERS_PRE_AUTH, key, token_id)
            login_payload = {
                "deviceType": "HomeAssistant",
                "OperatingSystem": "Linux",
                "UpdatedDate": now_str,
                "Deviceid": "",
                "SessionCode": "",
                "LanguageCode": "RO",
                "password": self._password,
                "UserId": self._username,
                "TFADeviceid": "",
                "OSVersion": 14,
                "TimeOffSet": "120",
                "LUpdHideShow": now_str,
                "Browser": "HomeAssistant",
            }
            login_resp = await self._post_request(
                API_PATH_VALIDATE_LOGIN,
                payload=login_payload,
                headers=login_headers,
                description="ValidateUserLogin",
            )
            table = ((login_resp.get("result") or {}).get("Data") or {}).get("Table")
            if not isinstance(table, list) or not table:
                msg = (login_resp.get("result") or {}).get("Message") or "Invalid credentials"
                raise IhidroAuthError(f"ValidateUserLogin failed: {msg}")

            first_row = table[0]
            user_id = first_row.get("UserID")
            session_token = first_row.get("SessionToken")
            if not user_id or not session_token:
                raise IhidroAuthError("ValidateUserLogin missing UserID or SessionToken")

            self._user_id = str(user_id)
            self._session_token = str(session_token)
            self._auth_header = self._build_basic_header(
                HEADERS_POST_AUTH_BASE, self._user_id, self._session_token
            )

            # Step 3: Load utility accounts with explicit headers (avoid lock re-entry)
            await self._fetch_utility_accounts(headers=self._auth_header)
            _LOGGER.debug(
                "Authenticated iHidro user %s (%d account(s))",
                self._user_id,
                len(self._utility_accounts),
            )
            return True

    async def ensure_authenticated(self) -> None:
        """Authenticate only when no active session token is loaded."""
        if not self._session_token or not self._auth_header:
            await self.authenticate()
        elif not self._utility_accounts:
            await self._fetch_utility_accounts()

    async def _fetch_utility_accounts(
        self, headers: dict[str, str] | None = None
    ) -> list[dict[str, Any]]:
        """Fetch and normalize user utility accounts from GetUserSetting."""
        resp = await self._post_request(
            API_PATH_GET_USER_SETTING,
            payload={"UserID": self._user_id},
            headers=headers,
            description="GetUserSetting",
        )
        data = (resp.get("result") or {}).get("Data") or {}
        combined: list[dict[str, Any]] = []
        for table_name in ("Table1", "Table2"):
            rows = data.get(table_name)
            if isinstance(rows, list):
                for row in rows:
                    if isinstance(row, dict) and row not in combined:
                        combined.append(row)

        normalized: list[dict[str, Any]] = []
        seen_uans: set[str] = set()
        for acc in combined:
            uan = acc.get("UtilityAccountNumber")
            if not uan:
                continue
            uan_str = str(uan)
            if uan_str in seen_uans:
                continue
            seen_uans.add(uan_str)
            normalized.append(
                {
                    "AccountNumber": str(acc.get("AccountNumber") or ""),
                    "UtilityAccountNumber": uan_str,
                    "Address": acc.get("Address") or "",
                    "IsDefaultAccount": acc.get("IsDefaultAccount"),
                    "CustomerName": acc.get("CustomerName") or "",
                }
            )
        self._utility_accounts = normalized
        return normalized

    async def _post_request(
        self,
        path: str,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
        description: str = "API request",
    ) -> dict[str, Any]:
        """Execute a POST request with automatic 401 re-auth when using session headers."""
        url = f"{API_BASE_URL}{path}"
        req_headers = headers if headers is not None else self._auth_header
        if req_headers is None:
            raise IhidroAuthError("Missing authentication header; call authenticate() first")

        timeout = aiohttp.ClientTimeout(total=30)
        try:
            async with self._session.post(
                url, json=payload, headers=req_headers, timeout=timeout
            ) as resp:
                if resp.status == 401 and headers is None:
                    _LOGGER.warning("HTTP 401 on %s; re-authenticating once", description)
                    await self.authenticate(force=True)
                    async with self._session.post(
                        url, json=payload, headers=self._auth_header, timeout=timeout
                    ) as retry_resp:
                        if retry_resp.status == 401:
                            raise IhidroAuthError(f"Unauthorized after re-login on {description}")
                        if retry_resp.status != 200:
                            body = await retry_resp.text()
                            raise IhidroApiError(
                                f"{description} failed (HTTP {retry_resp.status}): {body[:300]}"
                            )
                        return await retry_resp.json(content_type=None)

                if resp.status == 401:
                    raise IhidroAuthError(f"Unauthorized on {description}")
                if resp.status != 200:
                    body = await resp.text()
                    raise IhidroApiError(
                        f"{description} failed (HTTP {resp.status}): {body[:300]}"
                    )
                return await resp.json(content_type=None)
        except aiohttp.ClientError as err:
            raise IhidroApiError(f"Connection error on {description}: {err}") from err

    # =========================================================================
    # Billing & Payments
    # =========================================================================

    async def get_current_bill(self, uan: str, account_number: str) -> dict[str, Any]:
        """Fetch current bill details for a utility account."""
        return await self._post_request(
            API_PATH_GET_BILL,
            payload={
                "LanguageCode": "RO",
                "UserID": self._user_id,
                "IsBillPDF": "0",
                "UtilityAccountNumber": uan,
                "AccountNumber": account_number,
            },
            description="GetBill",
        )

    async def get_bill_history(
        self, uan: str, account_number: str, from_date: str, to_date: str
    ) -> dict[str, Any]:
        """Fetch invoice and payment history (dates in MM/DD/YYYY)."""
        return await self._post_request(
            API_PATH_GET_BILL_HISTORY,
            payload={
                "LanguageCode": "RO",
                "UserID": self._user_id,
                "UtilityAccountNumber": uan,
                "AccountNumber": account_number,
                "FromDate": from_date,
                "ToDate": to_date,
                "IsCSR": False,
                "Mode": "M",
            },
            description="GetBillingHistoryList",
        )

    # =========================================================================
    # Usage & Meter details
    # =========================================================================

    async def get_usage_generation(
        self,
        uan: str,
        account_number: str,
        usage_or_generation: bool = False,
        mode: str = "M",
    ) -> dict[str, Any]:
        """Fetch monthly usage or generation data."""
        return await self._post_request(
            API_PATH_GET_USAGE_GENERATION,
            payload={
                "date": "",
                "IsCSR": False,
                "IsUSD": False,
                "Mode": mode,
                "HourlyType": "H",
                "UsageType": "e",
                "UsageOrGeneration": usage_or_generation,
                "GroupId": 0,
                "LanguageCode": "RO",
                "Type": "M" if mode == "M" else "D",
                "MeterNumber": "",
                "IsEnterpriseUser": False,
                "SeasonType": 0,
                "DateFromDaily": "",
                "IsNetUsage": False,
                "TimeOffset": "120",
                "UserType": "Residential",
                "DateToDaily": "",
                "UtilityId": 0,
                "IsLastTendays": False,
                "UserID": self._user_id,
                "UtilityAccountNumber": uan,
                "AccountNumber": account_number,
            },
            description="GetUsageGeneration",
        )

    async def get_multi_meter(self, uan: str, account_number: str) -> dict[str, Any]:
        """Fetch meter details for a utility account."""
        return await self._post_request(
            API_PATH_GET_MULTI_METER,
            payload={
                "MeterType": "E",
                "UserID": self._user_id,
                "UtilityAccountNumber": uan,
                "AccountNumber": account_number,
            },
            description="GetMultiMeter",
        )

    # =========================================================================
    # Self Meter Reading & Index History
    # =========================================================================

    async def get_window_dates(self, uan: str, account_number: str) -> dict[str, Any]:
        """Fetch the self-reading window open/close dates."""
        return await self._post_request(
            API_PATH_GET_WINDOW_DATES,
            payload={
                "MeterType": "E",
                "UserID": self._user_id,
                "UtilityAccountNumber": uan,
                "AccountNumber": account_number,
            },
            description="GetWindowDates",
        )

    async def get_pods(self, uan: str, account_number: str) -> dict[str, Any]:
        """Fetch POD / installation metadata."""
        return await self._post_request(
            API_PATH_GET_PODS,
            payload={
                "MeterType": "E",
                "UserID": self._user_id,
                "UtilityAccountNumber": uan,
                "AccountNumber": account_number,
            },
            description="GetPods",
        )

    async def get_previous_meter_read(
        self,
        uan: str,
        installation_number: str = "",
        pod_value: str = "",
        customer_number: str = "",
    ) -> dict[str, Any] | None:
        """Fetch previous meter reading. Returns None on HTTP 400 (window closed)."""
        try:
            return await self._post_request(
                API_PATH_GET_PREVIOUS_METER_READ,
                payload={
                    "UtilityAccountNumber": uan,
                    "InstallationNumber": installation_number,
                    "podValue": pod_value,
                    "LanguageCode": "RO",
                    "UserID": self._user_id,
                    "BasicValue": "",
                    "CustomerNumber": customer_number,
                    "Distributor": "",
                },
                description="GetPreviousMeterRead",
            )
        except IhidroApiError as err:
            if "HTTP 400" in str(err):
                _LOGGER.debug(
                    "GetPreviousMeterRead returned HTTP 400 for %s (window closed)", uan
                )
                return None
            raise

    async def get_meter_counter_series(
        self, uan: str, installation_number: str, pod_value: str
    ) -> dict[str, Any]:
        """Fetch meter counter series."""
        return await self._post_request(
            API_PATH_GET_METER_COUNTER_SERIES,
            payload={
                "utilityAccountNumber": uan,
                "InstallationNumber": installation_number,
                "podValue": pod_value,
                "LanguageCode": "RO",
            },
            description="GetMeterCounterSeries",
        )

    async def get_meter_read_history(
        self,
        uan: str,
        installation_number: str,
        pod_value: str,
        serial_numbers: list[str] | None = None,
    ) -> dict[str, Any]:
        """Fetch historical meter readings."""
        return await self._post_request(
            API_PATH_GET_METER_READ_HISTORY,
            payload={
                "utilityAccountNumber": uan,
                "podValue": pod_value,
                "LanguageCode": "RO",
                "InstallationNumber": installation_number,
                "SerialNumber": serial_numbers or [],
            },
            description="GetMeterReadHistory",
        )

    async def get_meter_value(
        self,
        uan: str,
        account_number: str,
        meter_number: str,
        meter_reading: float,
        register: str = "1.8.0",
    ) -> dict[str, Any]:
        """Pre-validate a meter reading value before submission."""
        return await self._post_request(
            API_PATH_GET_METER_VALUE,
            payload={
                "MeterType": "E",
                "UserID": self._user_id,
                "UtilityAccountNumber": uan,
                "AccountNumber": account_number,
                "MeterNumber": meter_number,
                "MeterReading": str(meter_reading),
                "Register": register,
                "LanguageCode": "RO",
            },
            description="GetMeterValue",
        )

    async def submit_self_meter_read(
        self,
        uan: str,
        account_number: str,
        meter_number: str,
        meter_reading: float,
        register: str = "1.8.0",
        reading_date: str | None = None,
        previous_meter_read_data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Submit a self-read meter index to iHidro."""
        if reading_date is None:
            reading_date = datetime.now().strftime("%m/%d/%Y")

        read_entity: dict[str, Any] = {
            "MeterNumber": meter_number,
            "MeterReading": str(meter_reading),
            "Register": register,
            "ReadingDate": reading_date,
            "MeterType": "E",
        }

        if isinstance(previous_meter_read_data, dict):
            prev_data = (previous_meter_read_data.get("result") or {}).get("Data")
            prev_row: dict[str, Any] | None = None
            if isinstance(prev_data, dict):
                prev_table = prev_data.get("Table")
                if isinstance(prev_table, list) and prev_table:
                    prev_row = prev_table[0]
            elif isinstance(prev_data, list) and prev_data:
                prev_row = prev_data[0]
            if isinstance(prev_row, dict):
                for key in (
                    "Installation",
                    "Division",
                    "DeviceLoc",
                    "Device",
                    "ContractAccount",
                    "Contract",
                ):
                    if key in prev_row and prev_row[key] is not None:
                        read_entity[key] = prev_row[key]

        resp = await self._post_request(
            API_PATH_SUBMIT_SELF_METER_READ,
            payload={
                "UserID": self._user_id,
                "UtilityAccountNumber": uan,
                "AccountNumber": account_number,
                "LanguageCode": "RO",
                "UsageSelfMeterReadEntity": [read_entity],
            },
            description="SubmitSelfMeterRead",
        )
        result = resp.get("result") or {}
        status = str(result.get("Status") or "")
        return {
            "success": status.lower() == "success",
            "message": result.get("Message")
            or ("Index trimis cu succes" if status.lower() == "success" else "Unknown error"),
            "data": resp,
        }
