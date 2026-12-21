# Hidroelectrica / iHidro Romania — Home Assistant Integration

Integrare Home Assistant gratuită, open-source (licență MIT), pentru monitorizarea conturilor **Hidroelectrica România** prin platforma oficială **iHidro** (`hidroelectrica-svc.smartcmobile.com`).

Ingyenes, nyílt forráskódú (MIT licenc) Home Assistant integráció a **Hidroelectrica România / iHidro** fiókok figyeléséhez és óraállás-beküldéséhez.

Free, open-source (MIT-licensed) Home Assistant custom integration for **Hidroelectrica Romania / iHidro** accounts, built following the same structure as `termoficare_oradea`.

## Funcționalități / Funkciók / Features

- **Autentificare & refresh automat** (API oficial iHidro SEW: `GetId` → `ValidateUserLogin` → `GetUserSetting`), cu re-autentificare automată la HTTP 401.
- **Suport multi-contract (UAN / POD)** — câte un dispozitiv separat în Home Assistant pentru fiecare loc de consum.
- **Senzori per contract (`sensor`)**:
  - `Sold curent` (`RON`, `MONETARY`) — soldul de plată / status (`Da`, `Nu`, `Credit`), scadență, număr factură, număr plăți.
  - `Ultima factură` (`RON`, `MONETARY`) — valoarea ultimei facturi + istoricul pe ultimele 12 luni.
  - `Data scadenței` — data scadenței formatată `DD.MM.YYYY`.
  - `Index energie activă` (`kWh`, `ENERGY`, `TOTAL_INCREASING`) — indexul activ `1.8.0` cu fallback în cascadă (`GetMeterReadHistory` → `GetPreviousMeterRead` → `GetMeterCounterSeries`).
  - `Consum ultima lună` (`kWh`, `ENERGY`) — consumul lunar și defalcarea pe 12 luni.
  - `Citire permisă` (`Da` / `Nu`) — fereastra de autocitire și datele de deschidere/închidere.
  - `Date contract` — UAN, număr cont, nume client, adresă, POD, instalație, serie contor activă, status prosumator.
  - *(Doar prosumator)* `Index energie produsă` (`kWh`, `1.8.0_P`) și `Compensări ANRE` (`RON`).
- **Senzori binari (`binary_sensor`)**:
  - `Factură restantă` (`problem`) — activ dacă există sold neachitat după data scadenței.
  - `Fereastră autocitire deschisă` (`running`) — activ când fereastra de autocitire este deschisă.
- **Transmitere index (pentru non-prosumatori)**:
  - `Index de trimis` (`number`, `kWh`) — valoarea pregătită pentru trimitere.
  - `Trimite index` (`button`) — trimite indexul către iHidro (`SubmitSelfMeterRead`).
  - `Actualizează date` (`button`) — forțează reîmprospătarea completă (heavy refresh).
- **Serviciu Home Assistant**: `ihidro_romania.submit_meter_reading`
  - `reading` *(obligatoriu)*: valoarea indexului (`kWh`).
  - `uan` *(opțional)*: numărul contului de utilitate (dacă lipsește, se folosește primul cont).
  - `register` *(opțional, implicit `"1.8.0"`)*: registrul contorului.

## Instalare / Telepítés / Installation

### HACS (recomandat)
1. Deschide **HACS → Integrations → ⋮ → Custom repositories**.
2. Adaugă URL-ul repository-ului tău (`https://github.com/markoopapa/ha-hidroelectrica-ihidro-romania`) cu categoria **Integration**.
3. Instalează **Hidroelectrica / iHidro Romania** și repornește Home Assistant.
4. Adaugă integrarea din **Settings → Devices & Services → Add Integration → Hidroelectrica / iHidro Romania**.

### Manual
Copiază folderul `custom_components/ihidro_romania` în `/config/custom_components/ihidro_romania` și repornește Home Assistant.

## Exemplu automatizare trimitere index

```yaml
action: ihidro_romania.submit_meter_reading
data:
  uan: "8001258689"
  reading: "{{ states('sensor.oraallas_kwh') | int }}"
  register: "1.8.0"
```

## Instrument de testare locală (CLI)

Poți testa datele de conectare direct în afara Home Assistant:

```bash
python tools/probe_ihidro.py <email_sau_utilizator> <parola>
```

## Licență

MIT License — Copyright (c) 2026 markoopapa.
