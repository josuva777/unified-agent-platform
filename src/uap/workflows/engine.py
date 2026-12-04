"""Explore -> Freeze -> Self-Heal Deterministic Workflow Engine + Step-by-Step Replay Time-Machine."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, Dict, List, Optional

from uap.core.storage import LocalDatabase, utc_now_iso
from uap.memory.vault import MemoryVault


def _resolve_template(obj: Any, ctx: Dict[str, Any]) -> Any:
    """Resolve {{var}} placeholders from workflow inputs and prior step outputs."""
    if isinstance(obj, str):
        out = obj
        for k, v in ctx.items():
            placeholder = "{{" + k + "}}"
            if out == placeholder:
                return v
            if placeholder in out:
                out = out.replace(placeholder, str(v))
        return out
    if isinstance(obj, dict):
        return {k: _resolve_template(v, ctx) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_resolve_template(v, ctx) for v in obj]
    return obj


def _evaluate_assertions(assertions: List[Dict[str, Any]], final_output: Any) -> List[str]:
    """Zero-token Semantic Output Assertions (Post-Conditions) to prevent silent logic corruption."""
    failures: List[str] = []
    for idx, rule in enumerate(assertions):
        kind = rule.get("type", "")
        field = rule.get("field")
        val = final_output.get(field) if (field and isinstance(final_output, dict)) else final_output

        if kind == "non_empty":
            if val is None or (hasattr(val, "__len__") and len(val) == 0):
                failures.append(f"Assertion #{idx+1} failed: '{field or 'output'}' is empty.")
        elif kind == "has_keys":
            expected = rule.get("keys", [])
            if not isinstance(val, dict):
                failures.append(f"Assertion #{idx+1} failed: expected dict for has_keys.")
            else:
                missing = [k for k in expected if k not in val]
                if missing:
                    failures.append(f"Assertion #{idx+1} failed: missing keys {missing}.")
        elif kind == "equals":
            if val != rule.get("value"):
                failures.append(f"Assertion #{idx+1} failed: expected {rule.get('value')!r}, got {val!r}.")
        elif kind == "contains":
            needle = str(rule.get("value", ""))
            if needle not in str(val):
                failures.append(f"Assertion #{idx+1} failed: '{needle}' not found in output.")
        elif kind == "min_length":
            min_len = int(rule.get("value", 1))
            if not hasattr(val, "__len__") or len(val) < min_len:
                failures.append(f"Assertion #{idx+1} failed: length < {min_len}.")
    return failures


class WorkflowEngine:
    """
    Executes frozen deterministic workflows at $0.00 LLM tokens, enforces semantic
    post-condition assertions, triggers Self-Heal diagnostics on failure, and
    supports Step-N Replay Time-Machine without re-running prior steps.
    """

    def __init__(self, db: LocalDatabase, vault: MemoryVault) -> None:
        self.db = db
        self.vault = vault

    def create_or_freeze_workflow(
        self,
        name: str,
        description: str,
        parameters: Dict[str, str],
        steps: List[Dict[str, Any]],
        assertions: Optional[List[Dict[str, Any]]] = None,
        frozen: bool = True,
    ) -> Dict[str, Any]:
        wf_id = f"wf_{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        self.db.execute(
            """
            INSERT INTO workflows
                (id, name, description, parameters_json, steps_json, assertions_json, frozen, version, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                wf_id,
                name,
                description,
                json.dumps(parameters),
                json.dumps(steps),
                json.dumps(assertions or []),
                1 if frozen else 0,
                now,
                now,
            ),
        )
        return self.get_workflow(wf_id)  # type: ignore[return-value]

    def get_workflow(self, wf_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.query_one("SELECT * FROM workflows WHERE id = ?", (wf_id,))
        if not row:
            return None
        row["parameters"] = json.loads(row.pop("parameters_json"))
        row["steps"] = json.loads(row.pop("steps_json"))
        row["assertions"] = json.loads(row.pop("assertions_json"))
        row["frozen"] = bool(row["frozen"])
        return row

    def list_workflows(self) -> List[Dict[str, Any]]:
        rows = self.db.query_all("SELECT * FROM workflows ORDER BY created_at DESC")
        out = []
        for r in rows:
            r["parameters"] = json.loads(r.pop("parameters_json"))
            r["steps"] = json.loads(r.pop("steps_json"))
            r["assertions"] = json.loads(r.pop("assertions_json"))
            r["frozen"] = bool(r["frozen"])
            out.append(r)
        return out

    def _run_step(self, step: Dict[str, Any], ctx: Dict[str, Any]) -> Any:
        stype = step.get("type", "")
        cfg = _resolve_template(step.get("config", {}), ctx)

        if stype == "template":
            return {"text": cfg.get("template", "")}
        if stype == "transform":
            op = cfg.get("operation", "upper")
            text = str(cfg.get("input", ""))
            if op == "upper":
                return {"result": text.upper()}
            if op == "lower":
                return {"result": text.lower()}
            if op == "split_lines":
                return {"lines": [ln for ln in text.splitlines() if ln.strip()]}
            if op == "word_count":
                return {"count": len(text.split())}
            raise ValueError(f"Unsupported transform operation: {op}")
        if stype == "json_extract":
            data = cfg.get("data")
            if isinstance(data, str):
                data = json.loads(data)
            key = cfg.get("key")
            if not isinstance(data, dict) or key not in data:
                raise KeyError(f"Key '{key}' missing in JSON payload (schema drift detected)")
            return {"value": data[key]}
        if stype == "vault_search":
            q = str(cfg.get("query", ""))
            hits = self.vault.search(q, limit=int(cfg.get("limit", 5)))
            return {"hits": hits, "count": len(hits)}
        if stype == "vault_propose":
            return self.vault.propose_agent_memory(
                title=str(cfg.get("title", "workflow-note")),
                content=str(cfg.get("content", "")),
                scope=str(cfg.get("scope", "PROJECT_SCOPED")),
            )
        raise ValueError(f"Unknown deterministic step type: {stype}")

    def run_workflow(
        self,
        wf_id: str,
        inputs: Dict[str, Any],
        from_step: int = 0,
        prior_traces: Optional[List[Dict[str, Any]]] = None,
        override_steps: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        wf = self.get_workflow(wf_id)
        if not wf:
            raise KeyError(f"Workflow {wf_id} not found")

        steps = override_steps if override_steps is not None else wf["steps"]
        if not 0 <= from_step < len(steps):
            raise ValueError(f"Replay step must be between 0 and {len(steps) - 1}.")
        run_id = f"run_{uuid.uuid4().hex[:10]}"
        started_at = utc_now_iso()

        self.db.execute(
            """
            INSERT INTO workflow_runs (id, workflow_id, inputs_json, status, tokens_used, usd_cost, started_at)
            VALUES (?, ?, ?, 'running', 0, 0.0, ?)
            """,
            (run_id, wf_id, json.dumps(inputs), started_at),
        )

        ctx: Dict[str, Any] = dict(inputs)
        last_output: Any = None
        status = "succeeded"
        self_heal: Optional[Dict[str, Any]] = None

        # Copy reused step outputs for Replay Time-Machine (steps 0 .. from_step-1)
        if prior_traces and from_step > 0:
            for tr in prior_traces:
                idx = int(tr["step_index"])
                if idx < from_step:
                    out_obj = tr["output"]
                    ctx[f"step_{idx}"] = out_obj
                    if isinstance(out_obj, dict):
                        for k, v in out_obj.items():
                            ctx[f"step_{idx}.{k}"] = v
                    last_output = out_obj
                    self.db.execute(
                        """
                        INSERT INTO workflow_step_traces
                            (run_id, step_index, step_name, input_json, output_json, status, error, duration_ms, created_at)
                        VALUES (?, ?, ?, ?, ?, 'replayed_cached', NULL, 0.0, ?)
                        """,
                        (
                            run_id,
                            idx,
                            tr["step_name"],
                            json.dumps(tr["input"]),
                            json.dumps(out_obj),
                            utc_now_iso(),
                        ),
                    )

        for idx in range(from_step, len(steps)):
            step = steps[idx]
            step_name = step.get("name", f"step_{idx}")
            t0 = time.perf_counter()
            resolved_in = _resolve_template(step.get("config", {}), ctx)
            try:
                out_obj = self._run_step(step, ctx)
                dur = round((time.perf_counter() - t0) * 1000.0, 2)
                ctx[f"step_{idx}"] = out_obj
                if isinstance(out_obj, dict):
                    for k, v in out_obj.items():
                        ctx[f"step_{idx}.{k}"] = v
                last_output = out_obj
                self.db.execute(
                    """
                    INSERT INTO workflow_step_traces
                        (run_id, step_index, step_name, input_json, output_json, status, error, duration_ms, created_at)
                    VALUES (?, ?, ?, ?, ?, 'succeeded', NULL, ?, ?)
                    """,
                    (
                        run_id,
                        idx,
                        step_name,
                        json.dumps(resolved_in, default=str),
                        json.dumps(out_obj, default=str),
                        dur,
                        utc_now_iso(),
                    ),
                )
            except Exception as exc:
                dur = round((time.perf_counter() - t0) * 1000.0, 2)
                status = "needs_self_heal"
                self_heal = {
                    "trigger": "step_exception",
                    "failed_step_index": idx,
                    "failed_step_name": step_name,
                    "error": str(exc),
                    "recommendation": f"Inspect step #{idx} ('{step_name}') inputs/schema and replay from step {idx} after patching.",
                }
                self.db.execute(
                    """
                    INSERT INTO workflow_step_traces
                        (run_id, step_index, step_name, input_json, output_json, status, error, duration_ms, created_at)
                    VALUES (?, ?, ?, ?, '{}', 'failed', ?, ?, ?)
                    """,
                    (
                        run_id,
                        idx,
                        step_name,
                        json.dumps(resolved_in, default=str),
                        str(exc),
                        dur,
                        utc_now_iso(),
                    ),
                )
                break

        if status == "succeeded" and wf["assertions"]:
            assertion_failures = _evaluate_assertions(wf["assertions"], last_output)
            if assertion_failures:
                status = "needs_self_heal"
                self_heal = {
                    "trigger": "semantic_assertion_failed",
                    "failures": assertion_failures,
                    "final_output": last_output,
                    "recommendation": "Semantic post-condition failed (zero-crash drift caught). Patch workflow step and replay.",
                }

        self.db.execute(
            """
            UPDATE workflow_runs
            SET status = ?, self_heal_json = ?, finished_at = ?
            WHERE id = ?
            """,
            (status, json.dumps(self_heal) if self_heal else None, utc_now_iso(), run_id),
        )
        return self.get_run(run_id)  # type: ignore[return-value]

    def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.query_one("SELECT * FROM workflow_runs WHERE id = ?", (run_id,))
        if not row:
            return None
        row["inputs"] = json.loads(row.pop("inputs_json"))
        row["self_heal"] = json.loads(row["self_heal_json"]) if row.get("self_heal_json") else None
        traces = self.db.query_all(
            "SELECT * FROM workflow_step_traces WHERE run_id = ? ORDER BY step_index ASC", (run_id,)
        )
        parsed_traces = []
        for t in traces:
            t["input"] = json.loads(t.pop("input_json"))
            t["output"] = json.loads(t.pop("output_json"))
            parsed_traces.append(t)
        row["traces"] = parsed_traces
        return row

    def replay_from_step(
        self,
        run_id: str,
        from_step: int,
        override_steps: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Replay Time-Machine: reuse steps 0..from_step-1 and re-run only from from_step onward."""
        prior = self.get_run(run_id)
        if not prior:
            raise KeyError(f"Run {run_id} not found")
        return self.run_workflow(
            wf_id=prior["workflow_id"],
            inputs=prior["inputs"],
            from_step=from_step,
            prior_traces=prior["traces"],
            override_steps=override_steps,
        )
