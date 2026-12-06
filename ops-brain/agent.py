"""LLM investigator (Gemini function calling): reads metrics/logs through tools, then must call submit_plan with cited evidence and ranked allowed actions."""
import json, os
from google import genai
from google.genai import types
from common import SERVICES, audit, db, dk, prom, sample, svc_containers
from remediate import ACTIONS, submit_plan

MODEL = os.environ.get("MODEL", "gemini-3.5-flash-lite")
SYSTEM = f"""You are an SRE agent for a 3-service app: gateway -> orders -> payments -> postgres. An anomaly incident is open.
Investigate with the tools, find the ROOT CAUSE (the service that is actually faulty, not the ones merely slowed by it),
then call submit_plan. Cite concrete evidence: metric values and log lines. Rank 1-3 fixes best-first.
Allowed actions (nothing else exists): {json.dumps(ACTIONS)} on services {list(SERVICES)}.
Prefer low-risk actions first, but a restart cannot fix a bad release: if errors started right after a deploy to a bad tag, roll back the image. Dependency order matters: a slow downstream makes upstream latency high too."""

TOOLS = [
    {"name": "query_metrics", "description": "Run an instant PromQL query. Metrics: http_request_seconds_bucket/_count{service}, http_errors_total{service}.",
     "input_schema": {"type": "object", "properties": {"promql": {"type": "string"}}, "required": ["promql"]}},
    {"name": "get_logs", "description": "Last log lines of a service container.",
     "input_schema": {"type": "object", "properties": {"service": {"type": "string", "enum": list(SERVICES)}, "lines": {"type": "integer"}}, "required": ["service"]}},
    {"name": "current_stats", "description": "Current p95 latency, error rate, CPU %, memory MB for every service.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "deployments", "description": "Image tag each service is currently running (v1 = known good, bad = a broken release).",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "submit_plan", "description": "Final answer. Ends the investigation.",
     "input_schema": {"type": "object", "properties": {
         "root_cause": {"type": "string"}, "evidence": {"type": "array", "items": {"type": "string"}},
         "actions": {"type": "array", "description": "ranked best-first", "items": {"type": "object", "properties": {
             "action": {"type": "string", "enum": list(ACTIONS)}, "service": {"type": "string", "enum": list(SERVICES)}}, "required": ["action", "service"]}}},
         "required": ["root_cause", "evidence", "actions"]}},
]


def run_tool(name, a):
    if name == "query_metrics":
        return json.dumps(prom(a["promql"]))
    if name == "get_logs":
        c = next(c for c in dk.containers.list() if c.labels.get("com.docker.compose.service") == a["service"])
        lines = c.logs(tail=min(a.get("lines", 30), 100) + 50).decode(errors="replace").splitlines()
        # the fault injector's own access-log lines would hand the AI the answer, so they are hidden from it
        return "\n".join(l for l in lines if "/chaos/" not in l)[-4000:]
    if name == "deployments":
        return json.dumps({c.labels["com.docker.compose.service"]: c.attrs["Config"]["Image"] for c in svc_containers()})
    if name == "current_stats":
        return json.dumps({f"{s}.{m}": round(v, 3) for (s, m), v in sample().items()})


def investigate(iid):
    with db() as c:
        alerts = c.execute("select at,service,metric,value,zscore from alerts where incident_id=%s order by at limit 40", (iid,)).fetchall()
    contents = [types.Content(role="user", parts=[types.Part(text=f"Incident {iid} alerts (time, service, metric, value, z-score):\n" + "\n".join(map(str, alerts)))])]
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    cfg = types.GenerateContentConfig(system_instruction=SYSTEM, tools=[types.Tool(function_declarations=[
        types.FunctionDeclaration(name=t["name"], description=t["description"], parameters_json_schema=t["input_schema"]) for t in TOOLS])],
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
    audit(iid, "ai", "investigating", MODEL)
    for _ in range(10):
        r = client.models.generate_content(model=MODEL, contents=contents, config=cfg)
        contents.append(r.candidates[0].content)  # keep as-is (carries any thought signatures)
        results = []
        for call in r.function_calls or []:
            a = dict(call.args or {})
            if call.name == "submit_plan":
                return submit_plan(iid, a["root_cause"], list(a["evidence"]), [dict(x) for x in a["actions"]])
            audit(iid, "ai", "tool_call", f"{call.name} {json.dumps(a)}")
            try:
                out = run_tool(call.name, a)
            except Exception as e:
                out = f"error: {e!r}"
            results.append(types.Part.from_function_response(name=call.name, response={"result": out}))
        if not results:
            break
        contents.append(types.Content(role="user", parts=results))
    audit(iid, "ai", "gave_up", "no plan submitted")
