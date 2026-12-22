# Hidroelectrica / iHidro România — Integrare Home Assistant

<p align="center">
  <img src="brand/icon@2x.png" width="140" height="140" alt="Hidroelectrica / iHidro Romania Icon"><br>
  <img src="brand/logo.png" width="280" alt="Hidroelectrica / iHidro Romania Logo">
</p>

Integrare Home Assistant gratuită, open-source (licență MIT), pentru monitorizarea conturilor **Hidroelectrica România** prin platforma oficială **iHidro** (`hidroelectrica-svc.smartcmobile.com`).

## Funcționalități

- **Autentificare și actualizare automată** prin API-ul oficial iHidro (`GetId` → `ValidateUserLogin` → `GetUserSetting`), cu re-autentificare automată la HTTP 401.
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

## Instalare

### HACS (recomandat)
1. Deschide **HACS → Integrări → ⋮ → Repozitorii personalizate**.
2. Adaugă URL-ul repository-ului (`https://github.com/markoopapa/ha-hidroelectrica-ihidro-romania`) cu categoria **Integrare**.
3. Descarcă **Hidroelectrica / iHidro Romania** și repornește Home Assistant.
4. Adaugă integrarea din **Setări → Dispozitive și servicii → Adaugă integrare → Hidroelectrica / iHidro Romania**.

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

---

## ☕ Susținere / Donații

Dacă această integrare vă este utilă și doriți să susțineți mentenanța și dezvoltarea viitoare a proiectului, puteți oferi o cafea dezvoltatorului:

<p align="center">
  <a href="https://buymeacoffee.com/markoopapa" target="_blank">
    <img src="https://img.buymeacoffee.com/button-api/?text=Buy me a coffee&emoji=☕&slug=markoopapa&button_colour=FFDD00&font_colour=000000&font_family=Cookie&outline_colour=000000&coffee_colour=ffffff" alt="Buy Me A Coffee" />
  </a>
</p>

- ☕ **Buy Me a Coffee**: [buymeacoffee.com/markoopapa](https://buymeacoffee.com/markoopapa)
- 💳 **Revolut**: [revolut.me/szekelckwa](https://revolut.me/szekelckwa) (`@szekelckwa`)

Dacă vă este de ajutor proiectul, lăsați o steluță ⭐ pe [GitHub](https://github.com/markoopapa/ha-hidroelectrica-ihidro-romania) — ajută comunitatea să descopere mai ușor integrarea!

## Licență

MIT License — Copyright (c) 2026 markoopapa.
