# RESEARCH: ha-mqtt-button

Research for: the ESP32-S3 BOOT button publishes a press event and the internal temperature sensor
publishes every 30 s. The device announces itself to Home Assistant (HA) with MQTT discovery, gets Wi-Fi
and broker settings from menuconfig, and builds its topics and discovery payloads in `core/` with host tests.

## How much evidence there was

`research/` had almost nothing. Out of seven sources, one Hacker News comment came back, and it was off
topic (Hörmann garage openers). Reddit and Bluesky returned 403, X and Firecrawl were skipped because no
key was set, and GitHub and Stack Overflow returned 0 results. The search topic was also cut short to
"home assistant button temperature sensor **over**" because the job description in
`.factory/project.json` stops in the middle of a sentence ("…every 30 seconds. The"). Fix that truncation
upstream; don't read it as a quiet topic.

So I did the research myself, from two places:

1. **The ESP-IDF 6.1.1 installed locally** (`~/.platformio/packages/framework-espidf`, from
   `version.txt`). Its examples `protocols/mqtt` and `peripherals/temperature_sensor/temp_sensor` decide
   the build questions. Everything marked *(local)* below was read directly from those files.
2. **Web searches** of the official HA and Espressif docs, the HA community forum and the Espressif
   component registry. These came back as search summaries, so check the exact JSON field names against
   the linked HA doc page while building.

## Who wants this and why

- **HA users who build their own ESP32 devices but don't want ESPHome or YAML.** Several forum threads
  are from people writing their own firmware who want the device to just show up in HA with discovery
  ([Button with MQTT Discovery](https://community.home-assistant.io/t/button-with-mqtt-discovery/390371),
  [Using MQTT Discovery for buttons](https://community.home-assistant.io/t/using-mqtt-discovery-for-buttons/178926),
  [Mqtt discovery of a trigger](https://community.home-assistant.io/t/mqtt-discovery-of-a-trigger/1021448)).
- **ESP-IDF (not Arduino) developers.** The libraries on the registry are few and immature (see
  "Existing tools"). A small, tested, dependency-light reference project fills a real gap.
- **The factory itself (customer `internal`).** This is the second ESP32-S3 template project after
  `factory-status-light`. A clean Wi-Fi + MQTT + discovery skeleton with host-tested payload building
  can be reused by later firmware jobs.

## Top pain points and feature requests

1. **Entities go "unavailable" after HA or the broker restarts.** This is the most common complaint. The
   causes are discovery configs that aren't retained, and devices that never republish availability when
   HA comes back. HA's docs say that when MQTT starts, discovered items stay unavailable until a discovery
   message arrives, and that HA publishes `online`/`offline` on `homeassistant/status`.
   [HA MQTT discovery docs](https://home-assistant.io/docs/mqtt/discovery/),
   [Discovered MQTT entities not available after restart](https://community.home-assistant.io/t/discovered-mqtt-entities-not-available-after-restart-ha/306900),
   [My hand built MQTT devices are unavailable after restart but zigbee2mqtt ones are](https://community.home-assistant.io/t/my-hand-built-mqtt-devices-are-unavailable-after-hass-io-restart-but-zigbee2mqtt-ones-are/201214),
   [MQTT devices unavailable after MQTT integration restart](https://community.home-assistant.io/t/mqtt-devices-unavailable-after-mqtt-integration-restart/725798),
   [zigbee2mqtt #9629](https://github.com/Koenkk/zigbee2mqtt/issues/9629).
2. **It's unclear how a physical button should appear in HA.** `button.mqtt` is the wrong direction: it
   is a button *in HA* that sends a command *to* the device
   ([MQTT button](https://www.home-assistant.io/integrations/button.mqtt/)). For a press coming from the
   device, the choices are an **MQTT event entity**
   ([MQTT Event](https://www.home-assistant.io/integrations/event.mqtt)) or a **device trigger**
   (`device_automation`, [MQTT Device trigger](https://Home-Assistant.io/integrations/device_trigger.mqtt/)).
   One ESP32 user's device-trigger config was silently logged as "update with no changes" and the thread
   was never resolved ([forum](https://community.home-assistant.io/t/mqtt-discovery-of-a-trigger/1021448)).
   A working event-entity config posted on the forum uses `event_types: ["press"]` and a state payload of
   `{"event_type":"press"}` ([MQTT "events" and automations](https://community.home-assistant.io/t/mqtt-events-and-automations/656818)).
   HA rejects an `event_type` that isn't listed in `event_types`.
3. **Two discovery formats confuse people.** The newer *device* discovery (one payload, components
   under `cmps`) and the classic one-topic-per-entity discovery both exist. A forum thread complains that
   the docs mix the two, and openHAB 5.0.1 rejected a device-style payload
   ([Device method vs component method](https://community.home-assistant.io/t/device-method-vs-component-method/793317),
   [openHAB thread](https://community.openhab.org/t/mqtt-device-discovery-payload/167213)).
   Device triggers are also not available through every setup path
   ([Device trigger docs](https://Home-Assistant.io/integrations/device_trigger.mqtt/)).
4. **The "temperature" is the chip's, not the room's.** Espressif says the sensor measures the die,
   reads higher than ambient, and changes with clock speed and I/O load. Its accuracy depends on the
   configured range: under 1 °C error for −10…80 °C, under 2 °C for 20…100 °C
   ([ESP-IDF temp sensor, S3](https://docs.espressif.com/projects/esp-idf/en/v5.3.4/esp32s3/api-reference/peripherals/temp_sensor.html),
   [v5.0.7 accuracy table](https://docs.espressif.com/projects/esp-idf/en/v5.0.7/esp32s3/api-reference/peripherals/temp_sensor.html)).
   Users who don't know this will report it as a bug.
5. **Discovery with no library on ESP-IDF.** I found no ready ESP-IDF example that publishes a
   `device_automation` discovery message, and the HAMQTT component lists device triggers as "planned".
   People end up building the JSON by hand, which is exactly the part `core/` should own and test.

## Existing tools people use or compare

| Tool | Strengths | Weaknesses for this job |
|------|-----------|-------------------------|
| **ESPHome** ([MQTT component](https://esphome.io/components/mqtt/), [Event](https://esphome.io/components/event/index/)) | The default choice. Its YAML gives you discovery, availability and an `mqtt.event` platform. | A YAML/codegen framework, not plain ESP-IDF C. Its docs call MQTT on the ESP-IDF framework something to report issues for. You don't own the code. |
| **Tasmota** | Mature, has discovery built in. | Prebuilt firmware with no custom C logic. Users also hit "Entity Not Available" ([forum](https://community.home-assistant.io/t/tasmota-entity-not-available/158782)). |
| **edenbarnes/hamqtt** ([registry](https://components.espressif.com/components/edenbarnes/hamqtt)) | An ESP-IDF C component for discovery and availability. Apache-2.0. | Pre-1.0 (0.1.1), very few downloads, device triggers not implemented. Too young to depend on. |
| **johboh/HomeAssistantEntities** ([registry](https://components.espressif.com/components/johboh/homeassistantentities/versions/10.0.0/readme?language=en), [GitHub](https://github.com/Johboh/HomeAssistantEntities)) | Mature (v10), works with both Arduino and IDF. | C++ with its own abstractions, while this project is C99. Using it would pull logic out of our tested `core/`. |
| **Arduino libraries** (`hamqttdevice`, `ha-mqtt-entities`, `MarcBresson/HA-MQTT`) | Easy for Arduino users. | They use the Arduino framework, which is the wrong framework here. |
| **ESP-IDF `protocols/mqtt` example** *(local)* | The reference for using `esp_mqtt_client`, and Espressif maintains it. | No HA discovery at all, and it uses `protocol_examples_common` for Wi-Fi, which is example glue code, not a product. |

**Verdict:** don't adopt a library. Discovery is a few fixed JSON strings plus topic building. That is
small enough to own in `core/`, and owning it is the point of the job (host-tested payloads).

## Facts from the local framework the build step must know

- **The MQTT client is not part of IDF 6.1.1.** There is no `mqtt` folder under `components/`. The
  bundled example pulls it from the registry: `espressif/mqtt: "^1.0.0"` in `main/idf_component.yml`
  *(local)*. Add `src/idf_component.yml` with that dependency. `managed_components/` and
  `dependencies.lock` are already gitignored. Do **not** put `mqtt` in `REQUIRES` without the manifest,
  or the build fails.
- **Temperature sensor:** the driver is `esp_driver_tsens` with header `driver/temperature_sensor.h`.
  The calls are `TEMPERATURE_SENSOR_CONFIG_DEFAULT(min,max)`, then `temperature_sensor_install`, then
  `temperature_sensor_enable`, then `temperature_sensor_get_celsius(h, &float)` *(local)*. Choose
  **−10…80** to get the under-1 °C error band; the example's 10…50 is narrower than an indoor or
  enclosure range needs.
- **Wi-Fi/broker config:** the example reads `CONFIG_EXAMPLE_MQTT_BROKER_URI` from a
  `Kconfig.projbuild` *(local)*. Do the same with our own `src/Kconfig.projbuild` menu: SSID, password,
  broker URI, and broker user/password with empty defaults. `menuconfig` writes `sdkconfig.esp32s3`,
  which is **already gitignored**, so real credentials stay out of git. `sdkconfig.defaults` gets only
  placeholders.
- **The BOOT button is GPIO0**, a strapping pin (AGENTS.md warns about it). Reading it as an input with
  the pull-up after boot is fine; never drive it. Define it as `BOARD_BOOT_BUTTON_GPIO 0` in `board.h`
  with a comment, and add a row to `WIRING.md` saying no wiring is needed (onboard).
- **Windows build quirk** (factory memory): run `pio` from PowerShell with
  `GIT_CEILING_DIRECTORIES=C:/Users/choat`.

## Recommendations (what we must build)

1. **Make the button an MQTT `event` entity** (`homeassistant/event/<node>/button/config`,
   `event_types: ["press"]`, state payload `{"event_type":"press"}`), not `button.mqtt`. Optionally also
   publish a `device_automation` trigger (`type: button_short_press`, `subtype: button_1`), one trigger
   per discovery topic. The event entity is the one that visibly "appears in HA", so it comes first. Add
   debounce (around 30–50 ms) and edge detection as pure functions in `core/`, with time passed in.
2. **Use classic one-topic-per-entity discovery** (one config topic each for the event and the sensor,
   sharing one `device` block with `identifiers` built from the MAC address). Don't use the newer `cmps`
   device payload: it is less widely understood and other consumers (openHAB) reject it. Write the
   choice down in the README.
3. **Fix the "unavailable after restart" problem by design, since it is the top complaint:**
   - Publish discovery configs **retained** (QoS 1).
   - Set an MQTT **LWT** of `offline` (retained) on `<node>/availability`, publish `online` (retained)
     on connect, and add `availability_topic` to every config.
   - **Subscribe to `homeassistant/status`.** On `online`, republish the discovery configs and current
     availability and temperature.
   - Publish the temperature state **retained**. Do not retain button events, or HA would replay a
     "press" on every restart.
4. **Build all topics and JSON in `core/` with host tests.** The functions take MAC, prefix and value as
   arguments and write into a caller buffer with a length, returning the byte count or an error when the
   buffer is too small. Test: exact topic strings; that each payload is valid JSON and contains
   `unique_id`, `device.identifiers` and `availability_topic`; that the sensor has
   `device_class: "temperature"`, `state_class: "measurement"` and `unit_of_measurement: "°C"` (watch the
   UTF-8 encoding of `°`); temperature formatting (one decimal place, negative values); buffer overflow
   refused; debounce timing; and the 30 s publish schedule (`next_due(now_ms)`, including `uint32_t`
   wraparound).
5. **Say plainly that the reading is the chip's temperature.** Name the entity "Chip temperature", set
   `entity_category: "diagnostic"`, and note in the README that it reads above room temperature (with
   the Espressif link). This avoids pain point 4.
6. **Be honest in the README:** list "builds and passes the PC tests" separately from what still needs a
   board and broker: entities appear in HA, a press fires an event, entities survive an HA restart, and
   the reading is sensible. Give a `mosquitto_sub -v -t 'homeassistant/#' -t '<node>/#'` command for
   whoever flashes it.

### Out of scope / keep it small

No TLS, no provisioning over BLE/SoftAP, no OTA, no external sensor. Mention them in the README as next
steps only. The job asks for Kconfig settings with a plain `mqtt://` URI. The URI is a string, so
`mqtts://` stays possible later.
