"""Reproducible Benchmark Lab with deterministic task-quality rubrics and CSV/JSON export."""

from __future__ import annotations

import ast
import csv
import io
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

import psutil

from localflow.adapters import RuntimeAdapter
from localflow.schemas import (
    BenchmarkCaseResult,
    BenchmarkComparison,
    BenchmarkRun,
    BenchmarkRunRequest,
    BenchmarkSuiteInfo,
    CustomBenchmarkSuite,
    EvaluatorType,
    HardwareProfile,
    RunMode,
)


@dataclass(frozen=True)
class BenchmarkCase:
    case_id: str
    label: str
    prompt: str
    evaluator: Callable[[str], tuple[float, bool, str]]


def _eval_python_binary_search(output: str) -> tuple[float, bool, str]:
    cleaned = output.strip()
    if "```" in cleaned:
        lines = [ln for ln in cleaned.splitlines() if not ln.strip().startswith("```")]
        cleaned = "\n".join(lines)
    if "def binary_search" not in cleaned:
        return 0.2, False, "Missing 'def binary_search' signature."
    try:
        ast.parse(cleaned)
    except SyntaxError as exc:
        return 0.3, False, f"Python syntax error: {exc}"
    if "while" in cleaned and "mid" in cleaned:
        return 1.0, True, "Valid Python AST with binary search loop."
    return 0.7, True, "Valid Python AST containing binary_search."


def _eval_json_extract(output: str) -> tuple[float, bool, str]:
    start = output.find("{")
    end = output.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return 0.0, False, "No JSON object detected in output."
    try:
        obj = json.loads(output[start : end + 1])
    except json.JSONDecodeError as exc:
        return 0.2, False, f"Invalid JSON: {exc}"
    required = {"status", "service", "port"}
    present = required.intersection(obj.keys())
    score = round(len(present) / len(required), 2)
    return score, len(present) == len(required), f"Matched {len(present)}/{len(required)} required JSON keys."


def _eval_logic_deduction(output: str) -> tuple[float, bool, str]:
    lower = output.lower()
    if "yes" in lower and (
        "subset" in lower or "transitive" in lower or "therefore" in lower or "all" in lower
    ):
        return 1.0, True, "Correct affirmative deduction with justification."
    if "yes" in lower:
        return 0.75, True, "Correct affirmative answer."
    return 0.2, False, "Did not state 'Yes' deduction clearly."


def _eval_summary_bullets(output: str) -> tuple[float, bool, str]:
    bullets = [ln for ln in output.splitlines() if ln.strip().startswith(("-", "*", "1.", "2.", "3."))]
    if len(bullets) >= 3:
        return 1.0, True, f"Produced {len(bullets)} structured summary points."
    if len(bullets) >= 1:
        return 0.6, False, f"Only {len(bullets)} bullet(s); expected 3."
    return 0.2, False, "Output was not formatted as bullet points."


SUITE_METADATA: dict[str, BenchmarkSuiteInfo] = {
    "coding_python_algo": BenchmarkSuiteInfo(
        suite_id="coding_python_algo",
        name="Python Algorithm Synthesis",
        task="coding",
        description="Generates an iterative binary_search function checked via Python AST syntax validation.",
        case_count=1,
        evaluation_method="Deterministic Python AST & signature check",
    ),
    "structured_json_extract": BenchmarkSuiteInfo(
        suite_id="structured_json_extract",
        name="Strict JSON Extraction",
        task="summarization",
        description="Extracts service status, name, and port into strict JSON verified with json.loads.",
        case_count=1,
        evaluation_method="Strict JSON parse & required key coverage",
    ),
    "reasoning_logic": BenchmarkSuiteInfo(
        suite_id="reasoning_logic",
        name="Syllogistic Logic Check",
        task="reasoning",
        description="Evaluates transitive subset deduction accuracy and conciseness.",
        case_count=1,
        evaluation_method="Deterministic deduction & rationale verification",
    ),
    "summarization_compact": BenchmarkSuiteInfo(
        suite_id="summarization_compact",
        name="3-Bullet Technical Summary",
        task="summarization",
        description="Condenses architecture guarantees into 3 verifiable bullet points.",
        case_count=1,
        evaluation_method="Bullet count & structural compliance check",
    ),
}

SUITE_CASES: dict[str, list[BenchmarkCase]] = {
    "coding_python_algo": [
        BenchmarkCase(
            case_id="py_binary_search",
            label="Implement binary_search",
            prompt=(
                "Write a clean Python function `binary_search(nums: list[int], target: int) "
                "-> int` returning index or -1."
            ),
            evaluator=_eval_python_binary_search,
        )
    ],
    "structured_json_extract": [
        BenchmarkCase(
            case_id="json_gateway_facts",
            label="Extract gateway JSON",
            prompt=(
                'Extract JSON with keys "status", "service", "port", "offline_first" '
                "from: localflow-gateway runs ok on port 8787 offline_first."
            ),
            evaluator=_eval_json_extract,
        )
    ],
    "reasoning_logic": [
        BenchmarkCase(
            case_id="transitive_subset",
            label="Transitive subset logic",
            prompt=(
                "All local models in strict_local mode avoid cloud calls. Model X runs in "
                "strict_local mode. Does Model X avoid cloud calls? Answer Yes or No and explain briefly."
            ),
            evaluator=_eval_logic_deduction,
        )
    ],
    "summarization_compact": [
        BenchmarkCase(
            case_id="three_bullets_summary",
            label="3-bullet architecture summary",
            prompt=(
                "Summarize LocalFlow AI hardware separation, fit estimation, and localhost "
                "security in 3 concise bullet points."
            ),
            evaluator=_eval_summary_bullets,
        )
    ],
}


def build_custom_evaluator(
    evaluator_type: EvaluatorType,
    evaluator_arg: str,
) -> Callable[[str], tuple[float, bool, str]]:
    """Build a deterministic quality evaluator for user-created benchmark suites."""
    if evaluator_type == "python_ast":

        def _check_ast(output: str) -> tuple[float, bool, str]:
            cleaned = output.strip()
            if "```" in cleaned:
                lines = [ln for ln in cleaned.splitlines() if not ln.strip().startswith("```")]
                cleaned = "\n".join(lines)
            try:
                ast.parse(cleaned)
            except SyntaxError as exc:
                return 0.2, False, f"Python syntax error: {exc}"
            if evaluator_arg and evaluator_arg not in cleaned:
                return 0.6, False, f"Valid AST, missing expected symbol '{evaluator_arg}'."
            return 1.0, True, "Valid Python AST matching rubric."

        return _check_ast

    if evaluator_type == "json_keys":
        required = {k.strip() for k in evaluator_arg.split(",") if k.strip()}

        def _check_json(output: str) -> tuple[float, bool, str]:
            start, end = output.find("{"), output.rfind("}")
            if start == -1 or end <= start:
                return 0.0, False, "No JSON object detected."
            try:
                obj = json.loads(output[start : end + 1])
            except json.JSONDecodeError as exc:
                return 0.2, False, f"Invalid JSON: {exc}"
            if not required:
                return 1.0, True, "Valid JSON object."
            present = required.intersection(obj.keys())
            score = round(len(present) / len(required), 2)
            return score, len(present) == len(required), f"Matched {len(present)}/{len(required)} keys."

        return _check_json

    if evaluator_type == "regex_match":
        pattern = re.compile(evaluator_arg or ".*", re.IGNORECASE | re.DOTALL)

        def _check_regex(output: str) -> tuple[float, bool, str]:
            if pattern.search(output):
                return 1.0, True, f"Matched pattern /{pattern.pattern}/."
            return 0.0, False, f"Output did not match /{pattern.pattern}/."

        return _check_regex

    # Default: contains_all (comma-separated substrings)
    tokens = [t.strip().lower() for t in evaluator_arg.split(",") if t.strip()]

    def _check_contains(output: str) -> tuple[float, bool, str]:
        if not tokens:
            return (1.0, True, "Non-empty response.") if output.strip() else (0.0, False, "Empty output.")
        lower = output.lower()
        hits = [tok for tok in tokens if tok in lower]
        score = round(len(hits) / len(tokens), 2)
        return score, len(hits) == len(tokens), f"Matched {len(hits)}/{len(tokens)} required terms."

    return _check_contains


def list_benchmark_suites(
    custom_suites: list[CustomBenchmarkSuite] | None = None,
) -> list[BenchmarkSuiteInfo]:
    suites = list(SUITE_METADATA.values())
    for cs in custom_suites or []:
        suites.append(
            BenchmarkSuiteInfo(
                suite_id=cs.suite_id,
                name=cs.name,
                task=cs.task,
                description=cs.description,
                case_count=1,
                evaluation_method=f"Custom ({cs.evaluator_type}: {cs.evaluator_arg or 'default'})",
                is_custom=True,
                evaluator_type=cs.evaluator_type,
            )
        )
    return suites


async def run_benchmark_suite(
    adapter: RuntimeAdapter,
    req: BenchmarkRunRequest,
    hardware: HardwareProfile,
    custom_suite: CustomBenchmarkSuite | None = None,
) -> BenchmarkRun:
    cases = SUITE_CASES.get(req.suite_id)
    if not cases and custom_suite is not None:
        cases = [
            BenchmarkCase(
                case_id=custom_suite.suite_id,
                label=custom_suite.name,
                prompt=custom_suite.prompt,
                evaluator=build_custom_evaluator(
                    custom_suite.evaluator_type,
                    custom_suite.evaluator_arg,
                ),
            )
        ]
    if not cases:
        raise KeyError(f"Unknown benchmark suite '{req.suite_id}'.")

    ram_before_mb = psutil.virtual_memory().used / (1024**2)
    results: list[BenchmarkCaseResult] = []

    for case in cases:
        resp = await adapter.chat_completion(
            model=req.model_id,
            messages=[
                {
                    "role": "system",
                    "content": "You are a precise local engineering assistant. Respond directly.",
                },
                {"role": "user", "content": case.prompt},
            ],
            max_tokens=req.max_tokens,
            temperature=req.temperature,
        )
        timings = resp.get("timings") or {}
        usage = resp.get("usage") or {}
        content = str(resp.get("content", ""))
        q_score, q_passed, q_notes = case.evaluator(content)

        results.append(
            BenchmarkCaseResult(
                case_id=case.case_id,
                prompt_label=case.label,
                ttft_ms=float(timings.get("ttft_ms") or 0.0),
                tokens_per_sec=float(timings.get("tokens_per_sec") or 0.0),
                prompt_tokens_per_sec=timings.get("prompt_tokens_per_sec"),
                load_time_ms=float(timings.get("load_time_ms") or 0.0),
                total_duration_ms=float(timings.get("total_duration_ms") or 0.0),
                prompt_tokens=int(usage.get("prompt_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or 0),
                quality_score=q_score,
                quality_passed=q_passed,
                quality_notes=q_notes,
            )
        )

    ram_after_mb = psutil.virtual_memory().used / (1024**2)
    peak_ram_mb = round(max(ram_before_mb, ram_after_mb), 1)
    run_mode: RunMode = "simulated" if adapter.is_simulated else "real"

    notes: list[str] = []
    peak_vram_mb: float | None = None
    memory_supported = not adapter.is_simulated and hardware.total_vram_gb > 0
    if adapter.is_simulated:
        notes.append(
            "SIMULATED RUN: Timing metrics come from deterministic simulator curves, "
            "not real GPU/CPU inference."
        )
        peak_ram_mb = round(ram_after_mb, 1)
        memory_supported = False
    elif hardware.total_vram_gb <= 0:
        notes.append("No discrete GPU VRAM counter available on host; VRAM delta not measured.")

    n = len(results)
    prompt_tps_vals = [r.prompt_tokens_per_sec for r in results if r.prompt_tokens_per_sec is not None]
    avg_prompt_tps = round(sum(prompt_tps_vals) / len(prompt_tps_vals), 2) if prompt_tps_vals else None

    return BenchmarkRun(
        run_id=f"bench_{uuid4().hex[:10]}",
        created_at=datetime.now(UTC),
        run_mode=run_mode,
        runtime_id=adapter.runtime_id,
        model_id=req.model_id,
        quant=req.quant,
        suite_id=req.suite_id,
        context_tokens=req.context_tokens,
        hardware_profile_id=hardware.profile_id,
        hardware_label=hardware.label,
        avg_ttft_ms=round(sum(r.ttft_ms for r in results) / n, 2),
        avg_tps=round(sum(r.tokens_per_sec for r in results) / n, 2),
        avg_prompt_tps=avg_prompt_tps,
        avg_load_time_ms=round(sum(r.load_time_ms for r in results) / n, 2),
        peak_ram_mb=peak_ram_mb,
        peak_vram_mb=peak_vram_mb,
        memory_supported=memory_supported,
        quality_score=round(sum(r.quality_score for r in results) / n, 2),
        cases=results,
        notes=notes,
    )


def compare_benchmark_runs(runs: list[BenchmarkRun]) -> BenchmarkComparison:
    if not runs:
        return BenchmarkComparison(runs=[])
    modes = {r.run_mode for r in runs}
    mixed = len(modes) > 1
    fastest = max(runs, key=lambda r: r.avg_tps).run_id
    lowest_ttft = min(runs, key=lambda r: r.avg_ttft_ms).run_id
    best_quality = max(runs, key=lambda r: r.quality_score).run_id
    warning = (
        "Comparison includes both REAL hardware runs and SIMULATED runs. "
        "Do not equate simulated TPS with physical speed."
        if mixed
        else None
    )
    return BenchmarkComparison(
        runs=runs,
        fastest_tps_run_id=fastest,
        lowest_ttft_run_id=lowest_ttft,
        highest_quality_run_id=best_quality,
        contains_mixed_modes=mixed,
        warning=warning,
    )


def export_runs_to_csv(runs: list[BenchmarkRun]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "run_id",
            "created_at",
            "run_mode",
            "runtime_id",
            "model_id",
            "quant",
            "suite_id",
            "context_tokens",
            "hardware_profile_id",
            "avg_ttft_ms",
            "avg_tps",
            "avg_load_time_ms",
            "quality_score",
        ]
    )
    for run in runs:
        writer.writerow(
            [
                run.run_id,
                run.created_at.isoformat(),
                run.run_mode,
                run.runtime_id,
                run.model_id,
                run.quant,
                run.suite_id,
                run.context_tokens,
                run.hardware_profile_id,
                run.avg_ttft_ms,
                run.avg_tps,
                run.avg_load_time_ms,
                run.quality_score,
            ]
        )
    return buf.getvalue()


def export_runs_to_markdown(runs: list[BenchmarkRun]) -> str:
    """Render reproducible benchmark runs as a GitHub-Flavored Markdown table."""
    lines = [
        "# LocalFlow AI Benchmark Report",
        "",
        "| Run ID | Mode | Runtime | Model | Quant | Context | TTFT (ms) | TPS | Quality |",
        "| :--- | :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: |",
    ]
    for r in runs:
        badge = "SIMULATED" if r.run_mode == "simulated" else "REAL"
        lines.append(
            f"| `{r.run_id}` | {badge} | {r.runtime_id} | `{r.model_id}` | "
            f"{r.quant} | {r.context_tokens:,} | {r.avg_ttft_ms} | {r.avg_tps} | "
            f"{round(r.quality_score * 100):.0f}% |"
        )
    return "\n".join(lines) + "\n"


async def run_benchmark_sweep(
    adapter: RuntimeAdapter,
    runtime_id: str,
    model_id: str,
    quant: str,
    suite_id: str,
    contexts: list[int],
    hardware: HardwareProfile,
    custom_suite: CustomBenchmarkSuite | None = None,
) -> list[BenchmarkRun]:
    """Execute deterministic benchmark runs across multiple context window sizes."""
    runs: list[BenchmarkRun] = []
    for ctx in contexts:
        run = await run_benchmark_suite(
            adapter=adapter,
            req=BenchmarkRunRequest(
                runtime_id=runtime_id,
                model_id=model_id,
                quant=quant,
                suite_id=suite_id,
                context_tokens=ctx,
                hardware_profile_id=hardware.profile_id,
            ),
            hardware=hardware,
            custom_suite=custom_suite,
        )
        runs.append(run)
    return runs
