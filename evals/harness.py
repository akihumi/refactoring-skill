"""Shared pieces of the evaluations: paths, the local model client and response parsing.

Behaviour checks, structural checks and the sandbox come from scripts/refkit, the same
code the skill tells the agent to run.
"""

import ast
import json
from pathlib import Path
import re
import sys
import time
import urllib.request

EVALS = Path(__file__).resolve().parent
SKILL = EVALS.parent
sys.path.insert(0, str(SKILL / "scripts"))

from refkit import api, catalog, execution, pyast, sandbox, smells, techniques  # noqa: E402,F401

MODEL = "qwen3.6:35b"
ENDPOINT = "http://127.0.0.1:11434/api/chat"
OPTIONS = {"temperature": 0, "num_ctx": 24576, "num_predict": 8192}


def generate(messages, seed, raw_path, parse_json=True):
    """Ask the local model once, save the raw response, and return the parsed answer."""
    body = {"model": MODEL, "messages": messages, "stream": False, "think": False, "options": {**OPTIONS, "seed": seed}}
    request = urllib.request.Request(ENDPOINT, json.dumps(body).encode(), {"Content-Type": "application/json"})
    started = time.monotonic()
    with urllib.request.urlopen(request, timeout=1800) as response:
        payload = json.load(response)
    Path(raw_path).write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    content = payload["message"]["content"]
    answer, parser = decode_answer(content) if parse_json else (content, "text")
    return {
        "answer": answer,
        "response_parser": parser,
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "prompt_eval_count": payload.get("prompt_eval_count"),
        "eval_count": payload.get("eval_count"),
        "done_reason": payload.get("done_reason"),
    }


def normalize_outside_strings(text):
    """Turn literal \\n, \\r, \\t and escaped quote delimiters outside strings into real ones."""
    result, quote, escaped_delimiter, index = [], None, False, 0
    while index < len(text):
        character = text[index]
        following = text[index + 1] if index + 1 < len(text) else ""
        if quote:
            if character == "\\" and following:
                if escaped_delimiter and following == quote:
                    result.append(quote)
                    quote = None
                else:
                    result.extend([character, following])
                index += 2
                continue
            if character == quote:
                quote = None
            result.append(character)
        elif character == "\\" and following in ("n", "r", "t"):
            result.append({"n": "\n", "r": "\r", "t": "\t"}[following])
            index += 2
            continue
        elif character == "\\" and following in ('"', "'"):
            quote, escaped_delimiter = following, True
            result.append(following)
            index += 2
            continue
        else:
            if character in ('"', "'"):
                quote, escaped_delimiter = character, False
            result.append(character)
        index += 1
    return "".join(result)


class _LiteralNames(ast.NodeTransformer):
    def visit_Name(self, node):
        replacements = {"null": None, "true": True, "false": False}
        if node.id in replacements:
            return ast.copy_location(ast.Constant(replacements[node.id]), node)
        return node


def decode_answer(content):
    """Parse the JSON object in a model response.

    Falls back to Python literal parsing (after mapping null/true/false) for responses that
    mix Python and JSON syntax; literal_eval accepts data only and never runs code.
    """
    content = content.strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content)
    content = content[content.find("{"):content.rfind("}") + 1]
    try:
        return json.loads(content), "json"
    except json.JSONDecodeError:
        expression = _LiteralNames().visit(ast.parse(normalize_outside_strings(content), mode="eval"))
        return ast.literal_eval(expression), "safe-literal-normalization"
