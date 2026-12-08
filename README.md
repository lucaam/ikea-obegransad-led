<!-- ha-marketplace:exclude-start -->
<p>
  <a href="https://github.com/lucaam/ikea-obegransad-led/releases"><img alt="GitHub Release" src="https://img.shields.io/github/v/release/lucaam/ikea-obegransad-led"></a>
  <a href="https://github.com/lucaam/ikea-obegransad-led/actions/workflows/release.yml"><img alt="Release" src="https://github.com/lucaam/ikea-obegransad-led/actions/workflows/release.yml/badge.svg"></a>
  <img alt="GitHub License" src="https://img.shields.io/github/license/lucaam/ikea-obegransad-led">
  <a href="https://github.com/lucaam/ikea-obegransad-led/issues"><img alt="GitHub Issues" src="https://img.shields.io/github/issues/lucaam/ikea-obegransad-led"></a>
</p>
<!-- ha-marketplace:exclude-end -->

# IKEA OBEGRÄNSAD Led

Home Assistant integration for the IKEA OBEGRÄNSAD wall lamp hacked with an
ESP32 running the [ph1p/ikea-led-obegraensad](https://github.com/ph1p/ikea-led-obegraensad)
firmware. It talks to the lamp on your network: REST for commands and
polling, the WebSocket for instant updates.

## ✨ Features

- **Light**: on/off, brightness (0-255) and every plugin of the lamp as an
  effect. On firmware with a power switch (`/api/power`) on/off powers the
  display and keeps its brightness; on older firmware off means brightness 0.
- **Messages**: scrolling text and graphs (`send_message`), removable by ID,
  and a **notify** entity for the standard `notify.send_message` action.
- **Scheduling**: set the plugin schedule, a switch starts and stops it;
  the **scheduled brightness** of the firmware (dim the display every day
  between two times) as a switch, a level and two times.
- **Display**: rotate it, keep the current plugin across reboots, a camera
  with a live preview of the 16×16 matrix, the raw pixels as an action
  response.
- **Dashboard card**, installed with the integration: the live display of
  the lamp, drawing on it, messages, the plugin schedule, the night mode and
  the options of the plugins, like the web page of the lamp.
- **Firmware updates** (ESP32): an update entity installs the official
  releases of the firmware over Wi-Fi, keeping the settings of the lamp.
- **Sensors**: rotation, brightness, active plugin, status, schedule length,
  weather location; diagnostics for the chip (ESP32, ESP32-S3, ...), Wi-Fi
  signal, uptime, free memory, IP and MAC address. Diagnostics downloads
  redact the network details and the OTA password.
- Translated in English, Italian, French and Norwegian.

Requires Home Assistant 2024.12 or newer. The brand icon shows in Home
Assistant 2026.3 and newer.

| The light and its effects | The screen preview | Controls |
| --- | --- | --- |
| <img src="https://raw.githubusercontent.com/lucaam/ikea-obegransad-led/main/docs/images/light-effects.png" alt="The light with the list of plugins as effects" width="260"> | <img src="https://raw.githubusercontent.com/lucaam/ikea-obegransad-led/main/docs/images/screen-preview.png" alt="The camera showing the 16x16 matrix" width="300"> | <img src="https://raw.githubusercontent.com/lucaam/ikea-obegransad-led/main/docs/images/controls.png" alt="The controls of the device" width="260"> |

<!-- ha-marketplace:exclude-start -->
## 📦 Installation

### HACS or the Home Assistant Marketplace

1. Add the custom repository `https://github.com/lucaam/ikea-obegransad-led`
   (category *Integration*) and install **IKEA OBEGRÄNSAD Led**.
2. Restart Home Assistant.
3. *Settings → Devices & services → Add integration →* **IKEA OBEGRÄNSAD Led**.

[![Add the integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=ikea_obegransad_led)

### Manually

Download `ikea-obegransad-led.zip` from the
[latest release](https://github.com/lucaam/ikea-obegransad-led/releases/latest),
extract it into `config/custom_components/ikea_obegransad_led/` and restart
Home Assistant. Every release zip is attested:
`gh attestation verify ikea-obegransad-led.zip --repo lucaam/ikea-obegransad-led`.
<!-- ha-marketplace:exclude-end -->

## ⚙️ Configuration

The setup asks for:

- **Hostname or IP address** of the lamp (e.g. `ikea-led.lan`); a pasted URL
  such as `http://192.168.1.5/` works too.
- **Weather location** (optional): sent to the lamp's Weather plugin at every
  start. Leave it empty to keep the one set on the lamp.

When the address of the lamp changes, use **Reconfigure** on the integration
entry instead of removing it. The **options** of the entry hold the board of
the lamp and the OTA credentials, used by the firmware update.

## 🚀 Usage

### Actions

Every action takes an optional `config_entry_id`: it is needed only when more
than one lamp is set up.

```yaml
action: ikea_obegransad_led.send_message
data:
  message: "Hello World!"
  repeat: 3
  delay: 70          # ms between frames: lower scrolls faster
```

```yaml
action: ikea_obegransad_led.send_message
data:
  message: "Temperature"
  graph: "8,5,2,1,0,0,1,4,7,10,13,14,15,15,14,11"   # or a list of numbers
  miny: 0
  maxy: 15
  message_id: 1      # a number: the firmware reads IDs as integers
```

| Action | What it does |
| --- | --- |
| `send_message` | Show a text and/or a graph (`message`, `graph`, `repeat`, `delay`, `miny`, `maxy`, `message_id`) |
| `remove_message` | Remove the message with `message_id` |
| `set_schedule` | Set and start a schedule: `schedule` is a JSON array like `[{"pluginId": 2, "duration": 60}]` |
| `start_schedule`, `stop_schedule`, `clear_schedule` | Control the schedule |
| `rotate_display` | Rotate by 90° (`direction`: `right` or `left`) |
| `persist_plugin` | Start the lamp with the current plugin |
| `clear_storage` | Erase the settings stored on the lamp |
| `get_display_data` | Return the 256 pixel brightnesses (0-255), row by row |

```yaml
action: ikea_obegransad_led.get_display_data
response_variable: display
```

Failures are reported to the caller (an automation stops with the reason)
instead of only being logged.

### Notifications

```yaml
action: notify.send_message
target:
  entity_id: notify.ikea_obegransad_led_wall_light_message
data:
  title: Door
  message: open
```

### Entities

| Entity | Notes |
| --- | --- |
| Light | Attributes: `rotation`, `persist_plugin`, `schedule_active`, `schedule`, `base_brightness` (the brightness set; `brightness` is the current one, lower while the scheduled brightness dims), `rows`, `cols`, `status` |
| Select *Plugin* | The active plugin |
| Switch *Schedule* | Starts and stops the plugin schedule; attributes: `schedule`, `schedule_count` |
| Switch *Scheduled Brightness*, number *Scheduled Brightness Level*, times *Start* / *End* | The scheduled brightness (firmware that has it) |
| Binary sensor *Schedule Active*, buttons *Start* / *Stop Schedule* | The same as the switch: disabled by default on new installations |
| Sensors | Rotation, Brightness (%), Active Plugin, Status (`none`, `wsbinary`, `update`, `loading`), Schedule Count, Weather Location |
| Diagnostic sensors | Chip, IP Address, MAC Address; WiFi Signal, Uptime and Free Memory are disabled by default (they change at every poll) |
| Update *Firmware* | The official firmware release the lamp runs, and the latest one |
| Buttons | Rotate Right/Left, Persist Plugin, Start/Stop/Clear Schedule, Clear Storage |
| Camera *Screen* | Preview of the matrix |
| Notify *Message* | For `notify.send_message` |

More automations and dashboard cards: [EXAMPLES.md](EXAMPLES.md).

### Dashboard card

The integration comes with a dashboard card: there is no resource to add.
*Edit dashboard → Add card →* **IKEA OBEGRÄNSAD Led** (its visual editor
has the lamp, the name and the sections), or in YAML:

```yaml
type: custom:ikea-obegransad-card
entity: light.ikea_obegransad_led_wall_light
name: Living room                                  # optional
sections: [draw, message, schedule, night, options] # optional: all by default
```

| The live display (a real lamp) | Drawing (a real lamp) | The plugin schedule |
| --- | --- | --- |
| <img src="https://raw.githubusercontent.com/lucaam/ikea-obegransad-led/main/docs/images/card-live.png" alt="The card on a real lamp running Meteor Shower: power, brightness, the live display, the plugin, rotation and the sections" width="260"> | <img src="https://raw.githubusercontent.com/lucaam/ikea-obegransad-led/main/docs/images/card-drawing.png" alt="Drawing on a real lamp with the Draw plugin, from the Draw section of the card" width="260"> | <img src="https://raw.githubusercontent.com/lucaam/ikea-obegransad-led/main/docs/images/card-schedule.png" alt="The plugin schedule being edited" width="260"> |

- **Display**: what the lamp shows, live and turned like the lamp. Home
  Assistant relays it (at most 20 frames per second), so it also works away
  from home and on HTTPS; the lamp sends frames only while a card shows
  them. *Live* means the WebSocket of the lamp is connected.
- **Controls**: power, brightness, the plugin, rotate left or right, keep
  the plugin at startup.
- **Draw**: tap or drag on the display (the first LED decides between
  drawing and erasing); clear, save and load the drawing of the lamp; import
  an image (scaled to 16×16, the dark pixels lit). It needs the Draw plugin
  (the card offers to switch to it) and a stopped schedule.
- **Message**: text, repeat, delay and an optional graph.
- **Schedule**: start and stop it; add, remove, reorder and time the
  plugins, then save and start; clear it.
- **Night mode**: the scheduled brightness (on or off, from, to, level).
- **Options**: the step of Game of Life and the ArtNet universe, while that
  plugin runs. The firmware does not report them: the card shows the last
  value set from it.

Drawing and the plugin options need a user allowed to control the light,
and the WebSocket of the lamp connected (*Live*). When Home Assistant
cannot reach the lamp (off, or off the network), the card says so and
shows the lamp again by itself once it is back.

### Firmware updates

The *Firmware* update entity compares the firmware of the lamp with the
[releases of ikea-led-obegraensad](https://github.com/ph1p/ikea-led-obegraensad/releases)
(read from GitHub every 6 hours) and installs the latest one over Wi-Fi,
like the `/update` page of the lamp.

| The device: firmware and chip recognized | After the update, with the scheduled brightness | The update and its release notes |
| --- | --- | --- |
| <img src="https://raw.githubusercontent.com/lucaam/ikea-obegransad-led/main/docs/images/device-info.png" alt="Device info showing firmware 1.2.0 and hardware ESP32" width="320"> | <img src="https://raw.githubusercontent.com/lucaam/ikea-obegransad-led/main/docs/images/configuration.png" alt="The firmware up to date and the scheduled brightness level and times" width="320"> | <img src="https://raw.githubusercontent.com/lucaam/ikea-obegransad-led/main/docs/images/firmware-update.png" alt="The firmware update offering release 1.2.0 with its release notes" width="260"> |

In the third picture the lamp runs a test build, which the integration does
not recognize ("unknown"): the update installs the official release over it.

- **Which board**: the lamp reports its chip family and the size of its
  firmware (firmware with ElegantOTA 4); every official build of every board
  has its own size, so the board and the version of an official build are
  recognized by themselves. For other builds, choose the board in the
  options. The *Chip* sensor and the *Hardware* of the device show it; the
  *Firmware* of the device shows the version of an official build.
- **Kept**: everything the lamp stores (Wi-Fi network, weather location,
  time zone, NTP and MQTT settings, the persisted plugin, brightness).
  The update writes only the inactive firmware slot; if it fails, the lamp
  keeps the firmware it had.
- **Replaced**: whatever was compiled into a custom build. The official
  build has the default OTA credentials (`admin` / `ikea-led-wall`), DHCP
  (no static IP: use *Reconfigure* if the address changes), the default pins
  and plugins.
- **ESP8266**: not supported: its Wi-Fi credentials are compiled into the
  firmware and the official builds have none. Update those by USB.
- Before flashing, the integration checks the size and the SHA-256 of the
  download, that the image is for the chip of the board and that it fits;
  the lamp checks its MD5.

### Upgrading from 0.5.x

- The configuration entry is migrated automatically. Its entities keep their
  IDs.
- The integration no longer creates `input_text.ikea_message` by itself: if
  you used it, create a text helper with that name (see EXAMPLES.md).
- The *Status* sensor reports names (`none`, `update`, ...) instead of the
  firmware's numbers.
- Message IDs are numbers. Text IDs still work but the firmware reads them
  as 0 (a warning is logged).
- The device shows the version of the lamp's firmware (official builds)
  instead of the version of the integration (in the diagnostics now).

## 🔧 Firmware API

The integration uses the [firmware API](https://github.com/ph1p/ikea-led-obegraensad#http-api-reference):
`GET /api/info`, `PATCH /api/plugin`, `PATCH /api/brightness`,
`PATCH /api/power`, `PUT /api/brightness-schedule`, `GET /api/message`, `GET /api/removemessage`,
`POST /api/schedule`, `GET /api/schedule/{start,stop,clear}`,
`GET /api/storage/clear`, `GET /api/data`, `GET|POST /api/config`,
ElegantOTA (`GET /ota/metadata`, `/ota/start`, `POST /ota/upload`) and the
WebSocket `ws://<host>/ws` (info events, `rotate`, `persist-plugin`). While
the WebSocket is connected the lamp pushes its changes: commands need no
extra request and `/api/info` is polled every 5 minutes (it brings the Wi-Fi
signal, uptime and memory); without it every 30 seconds, and at once when
the connection drops, so an offline lamp shows up within seconds.

## 🐛 Troubleshooting

- **Cannot connect**: check the address and that the lamp answers
  `http://<host>/api/info` from the Home Assistant host.
- **The card says it cannot reach the lamp**, or the entry is *retrying
  setup* with "Domain name not found": the lamp is off or off the Wi-Fi
  (the router forgets its name some hours later). Power it again: Home
  Assistant and the card find it by themselves. If its address changed and
  the name does not resolve, use *Reconfigure* with its IP address.
- **Effects or messages do not work**: the firmware must have the plugins;
  messages show over any plugin (over `DDP` when the lamp has it, which
  leaves the display blank afterwards). Check the log of Home Assistant.
- **Rotate / persist fail**: they need the WebSocket; the error says when it
  is not connected (it reconnects by itself).
- **Firmware update refused**: set the OTA user name and password of your
  build in the options; choose the board there if it is not recognized.
- Download the diagnostics of the integration entry when you open an issue.

## 🔀 Alternatives

Other ways to use the lamp with Home Assistant, compared as of December 2026
(check their pages for what changed since):

### MQTT discovery of the firmware

The [ikea-led-obegraensad firmware](https://github.com/ph1p/ikea-led-obegraensad)
has a built-in MQTT client with Home Assistant discovery, on by default
([setup guide](https://github.com/ph1p/ikea-led-obegraensad/blob/main/docs/pages/integrations/home-assistant.mdx)).
It publishes a light, a plugin and a rotation select, a "next plugin" button,
switches for the plugin schedule and the scheduled brightness, a message text
field, and Wi-Fi signal and IP address sensors.

- **Pros**: nothing to install in Home Assistant besides MQTT, maintained
  with the firmware itself.
- **Cons**: needs an MQTT broker (e.g. the Mosquitto add-on) and a broker
  user for the lamp; on ESP8266 the MQTT settings are lost at every reboot;
  only what the firmware publishes (no graphs in messages, no screen
  preview, no firmware updates from Home Assistant).

### HennieLP/ikea-led-obegraensad-Home-Assistant-Integration

[Another custom integration](https://github.com/HennieLP/ikea-led-obegraensad-Home-Assistant-Integration)
(domain `ikea_obegraensad`), installed as a HACS custom repository. It uses
the REST API and the WebSocket, like this one.

- **Pros**: small and focused: four entities (light, plugin select, rotate
  button, schedule switch).
- **Cons**: the light has brightness only (no effects, no power switch), it
  rotates clockwise only, and there are no messages, notifications, sensors,
  diagnostics or firmware updates; English only; no license file, so
  reusing its code needs the authors' permission.

### This integration

- **Pros**: most of the firmware's features (plugins as light effects,
  power, messages with graphs, plugin schedule and scheduled brightness,
  rotation, persisted plugin, screen preview, sensors, diagnostics), a
  dashboard card with the live display and drawing, firmware updates on
  ESP32, push updates with polling every 5 minutes, four
  languages, tested against the oldest and the newest supported Home
  Assistant, MIT license.
- **Cons**: more entities per lamp (the less useful ones are disabled by
  default) and a larger code base.

<!-- ha-marketplace:exclude-start -->
## 🤝 Contributing

Contributions are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md) for the
development setup, the checks and how releases work ([RELEASE.md](RELEASE.md)).
Pull request titles follow Conventional Commits; merging one releases a new
version automatically.

## 👥 Authors

- **Luca Amoriello** - [@lucaam](https://github.com/lucaam)

See also the list of [contributors](https://github.com/lucaam/ikea-obegransad-led/contributors) who participated in this project.

## 📄 License

MIT: see [LICENSE](LICENSE).

## 🙏 Acknowledgments

- [💡 IKEA OBEGRÄNSAD LED Wall Lamp](https://www.ikea.com/it/it/p/obegraensad-lampada-da-parete-a-led-nero-00526248/)
- [🔧 ph1p's ikea-led-obegraensad Project](https://github.com/ph1p/ikea-led-obegraensad)
- [🏠 Home Assistant](https://www.home-assistant.io/)
- [🤖 ChatGPT](https://chatgpt.com/)
<!-- ha-marketplace:exclude-end -->
