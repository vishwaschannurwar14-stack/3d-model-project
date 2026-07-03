import io, base64, socket
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, RedirectResponse
import qrcode

_LOCAL_IP = "127.0.0.1"
_QR_B64   = ""
_CAM_URL  = ""

def _get_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]; s.close(); return ip
    except:
        return "127.0.0.1"

def _make_qr(url: str) -> str:
    img = qrcode.make(url)
    buf = io.BytesIO(); img.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()

def _render(path: str, **kw) -> str:
    with open(path, encoding="utf-8") as f:
        html = f.read()
    for k, v in kw.items():
        html = html.replace("{{" + k + "}}", str(v))
    return html

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _LOCAL_IP, _QR_B64, _CAM_URL
    _LOCAL_IP = _get_ip()
    _CAM_URL  = f"http://{_LOCAL_IP}:8000/camera"
    _QR_B64   = _make_qr(_CAM_URL)
    print(f"\n  Dashboard : http://localhost:8000")
    print(f"  Camera    : {_CAM_URL}\n")
    yield

app = FastAPI(lifespan=lifespan)

# ── Pages ──────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
def root():
    return RedirectResponse("/scan")

@app.get("/scan", response_class=HTMLResponse)
def scan():
    return _render("templates/dashboard.html",
                   LOCAL_IP=_LOCAL_IP, QR_B64=_QR_B64, CAMERA_URL=_CAM_URL)

@app.get("/camera", response_class=HTMLResponse)
def camera():
    return _render("templates/camera.html", LOCAL_IP=_LOCAL_IP)

@app.get("/connect", response_class=HTMLResponse)
def connect():
    return _render("templates/connect.html",
                   LOCAL_IP=_LOCAL_IP, QR_B64=_QR_B64, CAMERA_URL=_CAM_URL)

@app.post("/api/history/delete")
async def delete_history(payload: dict):
    import core.processor as proc
    i = payload.get("index", -1)
    if 0 <= i < len(proc.scan_history):
        proc.scan_history.pop(i)
    return {"ok": True}

@app.get("/api/status")
def status():
    from core.gemini_client import is_ready
    import core.processor as proc
    return {"gemini_ready": is_ready(), "history": len(proc.scan_history)}

# ── WebSockets ─────────────────────────────────────────────────────────────────

@app.websocket("/ws/frames")
async def ws_frames(ws: WebSocket):
    await ws.accept()
    import asyncio, core.processor as proc
    try:
        async for msg in ws.iter_json():
            if msg.get("photo"):
                asyncio.create_task(proc.process_photo(msg.get("frame", "")))
    except WebSocketDisconnect:
        pass

@app.websocket("/ws/dashboard")
async def ws_dashboard(ws: WebSocket):
    await ws.accept()
    import json, core.processor as proc

    async def send(text: str):
        await ws.send_text(text)

    proc.register(send)

    # Send current history immediately on connect
    await ws.send_text(json.dumps({
        "type":    "history",
        "history": proc.scan_history[:20],
    }))

    try:
        async for _ in ws.iter_text():
            pass
    except WebSocketDisconnect:
        pass
    finally:
        proc.unregister(send)
