import os, json, ssl, socket, base64, struct
from urllib.parse import urlparse

SYMBOL = os.getenv("SYMBOL", "R_100")

class WS:
    def __init__(self, url):
        u = urlparse(url)
        self.sock = ssl.create_default_context().wrap_socket(
            socket.create_connection((u.hostname, 443), timeout=20),
            server_hostname=u.hostname)
        key = base64.b64encode(os.urandom(16)).decode()
        path = u.path + (f"?{u.query}" if u.query else "")
        req = (f"GET {path} HTTP/1.1\r\nHost: {u.hostname}\r\n"
               "Upgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
               "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36\r\n"
               "Origin: https://app.deriv.com\r\n\r\n")
        self.sock.sendall(req.encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            resp += self.sock.recv(4096)
        if b" 101 " not in resp.split(b"\r\n")[0]:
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
            fin, opcode, length = b1 & 0x80, b1 & 0x0f, b2 & 0x7f
            if length == 126: length = struct.unpack(">H", read(2))[0]
            elif length == 127: length = struct.unpack(">Q", read(8))[0]
            if b2 & 0x80: read(4)
            data = read(length)
            if opcode == 9:  # ping, ignore
                continue
            payload += data
            if fin:
                return json.loads(payload.decode())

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
    ws = WS("wss://api.derivws.com/trading/v1/options/ws/public")
    print("Connected to Deriv public endpoint")
    data = ws.call({"ticks_history": SYMBOL, "count": 100, "end": "latest",
                    "style": "candles", "granularity": 60})
    closes = [float(c["close"]) for c in data["candles"]]
    fast, slow = ema(closes, 9), ema(closes, 21)
    print(f"{SYMBOL} price={closes[-1]} EMA9={fast:.4f} EMA21={slow:.4f}")
    print("Signal:", "CALL" if fast > slow else "PUT")

if __name__ == "__main__":
    main()
