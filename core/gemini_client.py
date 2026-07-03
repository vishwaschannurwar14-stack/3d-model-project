import os, re, json, io, base64
from PIL import Image

_API_KEY = os.environ.get("GROQ_API_KEY", "")
_client  = None

def _get_client():
    global _client
    if _client is None:
        from groq import Groq
        _client = Groq(api_key=_API_KEY)
    return _client

# ── Convert structured JSON plan → guaranteed-valid Three.js code ──────────────
def _parts_to_code(parts: list) -> str:
    lines = ["const g = new THREE.Group();"]
    for i, p in enumerate(parts):
        t       = str(p.get("type","box")).lower().strip()
        w       = float(p.get("w", 1))
        h       = float(p.get("h", 1))
        d       = float(p.get("d", w))
        x       = float(p.get("x", 0))
        y       = float(p.get("y", 0))
        z       = float(p.get("z", 0))
        rx      = float(p.get("rx", 0))
        ry      = float(p.get("ry", 0))
        rz      = float(p.get("rz", 0))
        color   = str(p.get("color","#888888"))
        if not re.match(r'^#[0-9a-fA-F]{3,6}$', color):
            color = "#888888"
        metal   = min(1.0, max(0.0, float(p.get("metalness", 0.1))))
        rough   = min(1.0, max(0.0, float(p.get("roughness", 0.5))))

        if t == "sphere":
            geo = f"new THREE.SphereGeometry({w:.3f},32,24)"
        elif t == "cylinder":
            rt = float(p.get("rtop",  w))
            rb = float(p.get("rbottom", w))
            geo = f"new THREE.CylinderGeometry({rt:.3f},{rb:.3f},{h:.3f},24)"
        elif t == "cone":
            geo = f"new THREE.ConeGeometry({w:.3f},{h:.3f},24)"
        elif t == "torus":
            tube = float(p.get("tube", max(0.05, h)))
            geo = f"new THREE.TorusGeometry({w:.3f},{tube:.3f},16,64)"
        elif t == "capsule":
            geo = f"new THREE.CapsuleGeometry({w:.3f},{h:.3f},8,16)"
        elif t == "ring":
            inner = max(0.01, float(p.get("inner", w * 0.55)))
            geo = f"new THREE.RingGeometry({inner:.3f},{w:.3f},32)"
        else:  # box
            geo = f"new THREE.BoxGeometry({w:.3f},{h:.3f},{d:.3f})"

        mat  = (f"new THREE.MeshStandardMaterial({{color:'{color}',"
                f"metalness:{metal:.2f},roughness:{rough:.2f}}})")
        var  = f"m{i}"
        lines.append(f"const {var}=new THREE.Mesh({geo},{mat});")
        lines.append(f"{var}.position.set({x:.3f},{y:.3f},{z:.3f});")
        if abs(rx) > 0.001 or abs(ry) > 0.001 or abs(rz) > 0.001:
            lines.append(f"{var}.rotation.set({rx:.4f},{ry:.4f},{rz:.4f});")
        lines.append(f"{var}.castShadow=true;{var}.receiveShadow=true;g.add({var});")

    lines.append("return g;")
    return "\n".join(lines)

# ── Main analysis entry point ───────────────────────────────────────────────────
def analyze(image_bytes: bytes) -> dict:
    if not _API_KEY:
        return {"error": "API key not set"}

    client = _get_client()

    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    b64 = base64.b64encode(buf.getvalue()).decode()

    # ── Step 1: vision — identify object ───────────────────────────────────────
    try:
        r1 = client.chat.completions.create(
            model="meta-llama/llama-4-scout-17b-16e-instruct",
            messages=[{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                {"type": "text", "text":
                    'Identify the main object in this image. '
                    'Reply with JSON only, no markdown, no explanation:\n'
                    '{"name":"specific object name","description":"2-sentence physical description: '
                    'overall shape, major sub-parts, proportions, distinctive features",'
                    '"use":"one sentence on what it is used for","color":"#hexcolor of dominant surface"}'}
            ]}],
            max_tokens=350,
        )
        raw = r1.choices[0].message.content.strip()
        raw = re.sub(r'^```[a-zA-Z]*\s*', '', raw)
        raw = re.sub(r'\s*```$', '', raw).strip()
        info = json.loads(raw)
    except Exception as e:
        info = {"name": "object", "description": str(e), "use": "", "color": "#0d9488"}

    name  = info.get("name",  "object").strip()
    desc  = info.get("description", "").strip()
    use   = info.get("use",   "").strip()
    color = info.get("color", "#0d9488").strip()
    if not re.match(r'^#[0-9a-fA-F]{3,6}$', color):
        color = "#0d9488"

    # ── Step 2: plan geometry as structured JSON parts ─────────────────────────
    plan_prompt = f"""You are an expert 3D artist. Build a detailed, RECOGNISABLE 3D model of: {name}
Description: {desc}
Primary color: {color}

Return ONLY a JSON array of parts (no markdown, no commentary). Each part object has these fields:
  "name"       short label
  "type"       ONE of: box | sphere | cylinder | cone | torus | capsule | ring
  "w"          width / radius (sphere, cylinder, cone, torus outer-R, ring outer-R)
  "h"          height / torus tube-R / capsule length
  "d"          depth (BOX ONLY — omit for all other types)
  "x","y","z"  world-space center (Y is UP; model sits above y=0)
  "rx","ry","rz" Euler rotation in radians (omit if 0)
  "color"      hex string for THIS part
  "metalness"  0.0–1.0
  "roughness"  0.0–1.0

GEOMETRY SELECTION — pick the shape that MATCHES the real part, not always "box":
  sphere   → ball, dome, round button, eye, lens, knob, rounded end-cap
  cylinder → cup body, can, wheel, barrel, pen, tube, handle grip, column, bolt head
  cone     → pointed tip, funnel, pyramid, ice-cream scoop (upside-down), hat brim
  torus    → ring handle, steering wheel arc, donut, circular frame, bracelet
  capsule  → rounded rod, eraser, rounded battery, pill
  ring     → flat disc-frame, plate rim, washer
  box      → flat slab, screen, rectangular panel, book, wall, flat lid — NOT for round things

RULES:
1. 10–14 parts minimum. The assembled shape MUST be recognisable as {name}, NOT a generic box.
2. BAD example: every part is type "box". That gives a Minecraft blob — forbidden.
3. Scale so the tallest / longest axis spans 1.5–3.0 units.
4. Parts must fit together with no gaps or float. Stack them properly.
5. Each visible sub-component gets its own part with its own realistic color & material.
   (e.g. a phone: dark glass screen + aluminium frame + glass back + camera bump + button)
6. Metals: metalness 0.7–1.0, roughness 0.1–0.3. Plastic: metalness 0.0, roughness 0.4–0.6.
   Glass: metalness 0.0, roughness 0.05. Wood: metalness 0.0, roughness 0.7.

EXAMPLE ONLY — for a coffee mug (do NOT copy; design for {name}):
[
  {{"name":"body","type":"cylinder","w":0.44,"h":0.88,"x":0,"y":0.44,"z":0,"color":"{color}","metalness":0.05,"roughness":0.45}},
  {{"name":"handle","type":"torus","w":0.25,"h":0.055,"x":0.56,"y":0.44,"z":0,"rx":1.5708,"color":"{color}","metalness":0.05,"roughness":0.45}},
  {{"name":"inner_rim","type":"cylinder","w":0.40,"h":0.04,"x":0,"y":0.90,"z":0,"color":"#ffffffaa","metalness":0.0,"roughness":0.1}},
  {{"name":"base","type":"cylinder","w":0.36,"h":0.04,"x":0,"y":0.02,"z":0,"color":"#8a6a40","metalness":0.05,"roughness":0.5}}
]

Now output the JSON array for: {name}"""

    try:
        r2 = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": plan_prompt}],
            max_tokens=2500,
        )
        raw2 = r2.choices[0].message.content.strip()
        raw2 = re.sub(r'^```[a-zA-Z]*\s*', '', raw2)
        raw2 = re.sub(r'\s*```$', '', raw2).strip()
        m = re.search(r'\[[\s\S]*\]', raw2)
        if m:
            raw2 = m.group(0)
        parts = json.loads(raw2)
        if not isinstance(parts, list) or len(parts) == 0:
            raise ValueError("empty parts list")
        code = _parts_to_code(parts)
    except Exception:
        code = (
            f"const g=new THREE.Group();"
            f"const m0=new THREE.Mesh(new THREE.SphereGeometry(1.2,32,32),"
            f"new THREE.MeshStandardMaterial({{color:'{color}',roughness:0.4}}));"
            f"m0.castShadow=true;m0.receiveShadow=true;g.add(m0);return g;"
        )

    return {"name": name, "description": desc, "use": use,
            "color": color, "threejs_code": code}

def is_ready() -> bool:
    return bool(_API_KEY)
