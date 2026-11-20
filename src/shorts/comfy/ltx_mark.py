"""Turn an LTX image-to-video job pulled from ComfyUI (official LTX-2.3 / LTX-2.5 templates) into a film template.

The official templates keep their inputs in a few recognisable nodes; this marks them with {{placeholders}}:
image, audio (image+audio template), prompt, seconds, width, height, fps, seed, negative, enhance (the prompt
enhancer switch, off by default for us) and filename_prefix.
"""

from __future__ import annotations

from typing import Any


class MarkError(ValueError):
    pass


def _users(wf: dict[str, Any]) -> dict[str, list[tuple[str, str]]]:
    """node id -> [(consumer node id, consumer input name)]"""
    out: dict[str, list[tuple[str, str]]] = {}
    for nid, n in wf.items():
        for name, v in n.get("inputs", {}).items():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                out.setdefault(v[0], []).append((nid, name))
    return out


def mark_ltx(wf: dict[str, Any]) -> dict[str, list[str]]:
    """Mark the workflow in place. Returns {placeholder: [node ids]}; raises MarkError when a key input is missing."""
    users = _users(wf)
    found: dict[str, list[str]] = {}

    def put(nid: str, field: str, name: str) -> None:
        wf[nid]["inputs"][field] = f"{{{{{name}}}}}"
        found.setdefault(name, []).append(nid)

    def feeds(nid: str, words: tuple[str, ...]) -> bool:
        return any(any(w in f"{wf[c]['class_type']}.{inp}" for w in words) for c, inp in users.get(nid, []))

    for nid, n in wf.items():
        t, ins = n["class_type"], n.get("inputs", {})
        if t == "LoadImage":
            put(nid, "image", "image")
        elif t == "LoadAudio":
            put(nid, "audio", "audio")
        elif t in ("SaveVideo", "SaveImage", "SaveAudio") and "filename_prefix" in ins:
            put(nid, "filename_prefix", "filename_prefix")
        elif t == "RandomNoise":
            put(nid, "noise_seed", "seed")
        elif t == "PrimitiveStringMultiline" and feeds(nid, ("TextGenerateLTX2Prompt", "ComfySwitchNode", "CLIPTextEncode")):
            put(nid, "value", "prompt")
        elif t == "CLIPTextEncode" and isinstance(ins.get("text"), str) and "cartoon" in ins["text"]:
            put(nid, "text", "negative")
        elif t == "PrimitiveBoolean" and feeds(nid, ("ComfySwitchNode.switch",)):
            put(nid, "value", "enhance")
        elif t in ("PrimitiveInt", "PrimitiveFloat") and not isinstance(ins.get("value"), list):
            v = ins.get("value")
            consumers = " ".join(f"{wf[c]['class_type']}.{inp}" for c, inp in users.get(nid, []))
            if "resize_type.width" in consumers or ("width" in consumers and "SolidMask" in consumers):
                put(nid, "value", "width")
            elif "resize_type.height" in consumers or ("height" in consumers and "SolidMask" in consumers):
                put(nid, "value", "height")
            elif "TrimAudioDuration.duration" in consumers or (t == "PrimitiveInt" and v is not None and 1 <= v <= 30
                                                                and "values.a" in consumers and v not in (24, 25, 30)):
                put(nid, "value", "seconds")
            elif v in (24, 25, 30) and "ComfyMathExpression" in consumers:
                put(nid, "value", "fps")
    missing = [k for k in ("image", "prompt", "seconds", "width", "height", "seed") if k not in found]
    if missing:
        raise MarkError(f"could not find these inputs in the workflow: {missing} (is it an LTX image-to-video job?)")
    return found
