"""FastAPI Control Plane wiring all Phase 1 subsystems to REST + Web Studio UI."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from uap import __version__
from uap.core.config import Settings
from uap.core.hardware import HardwareGovernor
from uap.core.storage import LocalDatabase
from uap.memory.vault import MemoryVault
from uap.router.byok import BYOKRouter, BudgetExceededError, ProviderRoutingError
from uap.security.airlock import AirlockSession, EgressLeakBlockedError, classify_taint
from uap.security.approvals import ApprovalGate, ApprovalRequiredError, HashMismatchError
from uap.workflows.engine import WorkflowEngine


class ChatRequest(BaseModel):
    message: str
    provider: Optional[str] = None
    model: Optional[str] = None
    memory_query: Optional[str] = None
    task_id: Optional[str] = None
    fallback_providers: List[str] = Field(default_factory=list)
    api_key_override: Optional[str] = None
    base_url_override: Optional[str] = None


class HardwareCapRequest(BaseModel):
    max_ram_mb: int


class ShadowToggleRequest(BaseModel):
    enabled: bool


class AirlockTestRequest(BaseModel):
    text: str


class ApprovalRequestBody(BaseModel):
    action_type: str
    target: str
    payload: Dict[str, Any]
    env_snapshot: Dict[str, str] = Field(default_factory=dict)
    source: str = "user"
    is_write_or_privileged: bool = True


class ApprovalDecisionBody(BaseModel):
    approve: bool


class ApprovalExecuteBody(BaseModel):
    action_type: str
    target: str
    payload: Dict[str, Any]
    env_snapshot: Dict[str, str] = Field(default_factory=dict)


class HumanNoteBody(BaseModel):
    filename: str
    content: str
    scope: str = "GLOBAL_USER"


class AgentProposalBody(BaseModel):
    title: str
    content: str
    scope: str = "PROJECT_SCOPED"
    target_hemisphere: str = "agent"


class SupersedeBody(BaseModel):
    old_doc_id: str
    new_doc_id: str


class RollbackBody(BaseModel):
    commit_sha: str


class MountFolderBody(BaseModel):
    folder_path: str
    label: str


class WorkflowCreateBody(BaseModel):
    name: str
    description: str = ""
    parameters: Dict[str, str] = Field(default_factory=dict)
    steps: List[Dict[str, Any]]
    assertions: List[Dict[str, Any]] = Field(default_factory=list)
    frozen: bool = True


class WorkflowRunBody(BaseModel):
    inputs: Dict[str, Any] = Field(default_factory=dict)


class WorkflowReplayBody(BaseModel):
    from_step: int
    override_steps: Optional[List[Dict[str, Any]]] = None


class PlatformRuntime:
    """Holds all initialized live subsystems for a single Unified Agent Platform instance."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.db = LocalDatabase(self.settings.data_dir / "uap.db")
        self.hardware = HardwareGovernor(manual_cap_mb=self.settings.max_ram_mb_override)
        self.approvals = ApprovalGate(self.db, shadow_mode=self.settings.shadow_mode)
        self.router = BYOKRouter(self.settings, self.db, transport=transport)
        self.vault = MemoryVault(self.settings.vault_dir, self.db)
        self.workflows = WorkflowEngine(self.db, self.vault)


def create_app(
    settings: Optional[Settings] = None,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> FastAPI:
    rt = PlatformRuntime(settings=settings, transport=transport)
    app = FastAPI(title="Unified Agent Platform", version=__version__)
    app.state.runtime = rt

    studio_html_path = Path(__file__).resolve().parent.parent / "studio" / "index.html"

    @app.get("/", response_class=HTMLResponse)
    def serve_studio() -> str:
        return studio_html_path.read_text(encoding="utf-8")

    @app.get("/api/health")
    def health() -> Dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "shadow_mode": rt.approvals.shadow_mode,
            "pii_airlock": rt.settings.pii_airlock_enabled,
            "default_provider": rt.settings.default_provider,
            "default_model": rt.settings.default_model,
        }

    @app.get("/api/hardware")
    def get_hardware() -> Dict[str, Any]:
        return rt.hardware.snapshot().to_dict()

    @app.post("/api/hardware/cap")
    def set_hardware_cap(body: HardwareCapRequest) -> Dict[str, Any]:
        rt.hardware.set_manual_cap(body.max_ram_mb)
        return rt.hardware.snapshot().to_dict()

    @app.get("/api/providers")
    def list_providers() -> Dict[str, Any]:
        return {
            "default_provider": rt.settings.default_provider,
            "default_model": rt.settings.default_model,
            "providers": rt.router.list_providers(),
        }

    @app.get("/api/spend")
    def get_spend(task_id: Optional[str] = None) -> Dict[str, Any]:
        return rt.router.get_spend_summary(task_id=task_id)

    @app.post("/api/chat")
    async def chat_endpoint(body: ChatRequest) -> Dict[str, Any]:
        memory_context = ""
        if body.memory_query:
            hits = rt.vault.search(body.memory_query, limit=5)
            if hits:
                memory_context = "Relevant Vault Notes:\n" + "\n".join(
                    f"- [{h['rel_path']}]: {h['snippet']}" for h in hits
                )
        try:
            res = await rt.router.chat(
                messages=[{"role": "user", "content": body.message}],
                provider=body.provider,
                model=body.model,
                memory_context=memory_context,
                task_id=body.task_id,
                fallback_providers=body.fallback_providers,
                api_key_override=body.api_key_override,
                base_url_override=body.base_url_override,
            )
            return {
                "content": res.content,
                "provider": res.provider,
                "model": res.model,
                "task_id": res.task_id,
                "prompt_tokens": res.prompt_tokens,
                "completion_tokens": res.completion_tokens,
                "cached_tokens": res.cached_tokens,
                "usd_cost": res.usd_cost,
                "saved_usd": res.saved_usd,
                "pii_redacted_count": res.pii_redacted_count,
                "failover_attempts": res.failover_attempts,
            }
        except BudgetExceededError as exc:
            raise HTTPException(status_code=402, detail=str(exc))
        except EgressLeakBlockedError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ProviderRoutingError as exc:
            raise HTTPException(status_code=502, detail=str(exc))

    @app.post("/api/security/airlock-test")
    def test_airlock(body: AirlockTestRequest) -> Dict[str, Any]:
        session = AirlockSession()
        scrubbed = session.scrub(body.text)
        restored = session.restore(scrubbed)
        return {
            "scrubbed": scrubbed,
            "restored": restored,
            "redacted_count": session.redacted_count,
            "tokens": list(session.reverse_map.keys()),
        }

    @app.post("/api/security/shadow-mode")
    def toggle_shadow(body: ShadowToggleRequest) -> Dict[str, Any]:
        rt.approvals.shadow_mode = body.enabled
        return {"shadow_mode": rt.approvals.shadow_mode}

    @app.get("/api/approvals")
    def list_approvals(status: Optional[str] = None) -> Dict[str, Any]:
        return {"shadow_mode": rt.approvals.shadow_mode, "items": rt.approvals.list_all(status=status)}

    @app.post("/api/approvals/request")
    def request_approval(body: ApprovalRequestBody) -> Dict[str, Any]:
        taint = classify_taint(body.source)
        return rt.approvals.request_action(
            action_type=body.action_type,
            target=body.target,
            payload=body.payload,
            env_snapshot=body.env_snapshot,
            taint_level=taint,
            is_write_or_privileged=body.is_write_or_privileged,
        )

    @app.post("/api/approvals/{approval_id}/decide")
    def decide_approval(approval_id: str, body: ApprovalDecisionBody) -> Dict[str, Any]:
        try:
            return rt.approvals.decide(approval_id, approve=body.approve)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/api/approvals/{approval_id}/execute")
    def execute_approval(approval_id: str, body: ApprovalExecuteBody) -> Dict[str, Any]:
        try:
            result = rt.approvals.execute_verified(
                approval_id=approval_id,
                action_type=body.action_type,
                target=body.target,
                payload=body.payload,
                env_snapshot=body.env_snapshot,
                executor=lambda p: {"executed": True, "action_type": body.action_type, "target": body.target, "payload": p},
            )
            return {"status": "executed", "result": result}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ApprovalRequiredError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except HashMismatchError as exc:
            raise HTTPException(status_code=403, detail=str(exc))

    @app.get("/api/memory/search")
    def search_memory(q: str, limit: int = 10, include_superseded: bool = False) -> Dict[str, Any]:
        return {"query": q, "results": rt.vault.search(q, limit=limit, include_superseded=include_superseded)}

    @app.get("/api/memory/graph")
    def memory_graph() -> Dict[str, Any]:
        return rt.vault.get_graph()

    @app.get("/api/memory/history")
    def memory_history(limit: int = 20) -> Dict[str, Any]:
        return {"commits": rt.vault.list_history(limit=limit)}

    @app.post("/api/memory/human")
    def write_human(body: HumanNoteBody) -> Dict[str, Any]:
        try:
            return rt.vault.write_human_note(body.filename, body.content, scope=body.scope)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))

    @app.post("/api/memory/propose")
    def propose_agent(body: AgentProposalBody) -> Dict[str, Any]:
        try:
            return rt.vault.propose_agent_memory(
                title=body.title,
                content=body.content,
                scope=body.scope,
                target_hemisphere=body.target_hemisphere,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/memory/supersede")
    def supersede_memory(body: SupersedeBody) -> Dict[str, Any]:
        try:
            return rt.vault.supersede_note(body.old_doc_id, body.new_doc_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/api/memory/rollback")
    def rollback_memory(body: RollbackBody) -> Dict[str, Any]:
        try:
            return rt.vault.rollback(body.commit_sha)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/memory/mount")
    def mount_folder(body: MountFolderBody) -> Dict[str, Any]:
        try:
            return rt.vault.mount_external_folder(body.folder_path, body.label)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.get("/api/workflows")
    def list_workflows() -> Dict[str, Any]:
        return {"workflows": rt.workflows.list_workflows()}

    @app.post("/api/workflows")
    def create_workflow(body: WorkflowCreateBody) -> Dict[str, Any]:
        return rt.workflows.create_or_freeze_workflow(
            name=body.name,
            description=body.description,
            parameters=body.parameters,
            steps=body.steps,
            assertions=body.assertions,
            frozen=body.frozen,
        )

    @app.post("/api/workflows/{wf_id}/run")
    def run_workflow(wf_id: str, body: WorkflowRunBody) -> Dict[str, Any]:
        try:
            return rt.workflows.run_workflow(wf_id, inputs=body.inputs)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/api/workflows/runs/{run_id}/replay")
    def replay_workflow(run_id: str, body: WorkflowReplayBody) -> Dict[str, Any]:
        try:
            return rt.workflows.replay_from_step(
                run_id=run_id,
                from_step=body.from_step,
                override_steps=body.override_steps,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    return app
