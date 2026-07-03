# AI 3D Room Scanner

Turn phone camera photos into a live 3D scene. A FastAPI backend estimates depth from each photo using MiDaS, converts it to a point cloud, and streams it to a Three.js dashboard in the browser in real time.

## How it works

1. Open the dashboard on your computer — it shows a QR code.
2. Scan the QR code with your phone to open the camera page.
3. Capture a photo on your phone and send it.
4. The server runs MiDaS depth estimation on the photo, builds a 3D point cloud, and pushes it to the dashboard over a WebSocket.
5. The dashboard renders the growing scene live with Three.js.

## Requirements

- Python 3.10+
- Google Chrome (recommended, for camera access and the dashboard app window)
- A phone and computer on the same Wi-Fi network

## Quick start (Windows)

Double-click **`run.bat`**. It will:

- Find Python and create a virtual environment (first run only)
- Install dependencies
- Start the server
- Open the dashboard in Chrome automatically

Then scan the QR code shown on the dashboard with your phone to start scanning.

### Manual setup

```bash
python -m venv venv
venv\Scripts\pip install -r requirements.txt
venv\Scripts\python launch.py
```

## Optional: AI object recognition

Some features use [Groq](https://console.groq.com/) to turn a scan into labeled 3D objects. To enable this, copy `.env.example` to `.env` and add your own Groq API key:

```
GROQ_API_KEY=your-groq-api-key-here
```

Without a key, the app still runs — depth scanning and the point-cloud viewer work independently of Groq.

## Project structure

```
main.py               FastAPI app, routes, WebSockets
launch.py             Smart launcher: starts uvicorn, waits for it, opens Chrome
core/
  depth.py            MiDaS depth estimation
  pointcloud.py       Depth map -> 3D point cloud
  processor.py        Frame processing pipeline + scan history
  gemini_client.py     Groq-based object/scene labeling
templates/
  dashboard.html       Live 3D viewer (Three.js)
  camera.html          Phone camera capture page
  connect.html          Phone connection / QR help page
run.bat               One-click setup + launch for Windows
```

## Phone camera over HTTP (Android Chrome, one-time setup)

Camera access normally requires HTTPS. To allow it over your local network:

1. On your phone, open Chrome and go to `chrome://flags`
2. Search for **"Insecure origins treated as secure"**
3. Enable it and paste your camera URL (shown in the dashboard/console) into the box
4. Tap **Relaunch**
5. Scan the QR code again and allow camera access
