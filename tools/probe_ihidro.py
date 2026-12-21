"""Local development probe for Hidroelectrica / iHidro Romania API client.

Runs custom_components/ihidro_romania/api.py directly outside Home Assistant
to verify credentials and inspect live account, bill, window, and meter data.

Usage:
    python tools/probe_ihidro.py <email_sau_utilizator> <parola>
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
import types
from datetime import datetime

import aiohttp

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PKG_DIR = os.path.join(ROOT, "custom_components", "ihidro_romania")


def load_modules():
    """Load const, helpers, and api without importing Home Assistant."""
    ha_const = types.ModuleType("homeassistant.const")
    ha_const.Platform = types.SimpleNamespace(
        SENSOR="sensor",
        BINARY_SENSOR="binary_sensor",
        NUMBER="number",
        BUTTON="button",
    )
    sys.modules["homeassistant.const"] = ha_const

    pkg_mod = types.ModuleType("ihidro_romania")
    pkg_mod.__path__ = [PKG_DIR]
    sys.modules["ihidro_romania"] = pkg_mod

    loaded = {}
    for name in ("const", "helpers", "api"):
        spec = importlib.util.spec_from_file_location(
            f"ihidro_romania.{name}", os.path.join(PKG_DIR, f"{name}.py")
        )
        mod = importlib.util.module_from_spec(spec)
        sys.modules[f"ihidro_romania.{name}"] = mod
        spec.loader.exec_module(mod)
        loaded[name] = mod
    return loaded["api"], loaded["helpers"]


async def main() -> None:
    if len(sys.argv) < 3:
        print("\nUtilizare:")
        print("  python tools/probe_ihidro.py <email_sau_utilizator> <parola>\n")
        return

    username = sys.argv[1]
    password = sys.argv[2]

    api_mod, helpers_mod = load_modules()
    client_cls = api_mod.IhidroApiClient

    print(f"\n[1/3] Conectare la API-ul iHidro ca '{username}'...")
    async with aiohttp.ClientSession() as session:
        client = client_cls(username, password, session)
        try:
            await client.authenticate()
        except Exception as err:
            print(f"\nEroare autentificare: {err}")
            return

        accounts = client.utility_accounts
        print(f"[2/3] Autentificare reușită! UserID={client.user_id}, conturi={len(accounts)}")
        if not accounts:
            print("Nu există conturi de utilități asociate.")
            return

        print("[3/3] Preluare date pentru fiecare cont...\n")
        to_dt = datetime.now()
        from_dt = to_dt.replace(year=to_dt.year - 1)
        from_str = from_dt.strftime("%m/%d/%Y")
        to_str = to_dt.strftime("%m/%d/%Y")

        for acc in accounts:
            uan = acc["UtilityAccountNumber"]
            an = acc["AccountNumber"]
            print("=" * 60)
            print(f"UAN: {uan}  |  AccountNumber: {an}")
            print(f"Client: {acc.get('CustomerName')}  |  Adresă: {acc.get('Address')}")

            bill_resp = await client.get_current_bill(uan, an)
            bill = helpers_mod.get_current_bill_data(bill_resp) or {}
            print(f"Ultima factură: {bill.get('billamount')} RON (nr: {bill.get('invoicenumber')})")
            print(f"Sold curent:    {bill.get('rembalance')} RON  |  Scadență: {helpers_mod.format_date_ro(bill.get('duedate'))}")

            win_resp = await client.get_window_dates(uan, an)
            win = helpers_mod.get_data_dict(win_resp) or {}
            is_open = helpers_mod.is_reading_window_open(win_resp)
            print(
                f"Fereastră citire: {'DESCHISĂ' if is_open else 'ÎNCHISĂ'} "
                f"({helpers_mod.format_date_ro(win.get('OpeningDate'))} - {helpers_mod.format_date_ro(win.get('ClosingDate'))})"
            )

            pods_resp = await client.get_pods(uan, an)
            pods = helpers_mod.get_data_list(pods_resp)
            inst = ""
            pod_val = ""
            cust = ""
            if pods:
                inst = str(pods[0].get("installation") or pods[0].get("InstallationNumber") or "")
                pod_val = str(pods[0].get("pod") or pods[0].get("podValue") or "")
                cust = str(pods[0].get("accountID") or "")
            print(f"POD: {pod_val}  |  Instalație: {inst}")

            prev_read = await client.get_previous_meter_read(uan, inst, pod_val, cust)
            series = None
            hist = None
            if inst and pod_val:
                series = await client.get_meter_counter_series(uan, inst, pod_val)
                hist = await client.get_meter_read_history(uan, inst, pod_val)

            active_meter = helpers_mod.get_active_counter_series(series)
            idx, src = helpers_mod.get_meter_index_cascading(
                hist, prev_read, series, register="1.8.0", active_meter=active_meter
            )
            prosumer = helpers_mod.is_prosumer(hist)
            print(f"Contor activ: {active_meter}  |  Prosumator: {'DA' if prosumer else 'NU'}")
            print(f"Index 1.8.0:  {idx} kWh (sursă: {src})")
            if prosumer:
                p_idx, p_src = helpers_mod.get_meter_index_cascading(
                    hist, prev_read, series, register="1.8.0_P", active_meter=active_meter
                )
                print(f"Index 1.8.0_P: {p_idx} kWh (sursă: {p_src})")

            bh = await client.get_bill_history(uan, an, from_str, to_str)
            invoices = helpers_mod.get_bill_history_list(bh)
            payments, anre = helpers_mod.split_payments_by_channel(
                helpers_mod.get_payment_list(bh)
            )
            print(f"Istoric 12 luni: {len(invoices)} facturi, {len(payments)} plăți, {len(anre)} compensări ANRE")

            usage = await client.get_usage_generation(uan, an)
            cons = helpers_mod.extract_monthly_consumption(usage)
            print(f"Consum recent: {cons.get('latest')} kWh ({cons.get('latest_label')}) | Total anual: {cons.get('annual_total')} kWh")
        print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
