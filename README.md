# Škoda Public API for Home Assistant

Custom integration for [Home Assistant](https://www.home-assistant.io/) based on the official **MyŠkoda Public API**.

> **Status:** beta. In daily use on the vehicle below; other vehicles are untested. Please report problems with the [bug report form](https://github.com/tiefflieger666/skoda_api_ha/issues/new/choose).

> **Tested vehicle:** Developed and tested on **Škoda Elroq, software version 5.6.4**. Other vehicles and software versions may work but are untested.

> This is an unofficial integration. Škoda and the Škoda logo (used as the integration icon) are trademarks of ŠKODA AUTO a.s.

## Quick start
1. **Install:** HACS (Marketplace) → ⋮ → *Custom repositories* → add `https://github.com/tiefflieger666/skoda_api_ha` (type *Integration*) → download **Škoda Public API** → restart Home Assistant. Or copy `custom_components/skoda_api_ha` to `/config/custom_components/` ([details](#installation)).
2. **Get an API key:** MyŠkoda app → **Profile → Smart home** → create a key for your vehicle and copy it (it is shown only once). Škoda Connect must be active.
3. **Add the vehicle:** Settings → Devices & services → **Add integration** → *Škoda API* → enter the API key and the VIN.
4. **Optional, own charger (wallbox):** if Home Assistant has a sensor with the current power of your home charger (W or kW), select it as **Charger power sensor (optional)**, either when adding the vehicle or later under Settings → Devices & services → Škoda API → **Configure**. It confirms start and stop of charging within about 20 seconds and without extra API requests. If your charger's standby or charging power is unusual, adjust **Charger power: charging from / idle up to** (defaults 500 W and 10 W) in the same form; without it the next regular update confirms them ([details](#best-practice-charging-at-home)).
5. **Done.** The vehicle updates every 5 minutes (12 per hour) and 17 of the 50 requests per hour stay reserved for commands. Change this under **Configure** if needed ([options](#options)).

> **⚠️ Only 50 API requests per hour per vehicle**, shared with every other app or integration using the same vehicle. Do not run a second Škoda integration for the same car.

## Contents
[Features](#features) · [Supported vehicles](#supported-vehicles) · [Requirements](#requirements) · [Installation](#installation) · [Configuration](#configuration) · [Entities](#entities) · [API quota and polling](#api-quota-and-polling) · [Commands](#commands) · [Action: update charging profile](#action-update-charging-profile) · [Parking alert](#parking-alert) · [Examples](#examples) · [Languages](#languages) · [Limitations](#limitations) · [Troubleshooting](#troubleshooting) · [Removal](#removal) · [Security](#security) · [License](#license)

## Features
- **Vehicle data:** battery, range, fuel level and AdBlue range (combustion and hybrid vehicles), odometer, charging (state, power, rate, time, limit, profile), climate, doors, windows, locks, lights, parking position (map) and a picture of the vehicle. See [Entities](#entities).
- **Controls:** start and stop charging, air conditioning with target temperature, auxiliary heating (with the S-PIN, untested), active ventilation (untested), charge mode, charge limit, reduced or maximum charging current, the charging profile of the current location and of every saved charging profile (reduced current, target and minimum charge, cable unlock, preferred charging times), and an [action](#action-update-charging-profile) that changes several profile settings (also departure timers) in one request, with a [blueprint](#blueprint-change-a-charging-profile-with-safeguards). Only the operations your vehicle supports are created.
- **Parking alert:** a notification (optionally critical) when the vehicle is parked but not locked or with open windows, with the zone and address. See [Parking alert](#parking-alert).
- **Quota aware:** the API allows 50 requests per hour per vehicle (20 until December 2026). The integration reads the quota from the `RateLimit-Limit` header, plans every request from the quota headers, keeps a reserve for commands and always leaves one request unused, except for stopping charging (see [API quota and polling](#api-quota-and-polling)). A restart of Home Assistant uses no request.
- **Reliable commands:** each command is sent exactly once and shown as *pending* (hourglass icon) until a later update confirms it. Start and stop of charging can also be confirmed by your own charger power sensor, without any extra request.
- **Key management:** reauthentication, key change before expiry without an extra request, a sensor with the expiry date of the key and a repair warning 7 days before the key expires.
- **Home Assistant standards:** UI setup only (config flow), diagnostics download without personal data, repair messages, English and German translations.

### Built-in Škoda integration
Home Assistant 2026.11 includes a built-in [Škoda](https://www.home-assistant.io/integrations/skoda/) integration on the same public API. Since 2026.12 it also has controls: start and stop charging, charge limit, air conditioning and active ventilation. It updates at a fixed interval of 5 minutes. This integration adds the charging profiles, an adjustable update rate with quota planning and a reserve for commands, command confirmation (also with your own charger power sensor), the parking alert and the key expiry warning. **Do not use both for the same vehicle:** they share the same 50 requests per hour.

## Supported vehicles
Vehicles that are available in the MyŠkoda app with an active **Škoda Connect** service. **Available sensors depend on the vehicle's model, powertrain, equipment, and the validity of Škoda Connect licenses.** The integration creates only the entities for data the API reports for your vehicle, and only the controls for operations it lists for your vehicle. When a Škoda Connect service expires, the related values are no longer reported (renew the service in the Škoda Connect Shop).

Developed and tested on the Škoda Elroq (electric). Fuel level, total range and AdBlue range are read from the API data of a Škoda Karoq (diesel). Other models, including plug-in hybrid vehicles, are untested. Reports with the diagnostics download are welcome.

## Requirements
- Home Assistant **2026.10** or newer.
- **Škoda Connect** active in the MyŠkoda app, with the vehicle added to your account.
- A **MyŠkoda Public API key** (`X-API-Key`), created in the MyŠkoda app under **Profile → Smart home**, one per vehicle. The app shows the key only once, so copy it right away. The key expires; the integration shows the expiry date (*API key expires*) and lets you replace it (see [Replacing the API key](#replacing-the-api-key)). API documentation: <https://public.api.connect.skoda-auto.cz/docs>.
- The **VIN** of the vehicle (17 characters).

## Installation
### HACS / Marketplace
1. Open HACS (Marketplace) → ⋮ → **Custom repositories**, add `https://github.com/tiefflieger666/skoda_api_ha` with the type **Integration**.
2. Search for **Škoda Public API** and download it.
3. Restart Home Assistant.
4. Continue with [Configuration](#configuration).

### Manual
1. Download the latest release (or **Code → Download ZIP**) from GitHub.
2. Copy the folder `custom_components/skoda_api_ha` into `/config/custom_components/` of your Home Assistant (for example with the Samba share, File editor or Studio Code Server add-on). The result is `/config/custom_components/skoda_api_ha/manifest.json`.
3. Restart Home Assistant.
4. Continue with [Configuration](#configuration).

To update manually, replace the folder and restart Home Assistant. Your settings and entities stay.

## Configuration
Settings → Devices & services → Add integration → **Škoda API**.

| Field | Description |
|---|---|
| API key | The key (`X-API-Key`) from the MyŠkoda app (Profile → Smart home). |
| VIN | Vehicle identification number (17 characters). |
| Device name | What the device name is based on: **vehicle name** (default), **license plate** or **VIN**. The license plate and the VIN are private data. |
| S-PIN (optional) | Only for commands the Škoda API protects with the S-PIN. Leave it empty if you do not need it; see [S-PIN](#s-pin). |
| Charger power sensor (optional) | Only if you have one: a Home Assistant sensor with the current power of your own charger (wallbox) in W. It confirms the start and stop of charging faster and without extra requests. Leave it empty if you have no such sensor; everything works without it, and commands are then confirmed by the Škoda API (next regular update). |

Checking the key uses one request from the hourly API quota of the vehicle.

**More vehicles:** add the integration again for each vehicle, with that vehicle's own API key and VIN. Every vehicle is its own entry with its own device, options and API quota.

### Options
| Option | Default | Description |
|---|---|---|
| Device name | vehicle name | Can be changed at any time. Only the display names change; existing `entity_id`s stay as they were created, and `unique_id`s are always based on the VIN. Saving the options does not use any API request. |
| Regular updates per hour | 12 | 0 up to the hourly quota reported by the API (50). With 12 (every 5 minutes), 17 requests per hour stay in reserve for commands and manual refreshes. 0: no regular updates (only the Refresh button and commands; a restart makes no request). **From 49 per hour there is no quota left for commands** (a repair warning says so). |
| Confirmation request after a command | off | Off: the next regular update (or the charger power sensor, if set) confirms the command, with no extra request. On: one extra request 15 seconds after a command. It is skipped if the reserve would run out; then the next regular update (or the charger power sensor, if set) confirms the command. |
| Charger power sensor | empty | Optional. Can be added, changed or removed at any time. |
| Charger power: charging from (W) | 500 | Only with a charger power sensor. A start of charging is confirmed when the charger delivers at least this power for 20 seconds. Choose a value your charger reliably exceeds while charging. |
| Charger power: idle up to (W) | 10 | Only with a charger power sensor. A stop of charging is confirmed when the power stays at or below this value for 20 seconds. Choose a value above your charger's standby power; it must be lower than the charging threshold. |
| API key expiry warning | on | A repair message 7 days before the API key expires (see [API key expiry warning](#api-key-expiry-warning)). |
| S-PIN | empty | Optional. Can be added, changed or removed (clear the field) at any time, see [S-PIN](#s-pin). |
| Parking alert | off | Section with the recipients, the delay (5 min), windows check, critical notification and safe zones. See [Parking alert](#parking-alert). |

### S-PIN
The **S-PIN** is the 4-digit security PIN (digits 0–9) of your MyŠkoda account. You set it in the **MyŠkoda app** on your phone, which asks for it before sensitive functions such as locking. It is not the API key and not the PIN of the car.

Since API version 1.3.0, the Škoda API marks each operation of your vehicle with `requiresSpin`. Such a command must carry the S-PIN. **Today only starting the auxiliary heating needs it** (`startAuxiliaryHeating`, vehicles with auxiliary heating); charging, charging current, air conditioning, charge mode, charge limit and the charging profile do not. Škoda may protect more operations later; the integration then sends the S-PIN with them too. The **Auxiliary heating** switch (vehicles with an auxiliary heater only) uses it to start the heater; stopping needs no S-PIN.

- **Where:** enter it as **S-PIN (optional)** when adding the vehicle, or later under Settings → Devices & services → Škoda API → **Configure**. To remove it, clear the field and save. Changing it uses no API request and is not checked against the API; a wrong S-PIN shows up only when a protected command is rejected.
- **When it is sent:** only with commands whose operation the last update marks with `requiresSpin`, and only inside that request (HTTPS). Other commands never carry it.
- **Without an S-PIN** a protected command is not sent; Home Assistant shows *This command needs the S-PIN*.
- **How it is stored:** like the API key, in the configuration of the integration in Home Assistant (`.storage`, not encrypted, as for every Home Assistant integration). It is never written to the log, to the pending command state or to the diagnostics download. Protect your Home Assistant backups like any other secrets.
- **Wrong S-PIN:** the API does not document an error for a wrong S-PIN. When a command that carried the S-PIN is rejected, the message asks you to check it. The MyŠkoda app may block the S-PIN after several wrong attempts, so check it in the app before you try again.

### Best practice: charging at home
The integration does not copy your charger power sensor into the Škoda device: it is your wallbox's entity, and a copy would only duplicate it. For automations (for example a charging log) create your own binary sensor with the built-in **Threshold** helper instead:

1. Settings → Devices & services → Helpers → Create helper → **Threshold**.
2. Entity: your charger power sensor. Upper limit: a value you choose (for example the same value as *Charger power: charging from*). Name, for example, *External charging home*.
3. The helper is on while the charger delivers more than the limit. Use it in your automations; it reacts faster than the vehicle data from the API (a few minutes delay).

For confirming commands, select the **power sensor** itself (not the binary sensor) as the optional *Charger power sensor*.

### Replacing the API key
- **Reconfigure** (before the key expires): Settings → Devices & services → Škoda API → ⋮ → Reconfigure. Enter the new key. It is saved as a candidate and tried on the **next regular update**, so the change uses no extra request. It replaces the current key only if it answers for the same vehicle and is valid longer than the current key (`X-API-Key-Expires-At`). Otherwise the current key stays in use and a repair message (Settings → System → Repairs) says why. Until then nothing changes; the data keeps coming with the current key.
- **Reauthentication** starts automatically when the API rejects the key (HTTP 401/403). A 403 `operation-not-authorized` to a command means the vehicle refused it for the key's user; it is shown as a rejected command and does not ask for a new key.

### API key expiry warning
Every API response tells when the key expires (`X-API-Key-Expires-At`). The integration keeps this date and warns you before the key stops working:

- **7 days before the expiry** a repair message *Škoda API key expires soon* appears under Settings → System → Repairs (one per vehicle). It names the vehicle and the expiry date and says how to replace the key.
- **At the expiry** it becomes the error *Škoda API key expired*.
- It is checked on every start or reload of the integration (also after a Home Assistant restart), whenever a response brings a new expiry date, and by a timer at the start of the warning and at the expiry. The check uses **no API request**, so it also works with 0 regular updates or with the *API access* switch off.
- The message **cannot be dismissed**. It disappears by itself as soon as a key that is valid longer is in use (after [Reconfigure](#replacing-the-api-key) on the next regular update, or after reauthentication).
- Turn it off under Settings → Devices & services → Škoda API → Configure → *API key expiry warning* (default: on).

For your own notifications (for example a push message to your phone) use the *API key expires* sensor (Diagnostic, timestamp, enabled by default), for example with a template trigger:

```yaml
triggers:
  - trigger: template
    value_template: >
      {{ states('sensor.elroq_api_key_expires') not in ['unknown', 'unavailable']
         and as_datetime(states('sensor.elroq_api_key_expires')) - now() < timedelta(days=14) }}
actions:
  - action: notify.mobile_app_my_phone
    data:
      message: "The Škoda API key expires on {{ states('sensor.elroq_api_key_expires') | as_timestamp | timestamp_custom('%Y-%m-%d') }}."
```

## Entities
One device per vehicle. Entity names are made of the device name and the entity name, for example "Elroq Battery" or "Elroq Charging state". The `unique_id` of every entity is `<VIN>_<entity key>` and never changes; changing the device name later only changes the display names, the `entity_id`s stay as they were created.

Entities are created only for the parts of the API answer the vehicle supports. A value the API leaves out (or reports as `UNKNOWN`) is shown as *unknown*, never as 0 or off. If an update fails, the entities become *unavailable* until the next successful update.

### Sensors
<details>
<summary>All sensors (table)</summary>

| Entity | Key | API field | Notes |
|---|---|---|---|
| Battery | `battery_level` | `charging.status.battery.stateOfChargeInPercent` | % |
| Range | `range` | `charging.status.battery.remainingCruisingRangeInMeters` | shown in km |
| Fuel level | `fuel_level` | `fuelStatus.primaryEngineRange.currentFuelLevelInPercent` (or `secondaryEngineRange`, whichever burns fuel) | %; only for vehicles with a combustion engine |
| Total range | `total_range` | `fuelStatus.totalRangeInKm` | km; only for vehicles with a combustion engine (for a hybrid: fuel and battery together) |
| AdBlue range | `adblue_range` | `fuelStatus.adBlueRange` | km; only for diesel vehicles that report it |
| Odometer | `odometer` | `odometer.mileageInKm` | km |
| Charging state | `charging_state` | `charging.status.state` | Connect cable, Charging, Conserving, Ready for charging, Discharging, Charging interrupted, Charging error. Attribute `error_reason`: `charging.status.chargingErrorReason` in lower case (for example `no_grid_voltage`), only with Charging error |
| Charge type | `charge_type` | `charging.status.chargeType` | AC, DC, Off |
| Charging power | `charging_power` | `charging.status.chargePowerInKw` | kW |
| Charging rate | `charging_rate` | `charging.status.chargingRateInKilometersPerHour` | km/h |
| Remaining charging time | `remaining_charging_time` | `charging.status.remainingTimeToFullyChargedInMinutes` | min |
| Fully charged at | `fully_charged_at` | `charging.status.fullyChargedAt` | timestamp |
| Battery care limit | `battery_care_limit` | `charging.settings.batteryCareModeTargetValueInPercent` | % |
| Maximum charging current | `max_charge_current` | `charging.settings.maxChargeCurrentAcAmpere` | A |
| Climate state | `climate_state` | `airConditioning.state` | Off, Cooling, Heating, Auxiliary heating, Ventilation, Completed |
| Auxiliary heating state | `aux_heating_state` | `auxiliaryHeating.state` | Off, Preheating, Auxiliary heating, Ventilation; only for vehicles with an auxiliary heater |
| Auxiliary heating ends at | `aux_heating_ends_at` | `auxiliaryHeating.carCapturedTimestamp` + `durationInSeconds` | timestamp, only while the heater runs (empty when off); as exact as the last update. Only for vehicles with an auxiliary heater |
| Climate target reached at | `climate_target_reached_at` | `airConditioning.estimatedReachOfTargetTemperatureAt` | timestamp |
| Charging profile | `charging_profile` | `chargingProfiles.currentVehiclePositionProfile.name` | profile at the current location |
| Next charging time | `next_charging_time` | `chargingProfiles.currentVehiclePositionProfile.nextChargingTime` | HH:mm, vehicle time |
| Parking address | `parking_address` | `parkingPosition.formattedAddress` | **disabled by default** (private data) |
| … captured at (7×) | `status_captured_at`, `odometer_captured_at`, `fuel_captured_at`, `parking_position_captured_at`, `climate_captured_at`, `charging_captured_at`, `charging_profiles_captured_at` | `carCapturedTimestamp` of each part | diagnostic, **disabled by default** |

</details>

### Binary sensors
<details>
<summary>All binary sensors (table)</summary>

| Entity | Key | API field | On means |
|---|---|---|---|
| Charging cable | `plug_connected` | `charging.status.plugConnectionState` | connected |
| Charging cable lock | `plug_lock` | `charging.status.plugLockState` | unlocked |
| Battery care mode | `battery_care_mode` | `charging.settings.chargingCareMode` | activated |
| In saved location | `in_saved_location` | `charging.isVehicleInSavedLocation` | at a saved charging location |
| Vehicle lock | `locked` | `status.overall.locked` | unlocked |
| Door lock | `doors_locked` | `status.overall.doorsLocked` | unlocked (also when a door or the trunk is open) |
| Doors | `doors` | `status.overall.doors` | open |
| Windows | `windows` | `status.overall.windows` | open (side windows) |
| Sunroof | `sunroof` | `status.detail.sunroof` | open |
| Trunk | `trunk` | `status.detail.trunk` | open |
| Bonnet | `bonnet` | `status.detail.bonnet` | open |
| Lights | `lights` | `status.overall.lights` | on |
| In motion | `in_motion` | `parkingPosition.state` | driving |
| Parked, not secured | `parked_unsecured` | `parkingPosition.state`, `status` | parked and not locked, a door, the boot or the bonnet open, or (if checked) windows or sunroof open; attribute `reasons`. *Unknown* when only the lock status is unknown. See [Parking alert](#parking-alert). |
| Window heating front / rear | `window_heating_front`, `window_heating_rear` | `airConditioning.windowHeating` | on |
| Climate at unlock | `climate_at_unlock` | `airConditioning.airConditioningAtUnlock` | enabled |
| Climate without external power | `climate_without_external_power` | `airConditioning.airConditioningWithoutExternalPower` | enabled |

</details>

### Parking position
`device_tracker` with the key `parking_position`. The API sends a position only while the vehicle is parked, so the tracker keeps the last parking position while driving (also across a restart) and moves when the vehicle parks again.

### Vehicle image
`image` with the key `vehicle_image`: the picture of the vehicle from `renderUrl`. The URL comes with every regular update, so it costs **no extra request** to the Škoda API; Home Assistant loads the picture from that URL (without the API key) when it is shown, and again only when the URL changes. Created only if the API sends a picture (or reports it as temporarily unavailable).

### Controls
<details>
<summary>All controls and how they behave</summary>

| Entity | Key | Command | Notes |
|---|---|---|---|
| Charging | `charging` | `startCharging`, `stopCharging` | switch: on = start, off = stop; **unavailable while the cable is unplugged** |
| Start charging, Stop charging | `start_charging`, `stop_charging` | `startCharging`, `stopCharging` | **disabled by default**, see below; buttons: *Start* only with the cable plugged in and not charging, *Stop* only while charging (or while a charging command waits) |
| Refresh | `refresh` | one `GET` | see below |
| Climate | `climate` | `startAirConditioning`, `stopAirConditioning` | off or heat/cool, 15.5–30 °C in steps of 0.5 |
| Auxiliary heating | `aux_heating` | `startAuxiliaryHeating`, `stopAuxiliaryHeating` | only for vehicles with an auxiliary heater. On = start with the vehicle's own temperature, mode and duration (attributes `target_temperature`, `start_mode`, `duration_s`); **start needs the [S-PIN](#s-pin)**. Off = stop. **Untested** (no test vehicle with an auxiliary heater) |
| Active ventilation | `active_ventilation` | `startActiveVentilation`, `stopActiveVentilation` | only for vehicles that support it. On while the vehicle reports ventilation or preheating; attribute `duration_s`: how long it runs once started (set by the vehicle). No S-PIN. **Untested** (no test vehicle with active ventilation) |
| Charge mode | `charge_mode` | `setChargeMode` | only the modes the vehicle offers |
| Charge limit | `charge_limit` | `setChargingLimit` | 50–100 % in steps of 10 |
| Profile target charge, Profile minimum charge | `profile_target_soc`, `profile_min_soc` | `updateChargingProfile` | 50–100 % and 0–50 %, steps of 10 |
| Reduced charging current | `reduced_charging_current` | `setChargingCurrent` | **vehicle** setting (`charging.settings.maxChargeCurrentAc`, used when charging starts): on = reduced, off = maximum. Only for vehicles that accept `chargingCurrent` (MAXIMUM/REDUCED), such as the Elroq; vehicles with a limit in amperes get no switch yet |
| Profile reduced current | `reduced_current` | `updateChargingProfile` | setting of the **location profile**: on = reduced, off = maximum. Named *Reduced current* before 0.13.0; existing entity IDs stay |
| Unlock cable when charged | `auto_unlock_plug` | `updateChargingProfile` | |
| Charging time 1–4 | `charging_time_1` … `charging_time_4` | `updateChargingProfile` | preferred charging time on/off |
| Charging time 1–4 from / to | `charging_time_1_start` … `charging_time_4_end` | `updateChargingProfile` | start and end of the preferred charging time; a new start keeps the end and vice versa. Named *from* / *to* so they are listed in order on the device page. |
| *‹Profile›* target charge, minimum charge, reduced current, unlock cable when charged, charging time 1–4 (from / to) | `profile_<id>_…` (unique ID) | `updateChargingProfile` | the same settings for **every saved charging profile**, named after the profile (for example *Home target charge*). See [Saved charging profiles](#saved-charging-profiles). |

Controls are created only for the operations the vehicle lists.

**Charging switch or buttons:** the **Charging** switch is the main control: it shows whether the vehicle charges and starts or stops it. The **Start charging** and **Stop charging** buttons send the same commands, so they are **disabled by default** to keep the device page clean. Enable them if you prefer buttons (for example on a dashboard or in a script that should only ever start): Settings → Devices & services → Škoda API → device → *+N entities not shown* → select the button → ⚙ → **Enabled**. Installations from before version 0.10.0 keep the buttons enabled; disable them the same way if you do not need them. Profile controls act on the charging profile of the **current location** of the vehicle; a preferred time the profile does not have is *unknown*.

<a id="saved-charging-profiles"></a>**Saved charging profiles:** in addition, every charging profile saved in the vehicle (a charging location of the MyŠkoda app) gets its own controls, named after the profile, so you can change a profile while the vehicle is somewhere else. Target charge, minimum charge, reduced current and unlock cable are enabled; the preferred charging times of a saved profile (switch, from, to) are **disabled by default** and only created for the times the profile has. They cost no extra request: the values come with every regular update, and a change is one request (the whole profile, only that setting changed), like the location controls.
- A **new profile** gets its controls after the first update that reports it (no reload).
- A **deleted profile**: its controls are unavailable after the first update that no longer reports it and are removed after the second. An update without the profile list, or with an empty one, removes nothing: the Škoda API sometimes sends an empty list although the profiles still exist. The controls are unavailable until the list is back. If you really delete **all** profiles, the unavailable controls stay; reload the integration and delete them in Home Assistant. A new profile with the same ID gets fresh controls.
- The names are taken when the controls are created. After renaming a profile in the app, reload the integration to update them.
- Only vehicles that list `updateChargingProfile` get these controls.

- **Pending commands:** a sent command is shown with an **hourglass icon** (`mdi:timer-sand`) on the control and in the `pending` attribute (for example `on`, `off`, `start`, `stop`, `90`, or the new temperature) until it is confirmed, rejected or times out. On the charging buttons only the pressed button shows the hourglass.
  - **Climate:** the thermostat dialog of Home Assistant does not show the entity icon, so the hourglass is not visible there. Instead, `hvac_action` always comes from the last update, while `hvac_mode` shows the **requested** mode during a pending start or stop (and during a pending temperature change). This is the split Home Assistant intends: the mode is what you want, the action (heating, cooling, off) is what the vehicle does. If the next update does not confirm the command, the mode falls back to the vehicle's state.
  - The **Charging** switch also shows the requested state at once, with the hourglass, and falls back the same way.
  - All other controls (settings) keep the value of the last update until it is confirmed; only the hourglass shows the change.
- **Climate temperature**: the API has no command that only sets the temperature; it travels with the start of the air conditioning.
  - **While it is off, a new temperature is only kept** (no request, no confirmation) and is sent with the next start. The same applies while its state is unknown or a stop is waiting. Setting the temperature together with mode *heat/cool* keeps it and starts the air conditioning (one request).
  - **While it runs**, a new temperature is sent at once with a start command (one request from the quota), after a confirmation.
  - The confirmation: Home Assistant cannot show a confirmation dialog for an entity action, so the first change while it runs answers with a message that names the cost and the quota left (requests left until the reset and how many of them are free for commands). **Set the same temperature again within 60 seconds to send it.** If the quota does not allow a command, the message says so at once and nothing is sent (*No quota – use the official Škoda app*). An automation that changes the temperature while the air conditioning runs must call the action twice.
  - A new temperature is confirmed when an update shows it running with that temperature. Without a value set in Home Assistant the vehicle's last value is sent; without either the field is left out. The kept value survives a restart. Attributes: `vehicle_target_temperature`, `ha_target_temperature` and `temperature_sync` (`in_sync`, `pending_next_start`, `sent_awaiting_vehicle`, `vehicle_differs`, `unknown`). After a stop the Elroq reports its own stored value again, so a difference while the air conditioning is off is expected.
- **Refresh** makes one update now. It is only sent if it does not use the last request in reserve (golden reserve) and not while the API asks to wait (HTTP 429); otherwise it is refused with a message. A successful refresh counts as a regular update: the next regular update follows one full interval later and the reserve for commands stays whole (see [API quota and polling](#api-quota-and-polling)). It stays usable when the other entities are unavailable.
- **Clear pending commands** (`clear_pending`, button in Configuration): forgets every command waiting for confirmation and removes the hourglasses. It sends no request and is always usable. Use it only if a command clearly will not be confirmed; normally the next update decides.

</details>

### When a control is unavailable (grey)
A control is greyed out (*unavailable*) when it cannot be used. The values are those of the last update; a value the API did not report (*unknown*) never blocks a control, the command checks decide instead.

| Control | Usable when |
|---|---|
| All controls (except below) | The last update succeeded and the **API access** switch is on. |
| **Charging** switch | In addition: the charging cable is plugged in. |
| **Start charging** button | In addition: the cable is plugged in and the vehicle is not charging. |
| **Stop charging** button | In addition: the vehicle is charging, or a charging command is waiting for confirmation (so a start sent by mistake can be stopped at once). |
| **Refresh** | The **API access** switch is on (also after a failed update). |
| **Clear pending commands**, **API access** | Always. |

Some limits make a control refuse a command with a message instead of greying it out:
- **One command per group** while the previous one waits (hourglass): charging, air conditioning, auxiliary heating, active ventilation, charge mode, charge limit, charging current, charging profile. Only *stop* may follow a pending *start*.
- **Quota:** not enough requests left until the reset (golden reserve), or the API asks to wait (HTTP 429).
- **Repetition:** the same command within 25 seconds.

### Diagnostics of the integration
<details>
<summary>Diagnostic sensors and the diagnostics download</summary>

Sensors of the category *Diagnostic*. They stay available when the API fails (that is when they help most) and use no request. Only **Quota remaining**, **Quota reset** (when the quota is refilled) and **API key expires** are enabled by default; enable the others on the device page if needed.

| Entity | Key | Notes |
|---|---|---|
| Quota limit, Quota remaining, Quota reset | `quota_limit`, `quota_remaining`, `quota_reset` | from the `RateLimit-*` headers of the last answer |
| Quota reserve | `quota_reserve` | requests kept for commands and refreshes in this window |
| Regular updates left | `regular_updates_left` | regular updates the quota still allows before the reset |
| Update interval, Effective update interval | `update_interval`, `effective_interval` | chosen and actual time between regular updates (s); unknown without regular updates |
| Next update, Last update | `next_update`, `last_update` | timestamps |
| API errors | `api_errors` | parts of the answer the API reported as unavailable; attribute `types` |
| API key expires | `api_key_expires` | `X-API-Key-Expires-At` |
| API key change | `api_key_change` | *None* or *New key waiting* (reconfigure until the next regular update) |
| Last … command (8×) | `last_command_charging`, `last_command_climate`, `last_command_aux_heating`, `last_command_active_ventilation`, `last_command_charge_mode`, `last_command_charge_limit`, `last_command_charging_current`, `last_command_profile` | Accepted, Confirmed, Not confirmed, Rejected, Uncertain; attributes `command`, `at`, `detail` |

**Download diagnostics** (Settings → Devices & services → Škoda API → ⋮ → Download diagnostics) contains the options, the quota plan, the command state, the operations of the vehicle (with their vehicle-dependent parameters and whether they need the S-PIN) and the last API answer. The API key, the new key, the S-PIN, the VIN, the license plate, the vehicle name, the GPS position, the address, the render URL and the charger sensor are removed.

</details>

### Not available in the API
Lock and unlock, wake-up, seat heating, climate timers, service intervals, outside temperature and the software version are not part of the MyŠkoda Public API.

## API quota and polling
> **⚠️ The Škoda API allows only 50 requests per hour per vehicle (VIN). This quota is shared by every app, script or integration that uses the API for the same vehicle with any key. Requests made elsewhere (another Home Assistant, a script, a second integration) use the same 50 requests and leave fewer for this integration, which then updates less often and may refuse commands.**

<details>
<summary>How requests are planned (details)</summary>

- One regular update is exactly one request (`GET /api/v1/vehicles/{vin}`). By default there are 12 regular updates per hour (every 5 minutes); you can choose **0 up to the quota** in the options (0 to 50; the maximum follows the `RateLimit-Limit` header).
  - **0:** no regular updates. The data changes only with the Refresh button (one request each) and a restart makes no request.
  - **49 or 50:** the regular updates use (almost) the whole quota. Nothing is left for commands and manual refreshes, so they are refused (stop charging only if a request is left). A repair warning (Settings → System → Repairs) says so while this is set.
- A reserve of `max(8, limit / 3)` requests (17 with a limit of 50) is kept for commands and manual refreshes, but never more than the regular updates leave free (`50 − updates per hour`, so 5 with 45 per hour and 0 with 50).
- After every response the next update is planned again from the `RateLimit-Remaining` and `RateLimit-Reset` headers. If another client used part of the quota, the integration automatically waits longer so that the reserve stays untouched.
- After HTTP 429 no request is sent until `Retry-After` has passed (or the quota resets).
- An HTTP 429 with the problem type `vehicle-not-accepting-requests` comes from the vehicle, not from the quota: the vehicle limits how often it takes requests, or its battery is low. The command is shown as rejected (`Last ... command` sensor, detail `vehicle-not-accepting-requests`) and you can try again later. It does not start the quota wait; the request still counts against the quota.
- **Refresh and confirmation request restart the schedule:** a successful manual refresh or confirmation request brings the same data as a regular update, so it counts as one. The next regular update follows one full interval after it (for example, with 12 per hour: regular update at :00, refresh at :03, next regular update at :08 instead of :05), and the request is not taken from the reserve. Over the hour this saves the regular update that the refresh replaced. With 0 regular updates per hour a refresh is taken from the reserve.
- **Golden reserve:** a manual refresh (and later a command or a confirmation request) is only sent if enough requests remain for every regular update until the quota resets **plus one** unused request. Otherwise it is skipped without a request.
- Two regular updates are always at least 61 seconds apart; a command waits at least 5 seconds after the previous request.
- **Restart:** the last response, the time of the last request and the quota headers are stored in Home Assistant (`.storage/skoda_api_ha.<entry_id>`, without the API key). A restart of Home Assistant or a reload of the integration shows the stored data and waits for the next planned update; it does not use an extra request.
- **Adding a vehicle:** the request that checks the key is also the first update. Its answer is stored, so the setup right after adding the vehicle makes no request of its own (one request in total).
- **Reauthentication:** the new key is checked with one request. That request counts in the quota and its answer is stored, so the reload after a successful key change does not make another request. A failed check counts as one request from the reserve.
- **Reconfiguration (key change before expiry):** no extra request; the next regular update tries the new key.

</details>

### API access switch
The switch **API access** (device page, Configuration) stops **all** requests of this integration for the vehicle: no regular update, no refresh, no command, no confirmation request, also after a restart. The sensors keep the last data; the buttons, switches, numbers, selects, times and the climate become unavailable (grey). Switching it on again makes no request by itself: the next regular update follows the quota plan. Switching uses no request. Use it, for example, to leave the whole quota to another app for a while.

## Commands
<details>
<summary>Command rules (details)</summary>

Commands are sent from the control entities below. The rules for all of them:

| Command | API operation | Request |
|---|---|---|
| Start / stop charging | `startCharging`, `stopCharging` | `POST /charging/start`, `/charging/stop` |
| Start / stop air conditioning | `startAirConditioning`, `stopAirConditioning` | `POST /air-conditioning/start`, `/air-conditioning/stop` |
| Start / stop auxiliary heating | `startAuxiliaryHeating`, `stopAuxiliaryHeating` | `POST /auxiliary-heating/start` with `{"spin": "…"}` when the API asks for it, `/auxiliary-heating/stop` |
| Start / stop active ventilation | `startActiveVentilation`, `stopActiveVentilation` | `POST /active-ventilation/start`, `/active-ventilation/stop` |
| Charge mode | `setChargeMode` | `PUT /charging/mode` (only modes the vehicle lists) |
| Charge limit | `setChargingLimit` | `PUT /charging/limit` (50–100 % in steps of 10) |
| Charging current of the vehicle | `setChargingCurrent` | `PUT /charging/current` with `chargingCurrent` `MAXIMUM` or `REDUCED` (the field the vehicle lists in `vehicleDependentParameters`) |
| Charging profile of the current location or of a saved profile (charging current, target and minimum charge, automatic cable unlock, preferred charging times 1–4) | `updateChargingProfile` | `PUT /charging-profiles/{id}` with the whole profile, one setting changed (the action: several settings) |

- A command is sent only if the last update lists its operation (`operations`).
- **Exactly one request** per command, never repeated automatically. HTTP 202 means *accepted*, not *executed*: the command is **pending** until an update shows the result (*confirmed*), or shows the opposite or nothing after 30 minutes (*not confirmed*; with fewer updates per hour: two intervals plus 2 minutes). Charging and air conditioning are decided only by data the car captured after the command.
- The same command is sent at most once every 25 seconds, and only one command at a time.
- **No command hangs in pending:** the requested state in any update confirms a command (also data from before the command: then the vehicle was there already, for example *stop* while not charging); the opposite state decides *not confirmed* as soon as the car reports data captured after the command; charging with the cable unplugged confirms a stop and rejects a start; after 30 minutes (or two intervals plus 2 minutes) without a decision the command is *not confirmed*. The **Clear pending commands** button (no request) forgets all pending commands at once; the next update shows the real state.
- **One command per group until it is confirmed:** while a command waits for confirmation (hourglass), no new command of the same group (charging, air conditioning, auxiliary heating, active ventilation, charge mode, charge limit, charging current, charging profile) is sent. **Exception:** a stop may follow a pending start (or a pending temperature change) at once, so a start sent by mistake can be stopped.
- Settings changes (mode, limit, profile) are built from the last update. They need an update that is recent (15 minutes, or one interval plus 5 minutes) and newer than the previous accepted change of the same setting group, so an old answer never undoes a newer change.
- **Golden reserve:** a command is sent only if enough requests remain afterwards for every regular update until the quota resets plus one. The refusal names the requests left and the reset time. **Exception: stop charging** may use that last request; the regular updates until the reset stay covered.
- No clear answer (network error, timeout, HTTP 5xx): the command may have been executed, so it is not repeated. The next update shows the result.
- **Confirmation** without extra requests: the next regular update, or (start/stop charging) the optional **charger power sensor**: start is confirmed when the charger was idle (≤ 10 W) and then delivers ≥ 500 W for 20 seconds; stop when it was charging (≥ 500 W) and then stays ≤ 10 W for 20 seconds. Both thresholds are defaults and can be changed in the [options](#options). The sensor may report in W, kW or MW. In any other case (sensor unavailable, already charging at start) the Škoda API decides.
- **Confirmation request after a command** (option, off by default): one extra update 15 seconds after the command. When the car is awake, the new state is usually in the API by then, so the command is confirmed right away instead of at the next regular update. A sleeping car first wakes up and reports only after about a minute; then the extra update still shows the old state, the command stays pending and the next regular update decides. Like a manual refresh, the extra update counts as the regular update while regular updates run (the next one follows one interval later), so it does not use the command reserve. It is skipped if the command is already confirmed or the golden reserve would break.
- The pending commands survive a restart of Home Assistant.

</details>

## Action: update charging profile
`skoda_api_ha.update_charging_profile` changes **several settings of one charging profile with one request**. A control changes one setting per request, and the next change of the same profile waits until an update shows the previous one; the action does it all at once. It is built from the last update (the whole profile, only the given fields changed), costs **one request** and follows the same rules as the controls: recent data, no other profile change pending, golden reserve. Every changed control shows the hourglass until the next update confirms all changes together.

Pick any control of the profile as the target: a control of a saved profile (for example *Home target charge*) or of the current location (*Profile target charge*). Name only what should change:

```yaml
action: skoda_api_ha.update_charging_profile
target:
  entity_id: number.my_car_home_target_charge
data:
  target_soc: 80            # 50–100, steps of 10
  min_soc: 20               # 0–50, steps of 10
  reduced_current: true     # true: reduced, false: maximum
  unlock_cable: true
  preferred_charging_times: # number 1–4, as in the profile
    - number: 1
      enabled: true
      start: "22:00"
      end: "06:00"
  timers:                   # departure times, number as in the profile
    - number: 1
      enabled: true
      time: "07:30"
      days: [monday, tuesday, wednesday, thursday, friday]   # weekly
    - number: 2
      one_off_day: saturday                                   # once
```

- A preferred time or timer the profile does not have is refused (the action cannot add new ones; create them in the MyŠkoda app).
- **Departure timers are untested on a vehicle**; the fields follow the API specification 1.3.0 (`timers`: `time`, `type` `RECURRING` with `recurringOn` or `ONE_OFF` with `oneOffDay`). Reports are welcome.

### Blueprint: change a charging profile with safeguards
[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Ftiefflieger666%2Fskoda_api_ha%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fskoda_api_ha%2Fupdate_charging_profile.yaml)

**Škoda charging profile – change with safeguards** calls the action when your trigger fires and your conditions hold (time of day, season, tariff). Pick the profile, the fields to change (the rest stays), the sensor *Quota remaining* and a pause. It sends only while at least 6 requests are left (adjustable), no profile change waits for confirmation and the profile is reported; after a change it ignores new triggers for the pause (30 minutes by default). The collapsed sections *Preferred charging times* (times 1–4: on/off, from, to) and *Departure timers* (timers 1–3: on/off, time, weekdays) work the same way: whatever you leave empty or at *Do not change* stays as it is, and all changes go out in **one request**. Set *from* and *to* together. Departure timers are untested on a vehicle. Existing automations keep working; import the blueprint again to get the new fields. It is made for rare changes, not for following solar surplus minute by minute: the quota is 50 requests per hour and the vehicle needs 20 seconds to a few minutes to apply a change. HACS does not install blueprints; import it with the button or from `blueprints/automation/skoda_api_ha/` of this repository.

## Parking alert
A notification when the vehicle is **parked but not secured**. It uses **no requests**: it reads the regular updates. Off until you choose a recipient.

Settings → Devices & services → Škoda API → **Configure** → section **Parking alert**:

| Option | Default | Description |
|---|---|---|
| Notify | empty (off) | Notify actions that get the alert, for example `notify.mobile_app_my_phone`. Several at once; a failing one does not stop the others. |
| Delay after parking | 5 min | 0–60. How long the vehicle may stay unsecured before the alert. The state is known only at each update, so in practice the alert comes 1 to 10 minutes after parking with the default 12 updates per hour. |
| Check windows | on | Open windows and sunroof count too. Turn off for vehicles without electric windows. |
| Critical notification | on | For the Companion app (`notify.mobile_app_*`): critical, also in silent mode and Focus (iOS), alarm stream (Android). Off: a normal notification. Other notify actions always get a normal one. |
| Safe zones | none | Zones (for example a garage, a workshop, a car wash) where the alert is a **normal** notification, never critical. |

**When:** `parkingPosition.state` is `PARKED` and the vehicle is not locked (`locked`, `doorsLocked` or `reliableLockStatus`), a door, the boot or the bonnet is open, or (if checked) a window or the sunroof is open. The message names the reasons, the **zone** (Home Assistant zones, from the parking position) and the **address**, for example *My car is parked in Home (Street 1, City): not locked, windows are open. Last report from the vehicle at 22:14.*

- **Once per incident.** The incident starts at the vehicle's own report (or at the update, if that report is older than one interval) and ends when an update shows the vehicle secured or no longer parked. The next problem is a new incident.
- After the delay the alert goes out only if the latest update still shows the problem.
- The open incident is stored, so a restart of Home Assistant does not send it again; data from before a restart never sends an alert.
- **Unknown lock status** (for example a vehicle in deep sleep reports `UNKNOWN`) is not treated as unlocked: the alert is a normal notification that says the lock status is unknown, never critical.
- There is no wake-up: the public API has no such command. The alert uses the last report of the vehicle and names its time.
- The binary sensor **Parked, not secured** shows the same condition without the delay, with the reasons in its `reasons` attribute, for your own automations.

## Examples
Notify your phone when charging stops unexpectedly (replace the entity IDs with yours):

```yaml
automation:
  - alias: "Car: charging interrupted"
    triggers:
      - trigger: state
        entity_id: sensor.elroq_charging_state
        to:
          - charging_interrupted
          - charging_error
    actions:
      - action: notify.mobile_app_my_phone
        data:
          message: >-
            Charging of the car stopped: {{ trigger.to_state.state }}
            {{ state_attr(trigger.entity_id, 'error_reason') or '' }}
```

Charge at home overnight: start at 22:00 when the vehicle is parked at home with the cable plugged in, stop at 06:00.

> **⚠️ Add a notification for a refused command.** Each start and stop is one request from the quota. If not enough requests are left (golden reserve), the API asks to wait (HTTP 429) or the vehicle rejects the command, nothing is charged (or stopped) and the automation would fail silently. The example uses `continue_on_error` and then checks the `pending` attribute of the switch: it is set only when the command was accepted. Without it, notify yourself and use the official Škoda app.

<details>
<summary>Automation YAML</summary>

```yaml
automation:
  - alias: "Car: charge at home overnight"
    triggers:
      - trigger: time
        at: "22:00:00"
        id: start
      - trigger: time
        at: "06:00:00"
        id: stop
    actions:
      - choose:
          - conditions:
              - condition: trigger
                id: start
              - condition: state
                entity_id: device_tracker.elroq_parking_position
                state: home
              - condition: state
                entity_id: binary_sensor.elroq_charging_cable
                state: "on"
              - condition: not
                conditions:
                  - condition: state
                    entity_id: sensor.elroq_charging_state
                    state: charging
            sequence:
              - action: switch.turn_on
                target:
                  entity_id: switch.elroq_charging
                continue_on_error: true
              - if:
                  - condition: template
                    value_template: "{{ state_attr('switch.elroq_charging', 'pending') != 'on' }}"
                then:
                  - action: notify.mobile_app_my_phone
                    data:
                      message: "Charging could NOT be started (no quota or rejected). Use the Škoda app."
          - conditions:
              - condition: trigger
                id: stop
              - condition: state
                entity_id: sensor.elroq_charging_state
                state: charging
            sequence:
              - action: switch.turn_off
                target:
                  entity_id: switch.elroq_charging
                continue_on_error: true
              - if:
                  - condition: template
                    value_template: "{{ state_attr('switch.elroq_charging', 'pending') != 'off' }}"
                then:
                  - action: notify.mobile_app_my_phone
                    data:
                      message: "Charging could NOT be stopped (no quota or rejected). Use the Škoda app."
```

</details>

`home` is the *Home* zone of Home Assistant; the parking position is updated only while the vehicle is parked, which is exactly when this check matters. The vehicle may also stop by itself earlier when it reaches the charge limit. Stop charging may use the last request of the reserve, so a stop is refused only when the quota is really used up.

More ideas: start the air conditioning before a departure time, set the charge limit depending on tomorrow's calendar, or log charging sessions together with your charger power sensor (see [Best practice: charging at home](#best-practice-charging-at-home)). Keep the quota in mind: every command is one request.

## Languages
- English
- German
- Other languages: not yet. Contributions are welcome: copy `custom_components/skoda_api_ha/translations/en.json` to `<language>.json`, translate the values and open a pull request.

**Entity names** follow the **server language** of Home Assistant (Settings → System → General → Language), not the language of your user profile; the profile language changes only the menus and the translated states. After changing the server language, restart Home Assistant. The `entity_id`s stay as they were created (in the server language at that time); only the names change. Names you changed yourself are kept.

## Limitations
- **Tested only on the Škoda Elroq, software version 5.6.4.** Other models may report fields or operations differently. Entities and controls follow what the API reports for your vehicle.
- **50 requests per hour per vehicle**, shared with every other client of the API for the same VIN. The data is therefore up to a few minutes old (every 5 minutes by default), and the vehicle itself reports charging changes with a delay of a few minutes.
- **No lock/unlock, wake-up, horn/flash, trip history, seat heating, climate timers, service intervals or cabin temperature:** these are not part of the MyŠkoda Public API (see [Not available in the API](#not-available-in-the-api)).
- **Commands are not repeated automatically.** HTTP 202 means the vehicle accepted the command, not that it was executed; confirmation follows with a later update.
- **A new climate temperature while the air conditioning runs** is sent with a start command and needs the same value twice within 60 seconds (Home Assistant cannot show a confirmation dialog for entity actions). An automation must call the action twice. While it is off, the value is only kept for the next start.
- **Charging profiles:** the controls change one setting per request; departure timers can be changed only with the [action](#action-update-charging-profile) (untested on a vehicle). New preferred times or timers cannot be added; create them in the MyŠkoda app.
- **Parking alert** knows the state only at each update (every 5 minutes by default) and cannot wake the vehicle.
- The parking position is updated only while the vehicle is parked.

## Troubleshooting
- **Reauthentication required / HTTP 401 or 403:** the key expired, was revoked or does not cover this VIN. Enter a new key in the reauthentication dialog.
- **Commands are refused with "No quota":** not enough requests are left until the quota resets. Lower *Regular updates per hour*, stop other clients of the API for this vehicle, or use the official Škoda app.
- **Repair "API key expires soon" or "API key expired":** create a new key in the MyŠkoda app (Profile → Smart home) and enter it with Reconfigure (or in the reauthentication dialog once the old key no longer works). The message disappears when the new key is in use.
- **Repair "no quota for commands":** you set (almost) as many regular updates per hour as the quota allows (49 or 50 with a quota of 50); lower the value to get a reserve for commands.
- **Command rejected with `vehicle-not-accepting-requests`:** the vehicle limits how often it takes commands (or its battery is low). Try again later.
- **Data does not change:** check the *API access* switch, the *Quota remaining* and *Last update* sensors (Diagnostic) and Settings → System → Logs (filter `skoda_api_ha`).
- **Values become unknown or commands are rejected after a while:** check in the MyŠkoda app whether your Škoda Connect services are still active.
- **Lost API key:** the app shows a key only once. Create a new one (Profile → Smart home) and enter it with Reconfigure, or in the reauthentication dialog when the old key no longer works. The device and its entities stay.
- **Reporting a problem:** attach the diagnostics download (Settings → Devices & services → Škoda API → ⋮ → Download diagnostics). It contains no key, VIN, license plate, GPS position or address.

## Removal
1. Settings → Devices & services → **Škoda API** → ⋮ on the vehicle → **Delete**. This removes the device, its entities and the stored state (`.storage/skoda_api_ha.<entry_id>`). Repeat for every vehicle.
2. Remove the integration code: in HACS → Škoda Public API → ⋮ → **Remove**, or (manual installation) delete the folder `/config/custom_components/skoda_api_ha`.
3. Restart Home Assistant.
4. If you no longer use the API key, revoke it in the MyŠkoda app (Profile → Smart home).

## Development
- Tests: `pip install -r requirements_test.txt && pytest --cov` (fake data only, the Škoda API is never called).
- Lint: `pip install -r requirements_lint.txt && ruff check . && ruff format --check .`
- CI runs ruff, pytest (coverage at least 95 %) and hassfest on every pull request, and weekly with the newest Home Assistant test package.

## Security
Please report vulnerabilities privately, see [SECURITY.md](SECURITY.md).

## License
[MIT](LICENSE). This is an unofficial integration and is not affiliated with or endorsed by ŠKODA AUTO a.s.
