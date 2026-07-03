import asyncio, base64, time
from datetime import datetime
from typing import Set, Callable

# Connected dashboard send-functions
_senders: Set[Callable] = set()

# In-memory scan history — real data only, cleared on server restart
scan_history: list = []

def register(send_fn):   _senders.add(send_fn)
def unregister(send_fn): _senders.discard(send_fn)

async def _broadcast(payload: dict):
    import json
    dead = set()
    for fn in list(_senders):
        try:
            await fn(json.dumps(payload))
        except Exception:
            dead.add(fn)
    for fn in dead:
        _senders.discard(fn)

async def process_photo(raw_b64: str):
    import io
    from PIL import Image
    from core.gemini_client import analyze

    # Decode base64 → JPEG bytes
    try:
        _, data = raw_b64.split(",", 1) if "," in raw_b64 else ("", raw_b64)
        img = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=92)
        image_bytes = buf.getvalue()
    except Exception as e:
        await _broadcast({"type": "error", "message": f"Image decode failed: {e}"})
        return

    await _broadcast({"type": "processing"})

    t0     = time.perf_counter()
    loop   = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, analyze, image_bytes)
    ms     = round((time.perf_counter() - t0) * 1000)

    if "error" in result:
        await _broadcast({"type": "error", "message": result["error"]})
        return

    img_data = f"data:image/jpeg;base64,{base64.b64encode(image_bytes).decode()}"

    entry = {
        "name":        result["name"],
        "description": result["description"],
        "use":         result.get("use", ""),
        "color":       result["color"],
        "threejs_code":result["threejs_code"],
        "image":       img_data,
        "time":        datetime.now().strftime("%I:%M %p"),
        "date":        datetime.now().strftime("%b %d"),
    }
    scan_history.insert(0, entry)
    if len(scan_history) > 50:
        scan_history.pop()

    await _broadcast({
        "type":         "identified",
        "name":         result["name"],
        "description":  result["description"],
        "use":          result.get("use", ""),
        "color":        result["color"],
        "threejs_code": result["threejs_code"],
        "image":        img_data,
        "history":      scan_history[:20],
    })
