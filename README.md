# Tenda Mesh for Home Assistant

Shows which Tenda mesh node each Wi-Fi client is connected to.

Written for the **Tenda Mesh12X** (firmware V16.03.20.x), the mesh whose web UI logs in at `/login/Auth`, reads data through `/goform/getModules` and encrypts its answers. Other Tenda Nova / MX mesh systems on the same web UI should work too. The older Tenda routers covered by [home-assistant-tenda-tracker](https://github.com/sakowicz/home-assistant-tenda-tracker) (AC23 and similar) use a different API.

## What you get

- **One device per mesh node** with a *Clients* sensor (how many clients it serves, and their names as an attribute).
- **A "mesh node" sensor for each client you choose**, whose state is the node name (for example `Lobby`), or `not_connected`. Attributes: IP, MAC, band (2.4G/5G), link rate, how long it has been connected, and the node's serial and IP.

Polled every 60 seconds.

## Install

1. In Home Assistant, open the Marketplace (HACS) → ⋮ → Custom repositories, add this repository's URL with type *Integration*, and download **Tenda Mesh**.
2. Restart Home Assistant.
3. Settings → Devices & services → Add integration → **Tenda Mesh**. Enter the controller node's address and the mesh admin password (the one for its web page).
4. Open the integration's **Configure** to pick the clients that should get a "mesh node" sensor.

## Example: reset a device that joined the wrong node

```yaml
triggers:
  - trigger: state
    entity_id: sensor.doorbell_mesh_node
    not_to: [Lobby, unavailable, unknown]
    for: { minutes: 10 }
actions:
  - action: switch.turn_off
    target: { entity_id: switch.doorbell_plug_socket_1 }
  - delay: { seconds: 10 }
  - action: switch.turn_on
    target: { entity_id: switch.doorbell_plug_socket_1 }
```

## Notes

- The integration logs in like the web page does. If you have the mesh's web page open at the same time, one of the two sessions may get logged out; the integration simply logs in again on its next poll.
- The password is stored in Home Assistant's config entry like any other integration's.
