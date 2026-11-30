"""Constants for the Tenda Mesh integration."""

DOMAIN = "tenda_mesh"

CONF_TRACKED = "tracked_clients"

DEFAULT_HOST = "192.168.0.102"
DEFAULT_SCAN_INTERVAL = 60  # seconds

# Fixed AES-CBC IV used by the Tenda Mesh web UI (V16.03.x firmware).
AES_IV = b"EU5H62G9ICGRNI43"
