# FluxOS ESP32-S3 Virtual Terminal

ESP32-S3 + 4.3 inch screen thin terminal for FluxOS.

The ESP32 firmware connects to the QEMU serial TCP endpoint, renders the byte
stream into a terminal buffer, and sends local key/touch input back to FluxOS.
The board-specific LCD/touch implementation is intentionally isolated behind
`board_vterm_*` hooks because 4.3 inch ESP32-S3 boards use different RGB/I80/SPI
panels and touch controllers.

## Run FluxOS

From the repo root:

```bash
make -C fluxos run-serial
```

The default QEMU serial endpoint is `0.0.0.0:5555` and waits until a terminal
connects before booting, so the ESP32 sees the login prompt from the start.

For local smoke tests:

```bash
nc 127.0.0.1 5555
```

Login as `guest` with an empty password.

## Configure Firmware

```bash
cd esp32-terminal
idf.py set-target esp32s3
idf.py menuconfig
```

Set:

- `FluxOS virtual terminal -> Wi-Fi SSID`
- `FluxOS virtual terminal -> Wi-Fi password`
- `FluxOS virtual terminal -> FluxOS host`
- `FluxOS virtual terminal -> FluxOS port`
- terminal columns/rows for the physical LCD resolution

Typical 800x480 4.3 inch panels work well with 80x30 cells. Smaller 480x272
panels are better at 60x17 or 53x17.

## Board Display Port

The portable firmware owns networking and terminal parsing. Add a board file
that overrides these weak hooks:

```c
void board_vterm_init(int cols, int rows);
void board_vterm_draw_cell(int row, int col, char ch, bool inverse);
void board_vterm_set_cursor(int row, int col);
int board_vterm_read_key(void);
```

`board_vterm_draw_cell` should draw one fixed-size character cell on the LCD.
`board_vterm_read_key` should return an ASCII byte, `\r`, `\b`, or `-1` when no
key is ready.

The included weak stub logs connection state but does not drive a panel.

## BLE Hardware Explorer

The board can scan nearby BLE advertisements while Wi-Fi remains connected.
The authenticated control API returns merged advertisement and scan-response
data, including Xiaomi `0xFE95` Product IDs:

```bash
curl -u flux:fluxos43 \
  'http://DEVICE_IP/api/ble/scan?duration_ms=10000'
```

`duration_ms` accepts 500 through 10000 milliseconds. Known devices currently
include `xiaomi.diffuser.02wh` (PID `0x612c`) and both observed MJWSD06MMC
hardware PIDs (`0x55b5` and `0x5bea`).
This endpoint is a board-side hardware probe; GATT authentication/control and a
FluxOS shell command bridge are separate follow-up layers.

For a device-confirmed registration window, start the scan before pressing the
device button and stop as soon as MiBeacon's short-lived `solicited` bit is seen:

```bash
curl -u flux:fluxos43 \
  'http://DEVICE_IP/api/ble/scan?duration_ms=10000&stop_on_solicited=1'
```

The scan response exposes the specification fields `registered`, `solicited`,
`auth_mode`, and `mesh`. The tested unbound diffuser normally advertises
`registered=false, solicited=false`; the registration action briefly changes
only `solicited` to true.

After a scan has found the diffuser, enumerate its GATT services and read every
characteristic that advertises read permission:

```bash
curl -u flux:fluxos43 'http://DEVICE_IP/api/ble/gatt?target=diffuser'
curl -u flux:fluxos43 'http://DEVICE_IP/api/ble/gatt?target=sensor'
```

The diffuser can also be retained long enough to inspect its notification
channels. The firmware subscribes to the Realtek simple-service notification
and indication characteristics plus the MiBLE `0x001c` device-information
channel, then issues the verified read-only device-information query `00`:

```bash
curl -u flux:fluxos43 'http://DEVICE_IP/api/ble/gatt?target=diffuser&hold=1'
curl -u flux:fluxos43 'http://DEVICE_IP/api/ble/diffuser'
```

On `xiaomi.diffuser.02wh` firmware `2.1.3_3112`, the query responds with
`00020308`. The peripheral then terminates an unauthenticated session after
about 17.3 seconds with HCI reason `0x13`; repeated reads do not extend this
deadline. Long-running control therefore requires Xiaomi standard
authentication and an account/device token. The `0xa00a` service is the
RTL8762 SDK's simple-service topology and must not be treated as a proven
plaintext MIoT control interface.

For a non-persistent authentication capability probe, add `auth_probe=1`.
This subscribes to MiBLE `0x0010` and `0x0016` and sends only the public
authentication-start byte `a4`; it does not continue key exchange, change the
binding, or send a device command:

```bash
curl -u flux:fluxos43 \
  'http://DEVICE_IP/api/ble/gatt?target=diffuser&hold=1&auth_probe=1'
curl -u flux:fluxos43 'http://DEVICE_IP/api/ble/diffuser'
```

The tested diffuser responds on `0x0016` with `0000040006f2`, matching the
published Xiaomi mesh-login capability negotiation. Completing login requires
the device's 32-byte GATT LTMK, P-256 ECDH, HKDF-SHA256 with
`miot-mesh-login-salt` / `miot-mesh-login-info`, and AES-CCM. The LTMK is a
credential and must not be committed to this repository or sent in a URL.

For an unbound diffuser, `register_probe=1` starts only Xiaomi's public
first-registration status exchange by writing `a2000000` to MiBLE `0x0010`:

```bash
curl -u flux:fluxos43 \
  'http://DEVICE_IP/api/ble/gatt?target=diffuser&hold=1&register_probe=1'
curl -u flux:fluxos43 'http://DEVICE_IP/api/ble/diffuser'
```

The response is classified as `unregistered`, `registered_info`, or
`unexpected` in `auth_probe.registration_state`. This probe deliberately stops
after that first response: it does not acknowledge the registration flow, send
`13000000`, derive or store a device credential, or bind a Xiaomi account.
MiBeacon's `registered` bit and the A2 response are reported separately, so an
account binding is never inferred from the unrelated request-timing bit.

For a Xiaomi BLE Mesh device, `mesh_register_probe=1` tests the distinct
private Mesh registration entry point. It subscribes to MiBLE `0x0010` and
`0x0016`, writes only the public `MESH_REG_START` opcode (`40 00 00 00`), and
then records the raw response. It does not send a certificate, signature, OOB,
LTMK, NetKey, AppKey, address, or binding confirmation, and it never writes NVS:

```bash
curl -u flux:fluxos43 \
  'http://DEVICE_IP/api/ble/gatt?target=diffuser&hold=1&mesh_register_probe=1'
curl -u flux:fluxos43 'http://DEVICE_IP/api/ble/diffuser'
```

For an explicitly unregistered diffuser, `register_local=1` runs the complete
local ECDH/HKDF/AES-CCM registration even when the product uses APP/RSSI
pairing and its MiBeacon `solicited` bit remains zero. An already-registered
diffuser still must advertise `solicited=1` before this operation is allowed.
The resulting token, bind key, and DID are persisted only in the ESP32 NVS:

```bash
curl -u flux:fluxos43 \
  'http://DEVICE_IP/api/ble/gatt?target=diffuser&hold=1&register_local=1'
```

The API never returns credential bytes. This development firmware currently
reports `nvs_encryption_enabled=false`; enable encrypted NVS/flash encryption
before treating physical extraction resistance as a production guarantee.

To retain the MJWSD06MMC connection after discovery and expose decoded live
measurements, open its three-minute Bluetooth window, scan, then connect with
`hold=1`:

```bash
curl -u flux:fluxos43 'http://DEVICE_IP/api/ble/scan?duration_ms=2000'
curl -u flux:fluxos43 'http://DEVICE_IP/api/ble/gatt?target=sensor&hold=1'
curl -u flux:fluxos43 'http://DEVICE_IP/api/ble/sensor'
```

For an immediate Apple Home path, merge
[`examples/home-assistant.yaml`](examples/home-assistant.yaml) into Home
Assistant, put the HTTP credentials in `secrets.yaml`, restart Home Assistant,
and pair the `FluxOS Bridge` notification in the Apple Home app. The REST
integration polls the retained BLE connection once per 30 seconds and exposes
native temperature, humidity, and battery entities.
