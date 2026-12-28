import os, json, ssl, socket, base64, hashlib, struct, time
from urllib.parse import urlparse

APP_ID = os.getenv("DERIV_APP_ID", "1089")
TOKEN = os.getenv("DERIV_TOKEN", "")
SYMBOL = os.getenv("SYMBOL", "R_100")
STAKE = float(os.getenv("STAKE", "1"))

class WS:
    def __init__(self, url):
        u = urlparse(url)
        self.sock = ssl.create_default_context().wrap_socket(
            socket.create_connection((u.hostname, 443), timeout=20),
            server_hostname=u.hostname
        )
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f"GET {u.path}?{u.query} HTTP/1.1\r\n"
            f"Host: {u.hostname}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
            "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36\r\n"
            "Origin: https://app.deriv.com\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            resp += self.sock.recv(4096)
        if b"101" not in resp.split(b"\r\n")[0]:
            raise RuntimeError(resp.decode(errors="ignore")[:500])
        self.buf = resp.split(b"\r\n\r\n", 1)[1]

    def send(self, obj):
        data = json.dumps(obj).encode()
        mask = os.urandom(4)
        header = bytearray([0x81])
        if len(data) < 126:
            header.append(0x80 | len(data))
        elif len(data) < 65536:
            header.append(0x80 | 126); header += struct.pack(">H", len(data))
        else:
            header.append(0x80 | 127); header += struct.pack(">Q", len(data))
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes(header) + mask + masked)

    def recv(self):
        def read(n):
            while len(self.buf) < n:
                chunk = self.sock.recv(4096)
                if not chunk: raise RuntimeError("Connection closed")
                self.buf += chunk
            out, self.buf = self.buf[:n], self.buf[n:]
            return out
        payload = b""
        while True:
            b1, b2 = read(2)
            fin, length = b1 & 0x80, b2 & 0x7f
            if length == 126: length = struct.unpack(">H", read(2))[0]
            elif length == 127: length = struct.unpack(">Q", read(8))[0]
            if b2 & 0x80: read(4)
            payload += read(length)
            if fin: return json.loads(payload.decode())

    def call(self, obj):
        self.send(obj)
        while True:
            msg = self.recv()
            if "error" in msg:
                raise RuntimeError(msg["error"].get("message", msg))
            return msg

def ema(values, period):
    k = 2 / (period + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out

def main():
    ws = WS(f"wss://ws.derivws.com/websockets/v3?app_id={APP_ID}")
    print("Connected to Deriv")

    if TOKEN:
        auth = ws.call({"authorize": TOKEN})
        print("Authorized:", auth["authorize"].get("loginid"), auth["authorize"].get("balance"))
    else:
        print("No DERIV_TOKEN secret, signal only mode")

    data = ws.call({
        "ticks_history": SYMBOL, "count": 100, "end": "latest",
        "style": "candles", "granularity": 60
    })
    closes = [float(c["close"]) for c in data["candles"]]
    fast, slow = ema(closes, 9), ema(closes, 21)
    print(f"{SYMBOL} price={closes[-1]} EMA9={fast:.4f} EMA21={slow:.4f}")

    contract = "CALL" if fast > slow else "PUT"
    print("Signal:", contract)

    if not TOKEN:
        return

    proposal = ws.call({
        "proposal": 1, "amount": STAKE, "basis": "stake",
        "contract_type": contract, "currency": "USD",
        "duration": 5, "duration_unit": "t", "symbol": SYMBOL
    })["proposal"]
    print("Proposal:", proposal["id"], proposal.get("ask_price"))

    buy = ws.call({"buy": proposal["id"], "price": proposal["ask_price"]})
    print("Bought:", buy["buy"].get("contract_id"), "balance:", buy["buy"].get("balance_after"))

if __name__ == "__main__":
    main()
