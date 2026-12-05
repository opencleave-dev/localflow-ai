"""Rule-based task router, dry-run route explainer, and OpenAI-compatible gateway helpers."""

from __future__ import annotations

from localflow.schemas import (
    RouteExplainRequest,
    RouteExplainResponse,
    RouteExplainStep,
    RoutingRule,
    RuntimeStatus,
)


def evaluate_routes(
    req: RouteExplainRequest,
    rules: list[RoutingRule],
    runtimes: list[RuntimeStatus],
    allow_cloud_providers: bool = False,
) -> RouteExplainResponse:
    """Evaluate routing rules in priority order with explicit privacy guards and fallback resolution."""
    runtime_map = {rt.runtime_id: rt for rt in runtimes}
    steps: list[RouteExplainStep] = []

    if req.privacy_mode == "cloud_optional" and not allow_cloud_providers:
        # Still evaluate local rules, noting cloud is disabled by system policy
        pass

    sorted_rules = sorted(rules, key=lambda r: (r.priority, r.created_at))

    for rule in sorted_rules:
        if not rule.enabled:
            steps.append(
                RouteExplainStep(
                    rule_id=rule.rule_id,
                    rule_name=rule.name,
                    matched=False,
                    reason="Rule is disabled.",
                    target_runtime=rule.target_runtime,
                    target_model=rule.target_model,
                    runtime_online=False,
                )
            )
            continue

        if rule.task != "any" and rule.task != req.task:
            steps.append(
                RouteExplainStep(
                    rule_id=rule.rule_id,
                    rule_name=rule.name,
                    matched=False,
                    reason=f"Task mismatch: rule requires '{rule.task}', request is '{req.task}'.",
                    target_runtime=rule.target_runtime,
                    target_model=rule.target_model,
                    runtime_online=False,
                )
            )
            continue

        if rule.modality != "any" and rule.modality != req.modality:
            steps.append(
                RouteExplainStep(
                    rule_id=rule.rule_id,
                    rule_name=rule.name,
                    matched=False,
                    reason=(
                        f"Modality mismatch: rule requires '{rule.modality}', request is '{req.modality}'."
                    ),
                    target_runtime=rule.target_runtime,
                    target_model=rule.target_model,
                    runtime_online=False,
                )
            )
            continue

        if req.context_tokens > rule.max_context:
            steps.append(
                RouteExplainStep(
                    rule_id=rule.rule_id,
                    rule_name=rule.name,
                    matched=False,
                    reason=f"Context {req.context_tokens:,} exceeds rule max_context {rule.max_context:,}.",
                    target_runtime=rule.target_runtime,
                    target_model=rule.target_model,
                    runtime_online=False,
                )
            )
            continue

        if rule.latency_preference != "any" and rule.latency_preference != req.latency_preference:
            steps.append(
                RouteExplainStep(
                    rule_id=rule.rule_id,
                    rule_name=rule.name,
                    matched=False,
                    reason=(
                        f"Latency preference mismatch ('{rule.latency_preference}' "
                        f"!= '{req.latency_preference}')."
                    ),
                    target_runtime=rule.target_runtime,
                    target_model=rule.target_model,
                    runtime_online=False,
                )
            )
            continue

        if req.privacy_mode == "strict_local" and rule.privacy_mode == "cloud_optional":
            steps.append(
                RouteExplainStep(
                    rule_id=rule.rule_id,
                    rule_name=rule.name,
                    matched=False,
                    reason="Privacy violation: strict_local request cannot use cloud_optional rule.",
                    target_runtime=rule.target_runtime,
                    target_model=rule.target_model,
                    runtime_online=False,
                )
            )
            continue

        primary_rt = runtime_map.get(rule.target_runtime)
        primary_online = bool(primary_rt and primary_rt.status == "online")
        if primary_online:
            steps.append(
                RouteExplainStep(
                    rule_id=rule.rule_id,
                    rule_name=rule.name,
                    matched=True,
                    reason=f"Matched rule '{rule.name}'; primary runtime '{rule.target_runtime}' is online.",
                    target_runtime=rule.target_runtime,
                    target_model=rule.target_model,
                    runtime_online=True,
                    used_fallback=False,
                )
            )
            return RouteExplainResponse(
                selected_rule_id=rule.rule_id,
                selected_rule_name=rule.name,
                selected_runtime=rule.target_runtime,
                selected_model=rule.target_model,
                used_fallback=False,
                is_simulated=bool(primary_rt and primary_rt.is_simulated),
                steps=steps,
            )

        # Primary runtime unavailable -> inspect fallback
        if rule.fallback_runtime and rule.fallback_model:
            fb_rt = runtime_map.get(rule.fallback_runtime)
            fb_online = bool(fb_rt and fb_rt.status == "online")
            if fb_online:
                steps.append(
                    RouteExplainStep(
                        rule_id=rule.rule_id,
                        rule_name=rule.name,
                        matched=True,
                        reason=(
                            f"Primary runtime '{rule.target_runtime}' is offline; "
                            f"fell back to '{rule.fallback_runtime}' ({rule.fallback_model})."
                        ),
                        target_runtime=rule.fallback_runtime,
                        target_model=rule.fallback_model,
                        runtime_online=True,
                        used_fallback=True,
                    )
                )
                return RouteExplainResponse(
                    selected_rule_id=rule.rule_id,
                    selected_rule_name=rule.name,
                    selected_runtime=rule.fallback_runtime,
                    selected_model=rule.fallback_model,
                    used_fallback=True,
                    is_simulated=bool(fb_rt and fb_rt.is_simulated),
                    steps=steps,
                )

        steps.append(
            RouteExplainStep(
                rule_id=rule.rule_id,
                rule_name=rule.name,
                matched=False,
                reason=f"Matched metadata criteria, but '{rule.target_runtime}' (and fallback) are offline.",
                target_runtime=rule.target_runtime,
                target_model=rule.target_model,
                runtime_online=False,
            )
        )

    return RouteExplainResponse(
        blocked_reason="No enabled routing rule matched with an online local runtime or fallback.",
        steps=steps,
    )
