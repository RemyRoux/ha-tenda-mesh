"""A fake Tenda Mesh web server speaking the real HTTP protocol, for tests."""
import base64, hashlib, json
from aiohttp import web
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

IV = b"EU5H62G9ICGRNI43"
PASSWORD = "correct horse"
SIGN = "0123456789abcdef"
DEVICE_LIST = {"deviceList": [
    {"nodeName": "Controller", "nodeType": "controller", "sn": "SN1", "onlineList": [
        {"ip": "192.168.1.10", "mac": "AA:AA:AA:AA:AA:01", "hostname": "Laptop", "connectType": "5G",
         "deviceRate": 866, "connectTime": "100", "accessNode": {"ip": "192.168.1.2", "sn": "SN1"}}]},
    {"nodeName": "Hall", "nodeType": "agent", "sn": "SN2", "onlineList": [
        {"ip": "192.168.1.20", "mac": "aa:aa:aa:aa:aa:02", "hostname": "Front door", "connectType": "2.4G",
         "deviceRate": 65, "connectTime": "5", "accessNode": {"ip": "192.168.1.3", "sn": "SN2"}}]}]}

def enc(obj, sign=SIGN):
    p = padding.PKCS7(128).padder(); d = p.update(json.dumps(obj).encode()) + p.finalize()
    e = Cipher(algorithms.AES(sign.encode()), modes.CBC(IV)).encryptor()
    return base64.b64encode(e.update(d) + e.finalize()).decode()

class Fake:
    def __init__(self):
        self.logins = 0; self.failed_logins = 0; self.left = 5; self.locked = False
        self.stok = None; self.expire_next = False; self.sign = SIGN
        self.app = web.Application()
        self.app.router.add_get("/goform/loginInfo", self.login_info)
        self.app.router.add_post("/login/Auth", self.auth)
        self.app.router.add_get("/{stok}/goform/getModules", self.modules)

    async def login_info(self, req):
        return web.json_response({"loginInfo": {"isLocked": self.locked, "time": 300 if self.locked else 0,
                                                "leftTimes": self.left, "isLimit": False}})

    async def auth(self, req):
        body = await req.json()
        if body.get("password") != hashlib.md5(PASSWORD.encode()).hexdigest().upper():
            self.failed_logins += 1; self.left -= 1
            return web.json_response({"errCode": 1})
        self.logins += 1; self.stok = f"stok{self.logins}"
        return web.json_response({"errCode": 0, "sign": self.sign, "stok": self.stok})

    async def modules(self, req):
        if self.expire_next or req.match_info["stok"] != f";stok={self.stok}":
            self.expire_next = False
            return web.Response(text="<html>login</html>", content_type="text/html")
        return web.json_response({"data": enc(DEVICE_LIST, self.sign)})
