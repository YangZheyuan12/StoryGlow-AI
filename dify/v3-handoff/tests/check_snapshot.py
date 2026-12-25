"""Check the archived export and fixtures without executing workflow code."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
import json
import re

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / "workflow"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return path.read_text(encoding="utf-8")


def load_export(path):
    with ZipFile(path) as package:
        require(sorted(package.namelist()) == ["app.yaml", "manifest.yaml"], path)
        manifest = yaml.safe_load(package.read("manifest.yaml"))
        app = package.read("app.yaml")
        item = manifest["apps"][0]
        require(item["size"] == len(app) and item["sha256"] == sha256(app).hexdigest(), path)
    return app, yaml.safe_load(app)


def check_archives():
    hashes = dict((name, digest) for digest, name in re.findall(
        r"^([a-f0-9]{64})  (\S+\.ifpkg)$", read(WORKFLOW / "README.md"), re.M))
    paths = sorted(WORKFLOW.rglob("*.ifpkg"))
    require(len(paths) == len(hashes) == 6, "six packages expected")
    for path in paths:
        rel = path.relative_to(WORKFLOW).as_posix()
        require(sha256(path.read_bytes()).hexdigest() == hashes[rel], rel)
        app_bytes, data = load_export(path)
        if path.name == "storyglow-v3.ifpkg":
            # Allow checkout line-ending conversion of the plain-text file.
            require(read(WORKFLOW / "app.yaml") == app_bytes.decode().replace("\r\n", "\n"), rel)
            v3 = data
    return v3


def check_graph(data):
    graph = data["workflow"]["graph"]
    nodes = {node["id"]: node["data"] for node in graph["nodes"]}
    edges = graph["edges"]
    require(len(nodes) == len(graph["nodes"]) == 18 and len(edges) == 22, "graph size")
    require(all(v["type"] != "knowledge-retrieval" for v in nodes.values()), "retrieval present")
    incoming = {k: set() for k in nodes}
    outgoing = {k: set() for k in nodes}
    for edge in edges:
        a, b = edge["source"], edge["target"]
        outgoing[a].add(b)
        incoming[b].add(a)
    for start, links in [("start", outgoing), ("end", incoming)]:
        seen, todo = set(), [start]
        while todo:
            node = todo.pop()
            if node not in seen:
                seen.add(node)
                todo.extend(links[node])
        require(seen == set(nodes), "disconnected nodes")
    tasks = {"analyze_turn", "compose_question", "write_draft", "verify_draft"}
    require({c["conditions"][0]["value"] for c in nodes["route"]["cases"]} == tasks, "tasks")
    require({r["variable"] for r in nodes["start"]["variables"]} ==
            {"task", "payload_json", "schema_version"}, "start fields")
    require(nodes["end"]["outputs"][0]["variable"] == "result", "result")
    require(outgoing["rewritebranch"] == {"revisionwriter", "keepdraft"}, "rewrite path")
    return nodes


def check_exports(nodes):
    slugs = {"firstreview": "first-review", "secondreview": "second-review",
             "revisionwriter": "rewrite"}
    shared = {"firstreview": "review", "secondreview": "review", "revisionwriter": "write-draft"}
    names, schemas = set(), set()
    for key, node in nodes.items():
        if node["type"] != "llm":
            continue
        slug = slugs.get(key, key.removeprefix("llm-").replace("_", "-"))
        schema_name = shared.get(key, slug)
        names.add(slug)
        schemas.add(schema_name)
        md = read(ROOT / "prompts" / (slug + ".md"))
        for item in node["prompt_template"]:
            snippet = "## " + item["role"] + "\n\n```text\n" + item["text"] + "\n```"
            require(snippet in md, key + " prompt")
        schema = json.loads(read(ROOT / "schemas" / (schema_name + ".json")))
        require(node["structured_output_enabled"] and schema == node["structured_output"]["schema"], key)
        Draft202012Validator.check_schema(schema)
    require(len(names) == 7 and len(schemas) == 5, "export counts")
    verify = json.loads(read(ROOT / "schemas/verify-draft.json"))
    fields = verify["properties"]["data"]["properties"]
    require(set(fields["status"]["enum"]) == {"needs_revision", "needs_confirmation", "passed"},
            "verification statuses")
    require("ai_additions" in fields, "ai_additions")


def check_cases():
    fixtures = {p.stem: json.loads(read(p)) for p in (ROOT / "tests/inputs").glob("*.json")}
    require(set(fixtures) == set("A1 A2 W1 W2 W3 W4 W5 V1 V2 V3 Q1 Q2 C1 C2 C3".split()), "case IDs")
    for name, data in fixtures.items():
        require(data.get("conversation_history") and len(json.dumps(data, ensure_ascii=False)) <= 24000, name)
        if name[0] in "CV":
            require(data["draft"] and data["story_card"], name)
    for key in ("C1", "C2", "C3"):
        for field in ("conversation_history", "story_card"):
            require(fixtures[key][field] == fixtures["W5"][field], key)
    report = read(ROOT / "tests/stories.md")
    require(report.count("### 短文输出") == 8, "story count")
    for key in ("V1", "V2", "V3"):
        section = report.split("## 核查用例 " + key + "　", 1)[1].split("### 核查输出", 1)[0]
        require(fixtures[key]["draft"] in section, key + " fixed draft")


if __name__ == "__main__":
    check_exports(check_graph(check_archives()))
    check_cases()
    print("OK: 6 packages, V3 graph, 7 prompts, 5 schemas, 15 inputs, 8 historical texts.")
