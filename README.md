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
- **Scheduling**: set, start, stop and clear the plugin schedule; a binary
  sensor tells whether it runs.
- **Display**: rotate it, keep the current plugin across reboots, a camera
  with a live preview of the 16×16 matrix, the raw pixels as an action
  response.
- **Sensors**: rotation, brightness, active plugin, status, schedule length,
  weather location; diagnostics for Wi-Fi signal, uptime, free memory, IP and
  MAC address. Diagnostics downloads redact the network details.
- Translated in English, Italian, French and Norwegian.

Requires Home Assistant 2024.12 or newer. The brand icon shows in Home
Assistant 2026.3 and newer.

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

- **Hostname or IP address** of the lamp (e.g. `ikea-led.lan`). The lamp must
  have the `DDP` plugin, which messages are shown over.
- **Weather location** (optional): sent to the lamp's Weather plugin at every
  start. Leave it empty to keep the one set on the lamp.

When the address of the lamp changes, use **Reconfigure** on the integration
entry instead of removing it.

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
| Light | Attributes: `rotation`, `persist_plugin`, `schedule_active`, `schedule`, `rows`, `cols`, `status` |
| Select *Plugin* | The active plugin |
| Binary sensor *Schedule Active* | Attributes: `schedule`, `schedule_count` |
| Sensors | Rotation, Brightness (%), Active Plugin, Status (`none`, `wsbinary`, `update`, `loading`), Schedule Count, Weather Location |
| Diagnostic sensors | WiFi Signal, Uptime, Free Memory, IP Address, MAC Address |
| Buttons | Rotate Right/Left, Persist Plugin, Start/Stop/Clear Schedule, Clear Storage |
| Camera *Screen* | Preview of the matrix |
| Notify *Message* | For `notify.send_message` |

More automations and dashboard cards: [EXAMPLES.md](EXAMPLES.md).

### Upgrading from 0.5.x

- The configuration entry is migrated automatically. Its entities keep their
  IDs.
- The integration no longer creates `input_text.ikea_message` by itself: if
  you used it, create a text helper with that name (see EXAMPLES.md).
- The *Status* sensor reports names (`none`, `update`, ...) instead of the
  firmware's numbers.
- Message IDs are numbers. Text IDs still work but the firmware reads them
  as 0 (a warning is logged).

## 🔧 Firmware API

The integration uses the [firmware API](https://github.com/ph1p/ikea-led-obegraensad#http-api-reference):
`GET /api/info`, `PATCH /api/plugin`, `PATCH /api/brightness`,
`PATCH /api/power`, `GET /api/message`, `GET /api/removemessage`,
`POST /api/schedule`, `GET /api/schedule/{start,stop,clear}`,
`GET /api/storage/clear`, `GET /api/data`, `GET|POST /api/config`, and the
WebSocket `ws://<host>/ws` (info events, `rotate`, `persist-plugin`).

## 🐛 Troubleshooting

- **Cannot connect**: check the address and that the lamp answers
  `http://<host>/api/info` from the Home Assistant host.
- **Effects or messages do not work**: the firmware must have the plugins
  (and `DDP` for messages); check the log of Home Assistant.
- **Rotate / persist fail**: they need the WebSocket; the error says when it
  is not connected (it reconnects by itself).
- Download the diagnostics of the integration entry when you open an issue.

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
