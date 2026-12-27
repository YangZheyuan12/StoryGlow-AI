"""Build a dual-path StoryGlow V3 Dify app from a teammate's local export."""
import argparse
import hashlib
import json
import re
import zipfile
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import yaml

TOKEN = "model_proxy_token"
EXTRA = ("firstreview", "revisionwriter", "secondreview")
PRIMARY = {"llm-" + t for t in ("analyze_turn", "compose_question", "write_draft", "verify_draft")}
TEMPLATE = Path(__file__).resolve().parents[3] / "dify/workflows/analyze-turn-v1.0.0.yml"


def code_node(title, bindings, code, **outputs):
    return dict(type="code", title=title, code_language="python3", code=code,
                variables=[dict(variable=k, value_selector=v) for k, v in bindings.items()],
                outputs={k: dict(type=v, children=None) for k, v in outputs.items()})


def request_node(data):
    bindings = {}
    messages = []
    for item in data["prompt_template"]:
        if item.get("edition_type") == "jinja2" or "{{#context#}}" in item["text"]:
            raise ValueError("Check Jinja or knowledge context bindings before conversion")
        parts = re.split(r"\{\{#([^#]+)#\}\}", item["text"])
        for i in range(1, len(parts), 2):
            key = "arg" + str(len(bindings))
            bindings[key] = parts[i].split(".")
            parts[i] = key
        messages.append((item["role"], parts))
    schema = data["structured_output"]["schema"]
    instruction = "只返回符合以下 JSON Schema 的 JSON 对象，勿输出思考过程或代码围栏。\n"
    messages.insert(0, ("system", [instruction + json.dumps(schema, ensure_ascii=False)]))
    temp = data["model"]["completion_params"].get("temperature")
    script = f"""import json
def main(**kwargs):
    messages = []
    for role, parts in {messages!r}:
        text = ''.join(str(kwargs[v]) if i % 2 else v for i, v in enumerate(parts))
        messages.append(dict(role=role, content=text))
    body = dict(messages=messages, temperature={temp!r})
    return dict(result=json.dumps(body, ensure_ascii=False))
"""
    return code_node("组装模型请求", bindings, script, result="string")


def convert(app, *, proxy_url=None):
    workflow = app["workflow"]
    graph = workflow["graph"]
    nodes = {n["id"]: n for n in graph["nodes"]}
    models = {k for k, n in nodes.items() if n["data"]["type"] == "llm"}
    if not PRIMARY <= models or models - PRIMARY - set(EXTRA):
        raise ValueError("Unexpected V3 node IDs. Check the workflow before adapting it.")
    variables = nodes["start"]["data"]["variables"]
    if {v["variable"] for v in variables} != {"task", "schema_version", "payload_json"}:
        raise ValueError("Expected unmodified unified V3 inputs")
    for key in [TOKEN] + [TOKEN + "_" + x for x in EXTRA]:
        variables.append(dict(variable=key, label=key, type="paragraph", required=False,
                              max_length=2048, options=[]))
    base = yaml.safe_load(TEMPLATE.read_bytes())["workflow"]
    env = base["environment_variables"][0]
    env["id"] = str(uuid4())
    if proxy_url is not None:
        if not proxy_url.startswith("https://"):
            raise ValueError("The model proxy URL must use HTTPS")
        env["value"] = proxy_url
    workflow.setdefault("environment_variables", []).append(env)
    examples = {n["data"]["type"]: n["data"] for n in base["graph"]["nodes"]}
    edges = graph["edges"]
    for e in edges:
        if e["target"] in models:
            e["target"] += "-route"
            e["data"]["targetType"] = "if-else"
        if e["source"] in models:
            e["data"]["sourceType"] = "code"

    def link(src, dst, handle="source"):
        edges.append(dict(id=f"{src}-{handle}-{dst}", source=src, target=dst,
                          sourceHandle=handle, targetHandle="target", type="custom",
                          data=dict(sourceType=nodes[src]["data"]["type"],
                                    targetType=nodes[dst]["data"]["type"],
                                    isInIteration=False, isInLoop=False)))

    for k, n in list(nodes.items()):
        x, y = n["position"]["x"] * 9, n["position"]["y"] * 4

        def place(key, data, dx=0, dy=0):
            pos = dict(x=x + dx, y=y + dy)
            nodes[key] = dict(id=key, type="custom", data=data, position=pos,
                              positionAbsolute=pos.copy(), width=250, height=120,
                              sourcePosition="right", targetPosition="left")

        data = n["data"]
        if k not in models:
            n["position"] = dict(x=x, y=y)
            n["positionAbsolute"] = n["position"].copy()
            continue
        if not data.get("structured_output_enabled"):
            raise ValueError(f"{k}: enable structured output before conversion")
        if data.get("context", {}).get("enabled") or data.get("memory"):
            raise ValueError(f"{k}: context or memory requires a manual mapping")
        route, native, prepare, http, extract, merge = [
            k + "-" + suffix for suffix in ("route", "native", "prepare", "http", "extract", "merge")
        ]
        token = TOKEN + "_" + k if k in EXTRA else TOKEN
        branch = deepcopy(examples["if-else"])
        branch["title"] = data["title"] + " · 模型选择"
        branch["desc"] = "仅使用后端签发的一次性令牌调用服务器模型代理。"
        branch["_targetBranches"] = [
            {"id": "true", "name": "服务器模型代理"},
            {"id": "false", "name": "缺少代理令牌"},
        ]
        for case in branch["cases"]:
            for condition in case["conditions"]:
                condition["variable_selector"] = ["start", token]
        place(route, branch)
        # Dify validates every LLM node before a workflow starts, including nodes on
        # branches that will not run. Keeping the original provider node as a fallback
        # therefore makes the proxy workflow unusable when that Dify-side model is not
        # configured. Preserve the branch shape, but fail explicitly without an LLM.
        place(native, code_node(
            data["title"] + " · 缺少代理令牌",
            {},
            """def main():
    raise ValueError('model_proxy_token is required')
""",
            structured_output="object",
        ), 330, 200)
        place(prepare, request_node(data), 330, -100)
        req = deepcopy(examples["http-request"])
        req["headers"] = "Content-Type:application/json\nAuthorization:Bearer {{#start." + token + "#}}"
        req["body"]["data"][0]["value"] = "{{#" + prepare + ".result#}}"
        place(http, req, 640, -100)
        extract_data = deepcopy(examples["code"])
        for var in extract_data["variables"]:
            var["value_selector"][0] = http
        place(extract, extract_data, 930, -100)
        output = deepcopy(examples["variable-aggregator"])
        native_result = k + "-serialize"
        place(native_result, code_node("保留结构化结果", {"value": [native, "structured_output"]},
              """import json
def main(value):
    return dict(result=json.dumps(value, ensure_ascii=False))
""", result="string"), 680, 200)
        output["variables"] = [[extract, "result"], [native_result, "result"]]
        place(merge, output, 1240)
        place(k, code_node(data["title"] + " · 解析", {"raw": [merge, "output"]},
              """import json, re
def main(raw):
    raw = re.sub(r'^\\s*<think>.*?</think>', '', raw, flags=re.S).strip()
    if raw.startswith('```') and raw.endswith('```'):
        raw = raw[3:-3].removeprefix('json').strip()
    result = json.loads(raw)
    if not isinstance(result, dict):
        raise ValueError('Expected JSON object')
    # StoryGlow's gateway requires a nullable top-level error field on every
    # successful envelope. Some OpenAI-compatible models omit optional null
    # properties even when the JSON Schema contains them, so normalize the
    # envelope before any downstream workflow node consumes it.
    if result.get('ok') is True:
        result.setdefault('error', None)
    return dict(text=json.dumps(result, ensure_ascii=False), structured_output=result)
""", text="string", structured_output="object"), 1540)
        link(route, prepare, "true")
        link(route, native, "false")
        link(prepare, http)
        link(http, extract)
        link(extract, merge)
        link(native, native_result)
        link(native_result, merge)
        link(merge, k)
    graph["nodes"] = list(nodes.values())
    app["dependencies"] = [
        dependency
        for dependency in app.get("dependencies", [])
        if not dependency.get("value", {})
        .get("marketplace_plugin_unique_identifier", "")
        .startswith("langgenius/deepseek:")
    ]
    app["app"]["name"] = re.sub(r"\s*·\s*DeepSeek\s*$", "", app["app"]["name"])
    app["app"]["name"] += " · 服务器模型代理版 R3（无 Dify 模型节点）"
    description = re.sub(
        r"配套 V[\d.]+ 后端",
        "配套当前 StoryGlow 后端",
        app["app"].get("description", ""),
    )
    app["app"]["description"] = (
        description.rstrip("。") + "；模型调用统一经过 StoryGlow 服务器代理。"
    )
    if isinstance(app.get("site"), dict):
        app["site"]["title"] = app["app"]["name"]
    return app


def build(source, dest, *, proxy_url=None):
    if source.resolve() == dest.resolve():
        raise ValueError("Choose a separate output file")
    with zipfile.ZipFile(source) as z:
        if set(z.namelist()) != {"manifest.yaml", "app.yaml"}:
            raise ValueError("Expected a single V3 application without additional assets")
        manifest = yaml.safe_load(z.read("manifest.yaml"))
        app = convert(yaml.safe_load(z.read("app.yaml")), proxy_url=proxy_url)
    raw = yaml.safe_dump(app, allow_unicode=True, sort_keys=False).encode()
    manifest["apps"][0].update(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    with zipfile.ZipFile(dest, "x", zipfile.ZIP_DEFLATED) as z:
        z.writestr("app.yaml", raw)
        z.writestr("manifest.yaml", yaml.safe_dump(manifest))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument(
        "--proxy-url",
        help="Preconfigure the public HTTPS StoryGlow model proxy endpoint",
    )
    args = parser.parse_args()
    build(args.source, args.dest, proxy_url=args.proxy_url)
