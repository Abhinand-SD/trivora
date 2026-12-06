# Third-party components

Licences are as commonly published by each project; check them before redistributing.

| Component | Used for | Licence |
|---|---|---|
| Docker Engine and Compose | Run and manage everything; the executor drives it | Apache-2.0 |
| Docker SDK for Python (`docker`) | Restart, recreate and isolate containers; container stats | Apache-2.0 |
| Prometheus | Metrics storage and queries | Apache-2.0 |
| cAdvisor | Container metrics (deployed; CPU and memory come from the Docker API instead) | Apache-2.0 |
| PostgreSQL 16 | Incident, action and audit storage; the demo app's database | PostgreSQL Licence |
| FastAPI, Uvicorn | Target app and ops brain web servers | MIT, BSD-3 |
| httpx | HTTP client | BSD-3 |
| prometheus-client | Metrics from the target app | Apache-2.0 |
| psycopg 3 | Postgres driver | LGPL-3.0 |
| pydantic | Request validation | MIT |
| google-genai | Gemini API client | Apache-2.0 |
| Gemini API | The LLM used by the investigator (a hosted service, needs a key) | Google API terms |
| Next.js, React | Dashboard | MIT |
| Schibsted Grotesk | Dashboard and video typeface, loaded through `next/font` | SIL Open Font Licence 1.1 |
| BusyBox | Traffic generator container | GPL-2.0 |
| Python 3.12, Node 22 base images | Runtime images | PSF, MIT |

Everything else (detector, correlation, risk gate, executor, verifier, dashboard, harness) was written for this project.
