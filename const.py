"""Constants for the Tenda Mesh integration."""

DOMAIN = "tenda_mesh"

CONF_TRACKED = "tracked_clients"

DEFAULT_SCAN_INTERVAL = 60  # seconds
MAX_BACKOFF_INTERVAL = 900  # seconds; ceiling for polling while the mesh keeps failing

# Never spend the last login attempts the mesh allows before it locks the
# admin account: stop and ask for the password instead.
MIN_LOGIN_ATTEMPTS_LEFT = 2

# Fixed AES-CBC IV used by the Tenda Mesh web UI (V16.03.x firmware).
AES_IV = b"EU5H62G9ICGRNI43"
