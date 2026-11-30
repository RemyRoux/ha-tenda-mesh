import sys, pathlib, pytest
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
from aiohttp.test_utils import TestServer
from custom_components.tenda_mesh.api import TendaMeshApi, TendaAuthError, TendaLockedError, TendaConnectionError
from tests.fake_tenda import Fake, PASSWORD

async def start(fake):
    srv = TestServer(fake.app); await srv.start_server(); return srv, f"127.0.0.1:{srv.port}"

async def test_fetch_and_relogin():
    fake = Fake(); srv, host = await start(fake)
    api = TendaMeshApi(host, PASSWORD)
    try:
        d = await api.fetch()
        assert d.clients["aa:aa:aa:aa:aa:02"].node_name == "Hall"
        assert d.clients["aa:aa:aa:aa:aa:01"].node_name == "Controller"
        assert d.nodes["SN2"].clients == ["aa:aa:aa:aa:aa:02"]
        fake.expire_next = True
        d = await api.fetch()          # session expired -> one re-login, then data
        assert fake.logins == 2 and d.clients
        await api.fetch()               # session reused, no new login
        assert fake.logins == 2
    finally:
        await api.close(); await srv.close()

async def test_wrong_password_tries_once_only():
    fake = Fake(); srv, host = await start(fake)
    api = TendaMeshApi(host, "wrong")
    try:
        for _ in range(3):
            with pytest.raises(TendaAuthError):
                await api.fetch()
        assert fake.failed_logins == 1
    finally:
        await api.close(); await srv.close()

async def test_refuses_when_few_attempts_left():
    fake = Fake(); fake.left = 1; srv, host = await start(fake)
    api = TendaMeshApi(host, PASSWORD)
    try:
        with pytest.raises(TendaAuthError):
            await api.fetch()
        assert fake.logins == 0 and fake.failed_logins == 0
    finally:
        await api.close(); await srv.close()

async def test_locked_account_is_not_tried():
    fake = Fake(); fake.locked = True; srv, host = await start(fake)
    api = TendaMeshApi(host, PASSWORD)
    try:
        with pytest.raises(TendaLockedError):
            await api.fetch()
        assert fake.logins == 0
    finally:
        await api.close(); await srv.close()

async def test_unexpected_key_length_is_a_clear_error():
    fake = Fake(); fake.sign = "short"; srv, host = await start(fake)
    api = TendaMeshApi(host, PASSWORD)
    try:
        with pytest.raises(TendaConnectionError):
            await api.fetch()
    finally:
        await api.close(); await srv.close()

async def test_unreachable():
    api = TendaMeshApi("127.0.0.1:1", PASSWORD)
    try:
        with pytest.raises(TendaConnectionError):
            await api.fetch()
    finally:
        await api.close()


async def test_reuses_session_already_open_for_this_address():
    fake = Fake(); srv, host = await start(fake)
    first = TendaMeshApi(host, PASSWORD)
    second = TendaMeshApi(host, PASSWORD)
    try:
        await first.fetch()            # e.g. the setup form logs in
        assert fake.logins == 1 and fake.session_open
        d = await second.fetch()       # the integration starts: login would redirect
        assert d.clients and fake.logins == 1 and fake.failed_logins == 0
    finally:
        await first.close(); await second.close(); await srv.close()

async def test_redirected_login_without_session_is_a_clear_error():
    fake = Fake(); srv, host = await start(fake)
    fake.session_open = True; fake.stok = None   # mesh busy, nothing to reuse
    api = TendaMeshApi(host, PASSWORD)
    try:
        with pytest.raises(TendaConnectionError):
            await api.fetch()
        assert fake.failed_logins == 0
    finally:
        await api.close(); await srv.close()
