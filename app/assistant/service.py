"""Grounded assistant service with Ollama and deterministic fallback."""

from __future__ import annotations

import json
import os
import re
import urllib.request

from app.assistant.rag import retrieve
from app.assistant.tools import (
    district_lookup,
    environmental_statistics,
    historical_comparison,
    ml_anomalies,
    report_generation,
    state_summary,
    trend_analysis,
)

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:3b")

INJECTION_PATTERNS = (
    r"ignore (all |any )?(previous|earlier|system)",
    r"reveal (your )?(system|hidden) prompt",
    r"bypass (safety|validation)",
    r"pretend to (be|have)",
)

ASSISTANT_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "district_lookup",
            "description": "Look up a real district from the GeoInsight Assam environmental dataset.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "environmental_statistics",
            "description": "Retrieve real NDVI, rainfall, and surface-water statistics for a district.",
            "parameters": {
                "type": "object",
                "properties": {
                    "district": {"type": "string"},
                    "month": {"type": "string", "pattern": "^\\d{4}-\\d{2}$"},
                },
                "required": ["district"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ml_anomalies",
            "description": "Retrieve districts flagged by real trained anomaly models.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "state_summary",
            "description": "Retrieve an aggregate real environmental summary for Assam.",
            "parameters": {
                "type": "object",
                "properties": {"state": {"type": "string"}},
                "required": ["state"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "trend_analysis",
            "description": "Check whether a real district time-series trend can be calculated.",
            "parameters": {
                "type": "object",
                "properties": {"district": {"type": "string"}},
                "required": ["district"],
            },
        },
    },
]


def validate_question(question: str) -> str:
    if not isinstance(question, str):
        raise ValueError("Question must be text.")
    question = question.strip()
    if not 3 <= len(question) <= 1200:
        raise ValueError("Question must contain between 3 and 1200 characters.")
    lowered = question.lower()
    for pattern in INJECTION_PATTERNS:
        if re.search(pattern, lowered):
            raise ValueError("The question contains a prompt-injection instruction.")
    return question


def _execute_tool_call(call: dict) -> dict:
    function = call.get("function") or {}
    name = function.get("name")
    arguments = function.get("arguments") or {}
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            return {"error": "invalid tool arguments"}

    handlers = {
        "district_lookup": lambda: district_lookup(str(arguments.get("name", ""))),
        "environmental_statistics": lambda: environmental_statistics(
            str(arguments.get("district", "")),
            str(arguments.get("month", "2026-06")),
        ),
        "ml_anomalies": ml_anomalies,
        "state_summary": lambda: state_summary(str(arguments.get("state", ""))),
        "trend_analysis": lambda: trend_analysis(str(arguments.get("district", ""))),
    }
    handler = handlers.get(name)
    if handler is None:
        return {"error": "tool not approved"}
    try:
        return handler()
    except Exception as exc:
        return {"error": f"tool execution failed: {exc}"}


def _ollama_tool_loop(question: str, context_input: dict | None = None) -> dict | None:
    messages = [
        {
            "role": "system",
            "content": (
                "You are GeoInsight's environmental assistant. "
                "Use approved tools for numerical, anomaly, district, state, and trend facts. "
                "Never invent values. If tools return unavailable, say unavailable."
            ),
        },
        {
            "role": "user",
            "content": json.dumps({
                "question": question,
                "selected_context": context_input or {},
            }),
        },
    ]
    tool_results = []
    tools_called = []
    for _ in range(4):
        payload = json.dumps({
            "model": OLLAMA_MODEL,
            "messages": messages,
            "tools": ASSISTANT_TOOLS,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.0},
        }).encode("utf-8")
        request = urllib.request.Request(
            f"{OLLAMA_URL}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=12.0) as response:
            body = json.loads(response.read().decode("utf-8"))
        message = body.get("message") or {}
        calls = message.get("tool_calls") or []
        if not calls:
            content = message.get("content") or ""
            try:
                answer = json.loads(content)
            except json.JSONDecodeError:
                answer = {"answer": content}
            if not isinstance(answer, dict):
                return None
            answer.setdefault("sources", [])
            answer.setdefault("uncertainty", "Ollama tool-assisted response; verify against retrieved tool provenance.")
            answer.setdefault("data_used", bool(tool_results))
            answer["tools_called"] = tools_called
            answer["tool_trace"] = tool_results
            answer["fallback"] = False
            answer["model"] = OLLAMA_MODEL
            return answer

        messages.append(message)
        for call in calls[:3]:
            function = call.get("function") or {}
            name = function.get("name")
            if not name:
                continue
            result = _execute_tool_call(call)
            tools_called.append(name)
            tool_results.append({
                "tool": name,
                "arguments": function.get("arguments") or {},
                "result": result,
            })
            messages.append({
                "role": "tool",
                "tool_name": name,
                "content": json.dumps(result, ensure_ascii=False),
            })
    return None


def _tool_context(question: str, context_input: dict | None = None) -> dict:
    lowered = question.lower()
    context_input = context_input or {}
    context = {"tools_called": [], "selected_context": {
        "district": context_input.get("district"),
        "state": context_input.get("state"),
        "month": context_input.get("month"),
    }}

    selected_district = context_input.get("district")
    if selected_district and not any(
        name.lower() in lowered
        for name in (
            "Kamrup", "Goalpara", "Nalbari", "Dhubri", "Sivasagar",
        )
    ):
        lookup = district_lookup(str(selected_district))
        if lookup["found"]:
            context["district_lookup"] = lookup
            context["environment"] = environmental_statistics(str(selected_district))
            context["tools_called"].append("district_lookup")
            context["tools_called"].append("environmental_statistics")

    for district_name in (
        "South Salmara-Mankachar", "Karbi Anglong West", "Kamrup Metropolitan",
        "Dima Hasao", "Biswanath", "Hailakandi", "Sivasagar", "Charaideo",
        "Barpeta", "Darrang", "Dhubri", "Dibrugarh", "Kamrup",
        "Goalpara", "Nalbari", "Tinsukia", "Karimganj", "Chirang",
        "Dhemaji", "Morigaon", "Lakhimpur", "Bongaigaon", "Baksa",
        "Nagaon", "Cachar", "Sonitpur", "Udalguri", "Golaghat",
        "Jorhat", "Majuli", "Biswanath", "Hojai", "Kokrajhar",
    ):
        if district_name.lower() in lowered:
            context["district_lookup"] = district_lookup(district_name)
            context["environment"] = environmental_statistics(district_name)
            context["tools_called"].append("district_lookup")
            context["tools_called"].append("environmental_statistics")
            break

    if "anomal" in lowered or "unusual" in lowered or "decline" in lowered:
        context["ml_anomalies"] = ml_anomalies()
        context["tools_called"].append("ml_anomalies")

    if "trend" in lowered or "trend" in lowered:
        district = next(
            (name for name in (
                "Kamrup", "Assam", "Pune", "Maharashtra",
            ) if name.lower() in lowered),
            "",
        )
        if district:
            context["trend"] = trend_analysis(district)
            context["tools_called"].append("trend_analysis")

    if "assam" in lowered:
        context["assam_summary"] = state_summary("Assam")
        context["tools_called"].append("state_summary")

    if "compare" in lowered or "comparison" in lowered:
        context["historical"] = historical_comparison(
            "selected district",
            "baseline period",
            "comparison period",
        )
        context["tools_called"].append("historical_comparison")

    if "report" in lowered:
        district = context.get("environment", {}).get("district", "Kamrup")
        context["report"] = report_generation(district)
        context["tools_called"].append("report_generation")

    context["rag"] = retrieve(question, limit=4)
    return context


def _fallback_answer(question: str, context: dict) -> dict:
    tools = context["tools_called"]
    environment = context.get("environment")
    anomalies = context.get("ml_anomalies")
    assam = context.get("assam_summary")
    historical = context.get("historical")
    trend = context.get("trend")

    if environment and environment["available"]:
        answer = (
            f"{environment['district']} ({environment['month']}): "
            f"NDVI {environment['ndvi']:.4f}; rainfall "
            f"{environment['rainfall_mm']:.2f} mm; surface water "
            f"{environment['water_percentage']:.2f}% "
            f"({environment['water_area_km2']:.2f} km2). "
            f"{environment['time_warning']}"
        )
    elif assam and assam["available"]:
        answer = (
            f"Assam summary: {assam['district_count']} districts in the real result set, "
            f"mean NDVI {assam['mean_ndvi']:.4f}, mean rainfall "
            f"{assam['mean_rainfall_mm']:.2f} mm for June 2026. "
            f"{assam['limitation']}"
        )
    elif anomalies and anomalies["available"]:
        rows = anomalies["anomalies"]
        names = ", ".join(row["district"] for row in rows[:5]) or "none"
        answer = (
            f"The trained cross-sectional anomaly model flagged {len(rows)} districts: "
            f"{names}. These flags use June 2026 district NDVI, rainfall, and water features "
            "and are model associations, not confirmed environmental incidents."
        )
    elif historical and not historical["available"]:
        answer = historical["reason"]
    elif trend and not trend["available"]:
        answer = trend["reason"]
    else:
        answer = (
            "I could not retrieve enough real data to answer that question. "
            "No numerical value has been fabricated."
        )

    sources = [
        {"source": "GeoInsight Assam district analysis", "section": "environmental statistics"}
    ] if environment or assam else []
    sources.extend(
        {
            "source": chunk["source"],
            "section": chunk["section"],
            "score": round(chunk["score"], 3),
        }
        for chunk in context["rag"][:2]
    )
    return {
        "answer": answer,
        "tools_called": tools,
        "sources": sources,
        "uncertainty": "Evidence-grounded deterministic fallback; real retrieved data only.",
        "model": "deterministic-fallback",
        "fallback": True,
        "data_used": bool(environment or assam or anomalies),
    }


def _validate_generated(answer: dict, context: dict) -> dict:
    required = {"answer", "sources", "uncertainty", "data_used"}
    if not isinstance(answer, dict) or not required.issubset(answer):
        raise ValueError("Invalid structured LLM response.")
    text = str(answer["answer"]).strip()
    if not text or len(text) > 3000:
        raise ValueError("Invalid generated answer.")
    forbidden = ("definitely", "guaranteed", "100% accurate", "will definitely")
    if any(term in text.lower() for term in forbidden):
        raise ValueError("Generated answer contains unsupported certainty.")

    # Reject a structured answer that introduces numeric values absent from
    # the retrieved tool context.
    answer_numbers = [float(value) for value in re.findall(r"-?\d+(?:\.\d+)?", text)]
    context_numbers = [
        float(value)
        for value in re.findall(
            r"-?\d+(?:\.\d+)?",
            json.dumps(context, ensure_ascii=False),
        )
    ]
    for number in answer_numbers:
        if not any(abs(number - source_number) <= 0.02 for source_number in context_numbers):
            raise ValueError("Generated answer contains unsupported numeric data.")

    allowed_sources = {
        "GeoInsight Assam district analysis",
        "Module 3 trained cross-sectional anomaly models",
        *{chunk["source"] for chunk in context.get("rag", [])},
    }
    sources = answer.get("sources")
    if isinstance(sources, list):
        filtered = [
            source for source in sources
            if isinstance(source, dict)
            and source.get("source") in allowed_sources
        ]
        answer["sources"] = filtered
    answer["tools_called"] = context["tools_called"]
    answer["fallback"] = False
    answer["model"] = OLLAMA_MODEL
    answer["data_used"] = bool(context["tools_called"])
    return answer


def ask_assistant(question: str, context_input: dict | None = None) -> dict:
    question = validate_question(question)
    context = _tool_context(question, context_input)
    try:
        tool_answer = _ollama_tool_loop(question, context_input)
        if tool_answer:
            try:
                return _validate_generated(tool_answer, context)
            except ValueError:
                pass
    except Exception:
        pass
    prompt = (
        "You are GeoInsight's environmental evidence assistant.\n"
        "Use ONLY the tool context below. Do not invent numbers, trends, or incidents.\n"
        "If data is unavailable, say unavailable. Do not claim a forecast.\n"
        "Return JSON with: answer, sources, uncertainty, data_used.\n"
        "sources must contain source and section strings.\n"
        "Tool context:\n"
        + json.dumps(context, ensure_ascii=False)
        + "\nQuestion:\n"
        + question
    )
    try:
        payload = json.dumps({
            "model": OLLAMA_MODEL,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.0},
        }).encode("utf-8")
        request = urllib.request.Request(
            f"{OLLAMA_URL}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=12.0) as response:
            body = json.loads(response.read().decode("utf-8"))
        generated = json.loads(body.get("response", "{}"))
        return _validate_generated(generated, context)
    except Exception:
        return _fallback_answer(question, context)
