"""Small client for the Tenda Mesh (Mesh12X, V16.03.x) web API.

The web UI logs in with POST /login/Auth and an MD5 (uppercase hex) of the
admin password. The answer carries a `sign` and a `stok`. Every later reply
is {"data": "<base64>"}: AES-CBC with the sign as key and a fixed IV, PKCS7
padded. Data is read from /;stok=<stok>/goform/getModules?modules=<list>.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import random
from dataclasses import dataclass, field
from typing import Any

import aiohttp
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .const import AES_IV, MIN_LOGIN_ATTEMPTS_LEFT

_LOGGER = logging.getLogger(__name__)


class TendaAuthError(Exception):
    """The mesh refused the password, or too few login attempts are left to risk one."""


class TendaConnectionError(Exception):
    """The mesh could not be reached or answered something unexpected."""


class TendaLockedError(TendaConnectionError):
    """The admin account is temporarily locked; retry later without logging in."""


@dataclass
class MeshClient:
    """A device connected to the mesh."""

    mac: str
    hostname: str
    ip: str
    node_name: str
    node_sn: str
    node_ip: str
    band: str
    link_rate: int | None
    connected_seconds: int | None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


@dataclass
class MeshNode:
    """A mesh node (controller or agent)."""

    sn: str
    name: str
    node_type: str
    clients: list[str] = field(default_factory=list)


@dataclass
class MeshData:
    """Everything one poll returns."""

    nodes: dict[str, MeshNode]
    clients: dict[str, MeshClient]


def _md5_upper(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest().upper()


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class TendaMeshApi:
    """Talks to the controller node of a Tenda mesh.

    Owns its aiohttp session (the mesh is reached by IP, which needs an unsafe
    cookie jar), so call close() when done.
    """

    def __init__(self, host: str, password: str) -> None:
        self._session = aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True))
        self._host = host.strip().rstrip("/")
        if not self._host.startswith("http"):
            self._host = f"http://{self._host}"
        self._password = password
        self._sign: str | None = None
        self._stok: str | None = None
        self._auth_refused = False

    async def close(self) -> None:
        """Close the HTTP session."""
        if not self._session.closed:
            await self._session.close()

    # -- crypto -----------------------------------------------------------
    def _decrypt(self, data: str) -> Any:
        if not self._sign:
            raise TendaConnectionError("No session key")
        key = self._sign.encode()
        if len(key) not in (16, 24, 32):
            raise TendaConnectionError(
                f"Session key has an unexpected length ({len(key)} bytes); "
                "this firmware may encrypt differently"
            )
        cipher = Cipher(algorithms.AES(key), modes.CBC(AES_IV))
        decryptor = cipher.decryptor()
        padded = decryptor.update(base64.b64decode(data)) + decryptor.finalize()
        unpadder = padding.PKCS7(128).unpadder()
        plain = unpadder.update(padded) + unpadder.finalize()
        return json.loads(plain.decode("utf-8", errors="replace"))

    # -- session ----------------------------------------------------------
    async def _check_login_allowed(self) -> None:
        """Ask the mesh (no login needed) whether a login attempt is safe.

        The web UI reads /goform/loginInfo before logging in. If the account
        is locked, or so few attempts are left that a failure could lock it,
        do not try.
        """
        try:
            async with self._session.get(
                f"{self._host}/goform/loginInfo",
                timeout=aiohttp.ClientTimeout(total=10),
                allow_redirects=False,
            ) as resp:
                text = await resp.text()
            info = (json.loads(text) or {}).get("loginInfo") or {}
        except (aiohttp.ClientError, TimeoutError) as err:
            raise TendaConnectionError(f"Cannot reach {self._host}: {err}") from err
        except (json.JSONDecodeError, AttributeError):
            _LOGGER.debug("loginInfo not readable on this firmware; skipping the lockout check")
            return
        if info.get("isLocked") in (True, 1, "1", "true"):
            raise TendaLockedError(
                f"Admin account locked by the mesh for {info.get('time', '?')} s"
            )
        left = _to_int(info.get("leftTimes"))
        if left is not None and 0 <= left < MIN_LOGIN_ATTEMPTS_LEFT:
            raise TendaAuthError(
                f"Only {left} login attempt(s) left before the mesh locks the account; "
                "not trying. Check the password."
            )

    async def _adopt_session(self) -> bool:
        """Reuse the session the mesh already holds for this address.

        Once an address is logged in, the mesh redirects further logins from it
        and its own web page reads the session keys from /goform/stokCfg instead.
        Do the same. Returns False when there is no session to reuse.
        """
        try:
            async with self._session.get(
                f"{self._host}/goform/stokCfg?rand={random.random()}",
                timeout=aiohttp.ClientTimeout(total=10),
                allow_redirects=False,
            ) as resp:
                text = await resp.text()
            cfg = (json.loads(text) or {}).get("stokCfg") or {}
        except (aiohttp.ClientError, TimeoutError) as err:
            raise TendaConnectionError(f"Cannot reach {self._host}: {err}") from err
        except (json.JSONDecodeError, AttributeError):
            return False
        sign, stok = cfg.get("sign") or None, cfg.get("stok") or None
        if not sign or not stok:
            return False
        self._sign, self._stok = sign, stok
        _LOGGER.debug("Reusing the mesh's existing session")
        return True

    async def login(self, adopt: bool = True) -> None:
        """Get a session: reuse the mesh's existing one, else log in."""
        if self._auth_refused:
            raise TendaAuthError("Password was refused earlier; waiting for a new one")
        if adopt and await self._adopt_session():
            return
        await self._check_login_allowed()
        body = {"userName": "admin", "password": _md5_upper(self._password)}
        try:
            async with self._session.post(
                f"{self._host}/login/Auth",
                json=body,
                headers={"Content-Type": "application/json;charset=utf-8"},
                timeout=aiohttp.ClientTimeout(total=15),
                allow_redirects=False,
            ) as resp:
                text = await resp.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise TendaConnectionError(f"Cannot reach {self._host}: {err}") from err

        try:
            answer = json.loads(text)
        except json.JSONDecodeError as err:
            # A redirect here means this address is already logged in.
            if await self._adopt_session():
                return
            raise TendaConnectionError(
                "The mesh redirected the login and offered no session to reuse "
                "(is someone signed in to its web page?)"
            ) from err
        if not isinstance(answer, dict):
            raise TendaConnectionError(f"Unexpected login answer: {text[:120]}")

        code = _to_int(answer.get("errCode"))
        if code != 0:
            # 1 = wrong password; 2/4/5 = locked or first-run setup pending in the web UI.
            # Never retry automatically: each failure counts towards the lockout.
            self._auth_refused = True
            raise TendaAuthError(f"Login refused (errCode {answer.get('errCode')})")
        self._sign = answer.get("sign") or None
        self._stok = answer.get("stok") or None
        if not self._sign or not self._stok:
            raise TendaConnectionError("Login answer had no sign/stok")

    async def get_modules(self, modules: list[str]) -> dict[str, Any]:
        """Read modules, logging in again once if the session expired."""
        for attempt in range(2):
            if not self._stok:
                # Second time round, the reused session did not work: log in afresh.
                await self.login(adopt=attempt == 0)
            url = (
                f"{self._host}/;stok={self._stok}/goform/getModules"
                f"?rand={random.random()}&modules={','.join(modules)}"
            )
            try:
                async with self._session.get(
                    url, timeout=aiohttp.ClientTimeout(total=15), allow_redirects=False
                ) as resp:
                    status = resp.status
                    text = await resp.text()
            except (aiohttp.ClientError, TimeoutError) as err:
                raise TendaConnectionError(f"Cannot reach {self._host}: {err}") from err

            answer: Any = None
            if status == 200:
                try:
                    answer = json.loads(text)
                except json.JSONDecodeError:
                    answer = None
            if isinstance(answer, dict):
                if isinstance(answer.get("data"), str):
                    try:
                        return self._decrypt(answer["data"])
                    except Exception as err:  # noqa: BLE001 - bad key means stale session
                        _LOGGER.debug("Decrypt failed, logging in again: %s", err)
                elif any(m in answer for m in modules):
                    return answer  # firmware that does not encrypt
            # HTML login page, redirect, or undecryptable: session expired
            _LOGGER.debug("Session expired (attempt %s), logging in again", attempt + 1)
            self._stok = None
            self._sign = None
        raise TendaConnectionError("Could not read data after logging in again")

    # -- data -------------------------------------------------------------
    async def fetch(self) -> MeshData:
        """Return the mesh nodes and every online client with its node."""
        answer = await self.get_modules(["deviceList"])
        device_list = answer.get("deviceList") or []
        nodes: dict[str, MeshNode] = {}
        clients: dict[str, MeshClient] = {}
        node_names: dict[str, str] = {}
        for node in device_list:
            sn = str(node.get("sn", ""))
            node_names[sn] = node.get("nodeName") or sn
            nodes[sn] = MeshNode(
                sn=sn, name=node_names[sn], node_type=str(node.get("nodeType", ""))
            )
        for node in device_list:
            for item in node.get("onlineList") or []:
                mac = str(item.get("mac", "")).lower()
                if not mac:
                    continue
                access = item.get("accessNode") or {}
                node_sn = str(access.get("sn") or node.get("sn", ""))
                client = MeshClient(
                    mac=mac,
                    hostname=item.get("hostname") or mac,
                    ip=item.get("ip", ""),
                    node_name=node_names.get(node_sn, node.get("nodeName", node_sn)),
                    node_sn=node_sn,
                    node_ip=access.get("ip", ""),
                    band=item.get("connectType", ""),
                    link_rate=_to_int(item.get("deviceRate")),
                    connected_seconds=_to_int(item.get("connectTime")),
                    raw=item,
                )
                clients[mac] = client
                if node_sn in nodes and mac not in nodes[node_sn].clients:
                    nodes[node_sn].clients.append(mac)
        return MeshData(nodes=nodes, clients=clients)
