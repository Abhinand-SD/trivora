"""One small app image run as gateway, orders or payments (SERVICE env). Chain: gateway -> orders -> payments -> postgres."""
import asyncio, os, sys, threading, time
import httpx
from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

SERVICE = os.environ["SERVICE"]
UPSTREAM = os.environ.get("UPSTREAM")  # base URL of next service in the chain
VERSION = os.environ.get("VERSION", "v1")
BROKEN = VERSION == "bad"  # the "bad deploy": this version fails every request

app = FastAPI()
LAT = Histogram("http_request_seconds", "request latency", ["service"])
ERR = Counter("http_errors_total", "5xx responses", ["service"])
state = {"latency_ms": 0, "leak": []}
ERR.labels(SERVICE)  # expose error_total=0 from boot; a series that first appears mid-incident would become the detector's baseline


def burn(seconds):  # CPU hog: busy loop on a thread so the event loop stays alive
    end = time.time() + seconds
    while time.time() < end:
        pass


@app.get("/work")
async def work():
    t0 = time.time()
    try:
        if BROKEN:
            raise RuntimeError(f"{SERVICE} {VERSION}: startup config missing")
        await asyncio.sleep(state["latency_ms"] / 1000)
        if UPSTREAM:
            async with httpx.AsyncClient(timeout=10) as c:
                r = await c.get(f"{UPSTREAM}/work")
                r.raise_for_status()
        elif os.environ.get("DATABASE_URL"):
            import psycopg
            with psycopg.connect(os.environ["DATABASE_URL"]) as db:
                db.execute("select 1")
        return {"service": SERVICE, "version": VERSION}
    except Exception as e:
        ERR.labels(SERVICE).inc()
        print(f'{{"service":"{SERVICE}","level":"error","msg":"{e}"}}', flush=True)
        return Response(status_code=502)
    finally:
        LAT.labels(SERVICE).observe(time.time() - t0)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# --- fault injection (used by injector/inject.py) ---
@app.post("/chaos/cpu")
def chaos_cpu(seconds: int = 60, threads: int = 2):
    for _ in range(threads):
        threading.Thread(target=burn, args=(seconds,), daemon=True).start()
    return {"cpu_hog": seconds}


@app.post("/chaos/latency")
def chaos_latency(ms: int = 1500):
    state["latency_ms"] = ms
    return {"latency_ms": ms}


@app.post("/chaos/leak")
def chaos_leak(mb: int = 50):
    state["leak"].append(bytearray(mb * 1024 * 1024))
    return {"leaked_mb": sum(len(b) for b in state["leak"]) // 2**20}


@app.post("/chaos/crash")
def chaos_crash():
    threading.Timer(0.2, lambda: os._exit(1)).start()
    return {"crashing": True}
