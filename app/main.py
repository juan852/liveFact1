# FastAPI backend + static vanilla JS UI; no Node build required
import asyncio, os, time, glob, uuid, subprocess, tempfile
from typing import List, Optional, Set
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

class Evidence(BaseModel):
    source: str
    title: Optional[str] = None
    url: Optional[str] = None
    supports: Optional[bool] = None
    note: Optional[str] = None

class Claim(BaseModel):
    id: str
    t: str
    speaker: str
    raw: str
    norm: Optional[str] = None
    verdict: Optional[str] = None
    confidence: Optional[str] = None
    topic: Optional[str] = None
    evidence: Optional[list[Evidence]] = None
    why: Optional[str] = None

class StartReq(BaseModel):
    url: str
    auto_verdict: Optional[bool] = True
    human_in_loop: Optional[bool] = True

app = FastAPI(title="LiveFact PyOnly", version="0.1")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

CLAIMS: List[Claim] = []
ACTIVE_SOCKETS: Set[WebSocket] = set()
STREAM_TASK: Optional[asyncio.Task] = None
STREAM_URL: Optional[str] = None

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")

@app.get("/health")
def health():
    return {"ok": True, "claims": len(CLAIMS), "running": STREAM_TASK is not None and not STREAM_TASK.done()}

@app.get("/claims")
def list_claims():
    return [c.model_dump() for c in CLAIMS[-200:]][::-1]

@app.post("/claims")
async def create_claim(c: Claim):
    CLAIMS.append(c)
    for ws in list(ACTIVE_SOCKETS):
        try: await ws.send_json({"type":"claim","data":c.model_dump()})
        except Exception:
            try: ACTIVE_SOCKETS.remove(ws)
            except KeyError: pass
    return c

@app.websocket("/ws/claims")
async def ws_claims(ws: WebSocket):
    await ws.accept()
    ACTIVE_SOCKETS.add(ws)
    try:
        await ws.send_json({"type":"hello","count":len(CLAIMS)})
        for c in CLAIMS[-40:]:
            await ws.send_json({"type":"claim","data":c.model_dump()})
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        ACTIVE_SOCKETS.discard(ws)

@app.get("/stream")
def get_stream():
    return {"url": STREAM_URL, "running": STREAM_TASK is not None and not STREAM_TASK.done()}

@app.post("/stream/start")
async def start_stream(req: StartReq):
    global STREAM_TASK, STREAM_URL
    STREAM_URL = req.url
    if STREAM_TASK and not STREAM_TASK.done():
        STREAM_TASK.cancel()
    STREAM_TASK = asyncio.create_task(ingest_loop(req.url))
    return {"ok": True}

@app.post("/stream/stop")
async def stop_stream():
    global STREAM_TASK, STREAM_URL
    if STREAM_TASK and not STREAM_TASK.done():
        STREAM_TASK.cancel()
        STREAM_TASK = None
    STREAM_URL = None
    return {"ok": True}

async def ingest_loop(url: str):
    from faster_whisper import WhisperModel
    tmpdir = tempfile.mkdtemp(prefix="lf_pyonly_")
    outpat = os.path.join(tmpdir, "chunk_%05d.wav")
    try:
        media_url = subprocess.check_output(["yt-dlp", "-f", "bestaudio", "-g", url], text=True).strip().splitlines()[-1]
    except Exception:
        media_url = url
    ffmpeg_cmd = [
        "ffmpeg", "-nostdin", "-re", "-i", media_url,
        "-vn", "-ac", "1", "-ar", "16000",
        "-f", "segment", "-segment_time", "3", "-reset_timestamps", "1",
        outpat,
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    model = WhisperModel(os.getenv("WHISPER_MODEL","small"), device="cpu", compute_type="int8")
    seen = set()
    try:
        while True:
            await asyncio.sleep(1.0)
            files = sorted(glob.glob(os.path.join(tmpdir, "chunk_*.wav")))
            new_files = [f for f in files if f not in seen]
            for f in new_files:
                seen.add(f)
                segments, _ = model.transcribe(f, language="es", vad_filter=True)
                text = " ".join(s.text.strip() for s in segments).strip()
                if text:
                    t = time.strftime('%H:%M:%S', time.gmtime(len(seen)*3))
                    for ws in list(ACTIVE_SOCKETS):
                        try: await ws.send_json({"type":"caption","data":{"t":t,"text":text,"speaker":"Orador"}})
                        except Exception:
                            try: ACTIVE_SOCKETS.remove(ws)
                            except KeyError: pass
                    low = text.lower()
                    verdict = why = None
                    topic = "General"
                    if "inflación" in low or "%" in low or "por ciento" in low: topic = "Economía"
                    if "vet" in low or "decreto" in low or "ley" in low: topic = "Legal/Administrativo"
                    if any(k in low for k in ["inflación", "por ciento", "%"]):
                        verdict, why = "UNVERIFIABLE", "Falta cotejar contra fuente oficial."
                    elif any(k in low for k in ["vet", "decreto", "ley"]):
                        verdict, why = "UNVERIFIABLE", "Requiere Boletín Oficial."
                    if verdict:
                        c = Claim(id=str(uuid.uuid4()), t=t, speaker="Orador", raw=text, norm=text,
                                  verdict=verdict, confidence="LOW", topic=topic, evidence=[], why=why)
                        CLAIMS.append(c)
                        for ws in list(ACTIVE_SOCKETS):
                            try: await ws.send_json({"type":"claim","data":c.model_dump()})
                            except Exception:
                                try: ACTIVE_SOCKETS.remove(ws)
                                except KeyError: pass
    except asyncio.CancelledError:
        pass
    finally:
        try: proc.terminate()
        except Exception: pass

@app.get("/index.html", include_in_schema=False)
def idx():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))
