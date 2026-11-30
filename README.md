# Tenda Mesh for Home Assistant

Shows which Tenda mesh node each Wi-Fi client is connected to.

Written for the **Tenda Mesh12X** (firmware V16.03.20.x), whose web UI logs in at `/login/Auth`, reads data through `/goform/getModules` and encrypts its answers. Other Tenda mesh systems with the same web UI may work too. Older Tenda routers (AC23 and similar) use a different API: see [home-assistant-tenda-tracker](https://github.com/sakowicz/home-assistant-tenda-tracker).

## What you get

- **One device per mesh node** with a *Clients* sensor: how many clients it serves, with their names as an attribute.
- **A "mesh node" sensor for each client you choose.** Its state is the node name, or `not_connected`. Attributes: IP, MAC, band (2.4G/5G), link rate, connection time, and the node's serial and IP.

Polled every 60 seconds.

## Install

1. Home Assistant → Settings → Marketplace (HACS) → ⋮ → Custom repositories → add this repository's URL, type *Integration*, then download **Tenda Mesh**.
2. Restart Home Assistant.
3. Settings → Devices & services → Add integration → **Tenda Mesh**. Enter the controller node's IP (the address of its web page) and the mesh admin password.
4. Open the integration's **Configure** to pick the clients that get a "mesh node" sensor.

## Safety

The mesh locks its admin account after a few failed logins, so the integration is careful with them:

- Before each login it asks the mesh how many attempts are left, and does not try if the account is locked or fewer than 2 attempts remain.
- A refused password is tried **once**. Polling then stops and Home Assistant asks you for the password again (a repair notification).
- If the mesh cannot be reached, polling backs off (2, 4, 8 … up to 15 minutes) and returns to every 60 seconds once it answers.

The integration logs in the way the web page does. With the mesh's web page open at the same time, one of the two may be logged out; the integration logs in again on its next poll.

The password is stored in Home Assistant's config entry, like any other integration's. Traffic to the mesh is plain HTTP on your local network, as with the mesh's own web page.

## Example: reset a device that joined the wrong node

Power-cycle a device through a smart plug when it sits on the wrong node for 10 minutes, at most every 2 hours. Unknown or unavailable readings never trigger it.

```yaml
mode: single
triggers:
  - trigger: state
    entity_id: sensor.my_camera_mesh_node
    not_to: [Hall, not_connected, unavailable, unknown]
    for: { minutes: 10 }
conditions:
  - condition: template
    value_template: >
      {{ this.attributes.last_triggered is none or
         now() - this.attributes.last_triggered > timedelta(hours=2) }}
actions:
  - action: switch.turn_off
    target: { entity_id: switch.my_camera_plug }
  - delay: { seconds: 10 }
  - action: switch.turn_on
    target: { entity_id: switch.my_camera_plug }
```

## Development

```
pip install pytest-homeassistant-custom-component
pytest -p no:homeassistant -p no:socket tests/test_api.py   # API against a fake mesh over HTTP
pytest tests/test_init.py                                   # config flow, sensors, backoff, reauth
```
