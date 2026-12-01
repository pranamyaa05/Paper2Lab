"""Compare Gemini 3.8 Flash and an installed Qwen3-VL-4B without app caching or retries."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.agents.reconstruction import prepare_image
from app.core.config import settings
from app.core.gemini import API, provider_error

GEMINI = "gemini-3.8-flash"
OLLAMA = "qwen3-vl:4b"
OLLAMA_API = "http://127.0.0.1:11434"
PROMPT = """Read the attached scientific diagram and return the requested JSON.
List only shown components and materials. Use these canonical kinds when applicable:
ac_source, battery, resistor, inductor, ammeter, voltmeter, beaker, water.
Use a unique id for each component. Electrical components at this level each have
two terminals named p and n. Assign them consistently in the drawing. Physical
containers and materials have an empty terminals array.
Describe each distinct electrical node as one wire connection, listing all its
terminals in one endpoints array as componentId:terminal. Include explicit
junctions. Treat sharing a wire as connectivity, never treat a component as a
wire. For containment, use one contains connection with the container's
component ID first and the contents' ID second. No other relations are needed.
Use scientific_meaning to explain the observed circuit operation or apparatus.
List real uncertainty, including relevant unprinted values. Do not invent values,
connections, reactions or components. Do not generate code."""


class Component(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    kind: str
    terminals: list[str]


class Connection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["wire", "contains"]
    endpoints: list[str]


class Reading(BaseModel):
    model_config = ConfigDict(extra="forbid")
    components: list[Component]
    connections: list[Connection]
    scientific_meaning: str
    uncertainty: list[str]


EXPECTED = {
    "printed": {
        "kinds": ["ac_source", "resistor", "inductor"],
        "wire": [("ac_source", "resistor"), ("inductor", "resistor"), ("ac_source", "inductor")],
        "contains": [],
    },
    "sketch": {
        "kinds": ["battery", "ammeter", "resistor", "voltmeter"],
        "wire": [("ammeter", "battery"), ("ammeter", "resistor", "voltmeter"), ("battery", "resistor", "voltmeter")],
        "contains": [],
    },
    "chemistry": {"kinds": ["beaker", "water"], "wire": [], "contains": [("beaker", "water")]},
}


def score(label: str, reading: Reading) -> dict:
    expected = EXPECTED[label]
    kinds = Counter(part.kind for part in reading.components)
    expected_kinds = Counter(expected["kinds"])
    parts = {part.id: part for part in reading.components}
    endpoint_counts = Counter(end for link in reading.connections if link.type == "wire" for end in link.endpoints)
    terminals = {f"{part.id}:{term}" for part in reading.components for term in part.terminals}
    issues = []
    if len(parts) != len(reading.components):
        issues.append("Duplicate component IDs")
    for part in reading.components:
        target = set() if part.kind in ("beaker", "water") else {"p", "n"}
        if set(part.terminals) != target or len(part.terminals) != len(target):
            issues.append(f"{part.id} has incorrect terminal declarations")
    for endpoint in sorted(terminals | endpoint_counts.keys()):
        if endpoint not in terminals:
            issues.append(f"{endpoint} is undeclared")
        elif endpoint_counts[endpoint] != 1:
            issues.append(f"{endpoint} belongs to {endpoint_counts[endpoint]} wire nodes")
    actual = {"wire": Counter(), "contains": Counter()}
    for link in reading.connections:
        if link.type == "wire":
            ids = [end.split(":", 1)[0] for end in link.endpoints]
            valid = len(ids) >= 2 and len(set(ids)) == len(ids) and all(
                end in terminals and endpoint_counts[end] == 1 for end in link.endpoints
            )
        else:
            ids = link.endpoints
            valid = len(ids) == 2 and ids[0] != ids[1]
        if not valid or any(key not in parts for key in ids):
            issues.append(f"Invalid {link.type} connection: {', '.join(link.endpoints)}")
            continue
        group = [parts[key].kind for key in ids]
        actual[link.type][tuple(sorted(group) if link.type == "wire" else group)] += 1
    return {
        "missing_components": list((expected_kinds - kinds).elements()),
        "extra_components": list((kinds - expected_kinds).elements()),
        "correct_connections": sum(sum((Counter(expected[kind]) & actual[kind]).values()) for kind in actual),
        "expected_connections": sum(len(expected[kind]) for kind in actual),
        "missing_connections": {kind: list((Counter(expected[kind]) - actual[kind]).elements()) for kind in actual},
        "incorrect_connections": {kind: list((actual[kind] - Counter(expected[kind])).elements()) for kind in actual},
        "terminal_or_connection_issues": issues,
    }


def catalog_model(http: httpx.Client, key: str) -> dict | None:
    params = {"pageSize": "100"}
    while True:
        result = http.get("https://generativelanguage.googleapis.com/v1beta/models",
                          headers={"x-goog-api-key": key}, params=params)
        result.raise_for_status()
        body = result.json()
        model = next((row for row in body.get("models", []) if row["name"] == f"models/{GEMINI}"
                      and "generateContent" in row.get("supportedGenerationMethods", [])), None)
        if model or not body.get("nextPageToken"):
            return model
        params["pageToken"] = body["nextPageToken"]


def benchmark(http: httpx.Client, provider: str, model: str, label: str, image: str) -> dict:
    schema = Reading.model_json_schema()
    row = {"provider": provider, "model": model, "image": label}
    start = time.perf_counter()
    try:
        if provider == "gemini":
            parts = [{"text": PROMPT}, {"inline_data": {"mime_type": "image/jpeg", "data": image}}]
            response = http.post(API.format(model=model), headers={"x-goog-api-key": settings.gemini_api_key}, json={
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"temperature": 0, "maxOutputTokens": 2048, "responseMimeType": "application/json",
                                     "responseJsonSchema": schema},
            })
        else:
            response = http.post(f"{OLLAMA_API}/api/chat", json={
                "model": model, "stream": False, "think": False, "format": schema, "keep_alive": "1m",
                "messages": [{"role": "user", "content": PROMPT, "images": [image]}],
                "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 2048},
            })
        row.update(seconds=round(time.perf_counter() - start, 3), http=response.status_code)
        if not response.is_success:
            status, message = provider_error(response, parts) if provider == "gemini" else ("", "")
            return {**row, "error": f"HTTP {response.status_code} {status} {message}".strip()}
        body = response.json()
        if provider == "gemini":
            candidate = (body.get("candidates") or [{}])[0]
            row.update(actual_version=body.get("modelVersion"), finish_reason=candidate.get("finishReason"))
            reply = "".join(part.get("text", "") for part in candidate.get("content", {}).get("parts", [])
                            if not part.get("thought"))
        else:
            row.update(actual_version=body.get("model"), finish_reason=body.get("done_reason"),
                       load_seconds=round(body.get("load_duration", 0) / 1e9, 3))
            reply = body["message"]["content"]
        reading = Reading.model_validate_json(reply)
        return {**row, "reading": reading.model_dump(), "score": score(label, reading)}
    except (httpx.RequestError, ValidationError, KeyError, ValueError) as exc:
        # Transport and validation class names are enough to diagnose the failure without logging the request.
        return {**row, "seconds": round(time.perf_counter() - start, 3), "error": type(exc).__name__}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=["gemini", "ollama", "both"], required=True)
    for label in EXPECTED:
        parser.add_argument(f"--{label}", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    images = {label: prepare_image(base64.b64encode(getattr(args, label).read_bytes()).decode()) for label in EXPECTED}
    report = {
        "inputs": {label: hashlib.sha256(base64.b64decode(image)).hexdigest() for label, image in images.items()},
        "availability": {},
        "trials": [],
    }
    with httpx.Client(timeout=90) as http:
        for provider, model in (("gemini", GEMINI), ("ollama", OLLAMA)):
            if args.provider not in (provider, "both"):
                continue
            try:
                if provider == "gemini":
                    if not settings.gemini_api_key:
                        raise ValueError("Gemini API key is missing")
                    details = catalog_model(http, settings.gemini_api_key)
                    identifier = {key: details[key] for key in ("name", "version") if key in details} if details else None
                else:
                    response = http.get(f"{OLLAMA_API}/api/tags")
                    response.raise_for_status()
                    details = next((item for item in response.json()["models"] if item["name"] == model), None)
                    identifier = {key: details[key] for key in ("name", "digest", "size") if key in details} if details else None
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                report["availability"][model] = {"error": type(exc).__name__}
                continue
            report["availability"][model] = identifier or {"error": "Exact model not available"}
            if not identifier:
                print(f"{model}: unavailable", flush=True)
                continue
            for label, image in images.items():
                trial = benchmark(http, provider, model, label, image)
                report["trials"].append(trial)
                print(json.dumps({key: value for key, value in trial.items() if key != "reading"}), flush=True)
    report["median_success_seconds"] = {
        model: statistics.median(times)
        for model in report["availability"]
        if (times := [row["seconds"] for row in report["trials"] if row["model"] == model and "score" in row])
    }
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
