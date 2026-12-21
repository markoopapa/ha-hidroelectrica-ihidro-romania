"""Constants for the Hidroelectrica / iHidro Romania integration."""

from __future__ import annotations

import logging
from homeassistant.const import Platform

DOMAIN = "ihidro_romania"
PLATFORMS = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.BUTTON,
]

# Configuration keys
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_SCAN_INTERVAL = 240  # minutes (4 hours)
MIN_SCAN_INTERVAL = 15       # minutes
MAX_SCAN_INTERVAL = 1440     # minutes (24 hours)
HEAVY_REFRESH_EVERY = 4      # heavy refresh every Nth update cycle

# Service names
SERVICE_SUBMIT_METER_READING = "submit_meter_reading"

# Official iHidro SEW mobile API
API_BASE_URL = "https://hidroelectrica-svc.smartcmobile.com"
PORTAL_URL = "https://ihidro.ro/portal/"

# Auth endpoints
API_PATH_GET_ID = "/API/UserLogin/GetId"
API_PATH_VALIDATE_LOGIN = "/API/UserLogin/ValidateUserLogin"
API_PATH_GET_USER_SETTING = "/API/UserLogin/GetUserSetting"

# Billing & payments endpoints (payments are embedded in GetBillingHistoryList)
API_PATH_GET_BILL = "/Service/Billing/GetBill"
API_PATH_GET_BILL_HISTORY = "/Service/Billing/GetBillingHistoryList"

# Usage endpoints
API_PATH_GET_USAGE_GENERATION = "/Service/Usage/GetUsageGeneration"
API_PATH_GET_MULTI_METER = "/Service/Usage/GetMultiMeter"

# Self meter reading & POD endpoints
API_PATH_GET_WINDOW_DATES = "/Service/SelfMeterReading/GetWindowDates"
API_PATH_GET_PODS = "/Service/SelfMeterReading/GetPods"
API_PATH_GET_PREVIOUS_METER_READ = "/Service/SelfMeterReading/GetPreviousMeterRead"
API_PATH_GET_METER_VALUE = "/Service/SelfMeterReading/GetMeterValue"
API_PATH_SUBMIT_SELF_METER_READ = "/Service/SelfMeterReading/SubmitSelfMeterRead"

# Index history endpoints
API_PATH_GET_METER_COUNTER_SERIES = "/Service/IndexHistory/GetMeterCounterSeries"
API_PATH_GET_METER_READ_HISTORY = "/Service/IndexHistory/GetMeterReadHistory"

# HTTP headers
HEADERS_PRE_AUTH = {
    "SourceType": "0",
    "Content-Type": "application/json",
    "Host": "hidroelectrica-svc.smartcmobile.com",
    "User-Agent": "okhttp/4.9.1",
}

HEADERS_POST_AUTH_BASE = {
    "SourceType": "1",
    "Content-Type": "application/json",
    "Host": "hidroelectrica-svc.smartcmobile.com",
    "User-Agent": "okhttp/4.9.1",
}

ATTRIBUTION = "Date furnizate de Hidroelectrica România (iHidro)"

_LOGGER = logging.getLogger(__package__)
