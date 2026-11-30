from datetime import timedelta
import pytest
from aiohttp.test_utils import TestServer
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from custom_components.tenda_mesh.const import DOMAIN, CONF_TRACKED
from tests.fake_tenda import Fake, PASSWORD


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield

@pytest.fixture
async def fake(socket_enabled):
    f = Fake(); srv = TestServer(f.app); await srv.start_server()
    f.host = f"127.0.0.1:{srv.port}"
    yield f
    await srv.close()

async def test_full_flow(hass, fake):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] is FlowResultType.FORM
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {CONF_HOST: fake.host, CONF_PASSWORD: "wrong"})
    assert r["errors"] == {"base": "invalid_auth"}
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {CONF_HOST: fake.host, CONF_PASSWORD: PASSWORD})
    assert r["type"] is FlowResultType.CREATE_ENTRY and r["title"] == "Tenda Mesh (2 nodes)"
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.state is ConfigEntryState.LOADED
    node_states = [s for s in hass.states.async_all("sensor")]
    assert len(node_states) == 2 and sorted(s.state for s in node_states) == ["1", "1"]

    # options: track the front door
    r = await hass.config_entries.options.async_init(entry.entry_id)
    labels = {o["value"]: o["label"] for o in r["data_schema"].schema[CONF_TRACKED].config["options"]}
    assert "aa:aa:aa:aa:aa:02" in labels and "on Hall" in labels["aa:aa:aa:aa:aa:02"]
    r = await hass.config_entries.options.async_configure(r["flow_id"], {CONF_TRACKED: ["aa:aa:aa:aa:aa:02"]})
    await hass.async_block_till_done()
    st = hass.states.get("sensor.front_door_mesh_node")
    assert st is not None and st.state == "Hall" and st.attributes["ip"] == "192.168.1.20"

    # mesh goes away -> backoff grows, sensors unavailable, no login storm
    coord = entry.runtime_data
    fake.app_down = True
    await coord.api.close()  # force connection errors by pointing at a dead port
    coord.api._host = "http://127.0.0.1:1"
    from aiohttp import ClientSession, CookieJar
    coord.api._session = ClientSession(cookie_jar=CookieJar(unsafe=True))
    await coord.async_refresh()
    assert coord.update_interval == timedelta(seconds=120)
    await coord.async_refresh()
    assert coord.update_interval == timedelta(seconds=240)
    assert hass.states.get("sensor.front_door_mesh_node").state == "unavailable"
    # back -> interval resets
    coord.api._host = f"http://{fake.host}"
    await coord.async_refresh()
    assert coord.update_interval == timedelta(seconds=60)
    assert hass.states.get("sensor.front_door_mesh_node").state == "Hall"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert coord.api._session.closed

async def test_password_change_triggers_reauth_once(hass, fake):
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    entry = MockConfigEntry(domain=DOMAIN, unique_id=fake.host, data={CONF_HOST: fake.host, CONF_PASSWORD: "old"}, options={CONF_TRACKED: []})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert fake.failed_logins == 1
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == "reauth" for f in flows)
    # time passes: no more attempts
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=30)); await hass.async_block_till_done()
    assert fake.failed_logins == 1
    flow = next(f for f in flows if f["context"]["source"] == "reauth")
    r = await hass.config_entries.flow.async_configure(flow["flow_id"], {CONF_PASSWORD: PASSWORD})
    assert r["type"] is FlowResultType.ABORT and r["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

async def test_locked_shows_error(hass, fake):
    fake.locked = True
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {CONF_HOST: fake.host, CONF_PASSWORD: PASSWORD})
    assert r["errors"] == {"base": "locked"} and fake.logins == 0
