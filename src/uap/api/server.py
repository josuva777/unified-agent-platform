"""FastAPI Control Plane wiring all Phase 1 + Phase 2 subsystems to REST, A2A, and Web Studio UI."""

from __future__ import annotations

import base64
import hmac
import ipaddress
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from uap import __version__
from uap.agents.studio_agents import AgentStudioManager
from uap.coding.ast_guard import build_shift_left_symbol_prompt, check_diff_for_duplication, index_repository_ast
from uap.coding.worktree_swarm import run_speculative_swarm_race
from uap.proactive.watchers import ProactiveEngine
from uap.studio.kanban import KanbanAndSketchManager
from uap.suites.everyday import EverydaySuites
from uap.browser.cdp_adapter import BrowserAutomationController
from uap.catalog.builtin_catalog import BuiltinToolCatalog
from uap.packaging.agentpack import AgentPackManager
from uap.resilience.offline_outbox import OfflineResilienceManager
from uap.advanced.futuristic import FuturisticSuite
from uap.compute.remote_manager import RemoteComputeManager
from uap.connectors.hub import ConnectorsHub
from uap.core.config import Settings
from uap.core.hardware import HardwareGovernor
from uap.core.storage import LocalDatabase
from uap.memory.vault import MemoryVault
from uap.protocols.mcp import MCPManager, RugPullDetectedError, build_a2a_agent_card
from uap.router.byok import BYOKRouter, BudgetExceededError, ProviderRoutingError
from uap.router.provider_store import ProviderStore
from uap.security.airlock import AirlockSession, EgressLeakBlockedError, classify_taint
from uap.security.approvals import ApprovalGate, ApprovalRequiredError, HashMismatchError
from uap.workflows.engine import WorkflowEngine


class ChatRequest(BaseModel):
    message: str
    provider: Optional[str] = None
    model: Optional[str] = None
    mode: Optional[str] = None
    agent_id: Optional[str] = None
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


# Phase 2 Request Schemas
class ProviderUpsertBody(BaseModel):
    name: str
    label: str = ""
    base_url: str = ""
    default_model: str = ""
    api_keys: List[str] = Field(default_factory=list)
    protocol: str = "openai"
    set_as_default: bool = False


class ProviderTestBody(BaseModel):
    model: Optional[str] = None


class CustomAgentCreateBody(BaseModel):
    name: str
    role: str
    system_prompt: str
    provider: str = "openrouter"
    model: str = "openrouter/free"
    persona: str = "developer"
    allowed_connectors: List[str] = Field(default_factory=list)
    max_usd_per_task: float = 0.50
    shadow_mode: bool = True


class TeamCreateBody(BaseModel):
    name: str
    description: str = ""
    agent_ids: List[str]


class TeamRunBody(BaseModel):
    goal: str


class ConnectorCreateBody(BaseModel):
    kind: str
    name: str
    category: str = "developer"
    config: Dict[str, Any] = Field(default_factory=dict)
    secret_value: str = ""


class ConnectorQueryBody(BaseModel):
    sql: str
    limit: int = Field(default=50, ge=1, le=500)


class MCPRegisterBody(BaseModel):
    name: str
    category: str = "custom"
    transport: str = "http"
    command_or_url: str
    tools: List[Dict[str, Any]] = Field(default_factory=list)


class MCPVerifyBody(BaseModel):
    live_tools: List[Dict[str, Any]]


class MCPRouteBody(BaseModel):
    prompt: str
    top_k: int = 4




# Phase 3 Request Schemas
class ASTIndexBody(BaseModel):
    repo_path: str
    max_files: int = 300


class ShiftLeftBody(BaseModel):
    repo_path: str
    task: str
    top_k: int = 8


class AntiBloatBody(BaseModel):
    repo_path: str
    proposed_code: str


class SwarmRaceBody(BaseModel):
    repo_path: str
    candidates: List[Dict[str, Any]]
    test_command: List[str]
    timeout_sec: int = Field(default=20, ge=1, le=120)


class KanbanCardBody(BaseModel):
    title: str
    description: str = ""
    column_name: str = "Backlog"
    priority: str = "medium"


class KanbanMoveBody(BaseModel):
    column_name: str


class ContextSnapshotBody(BaseModel):
    project_name: str
    open_files: List[str] = Field(default_factory=list)
    active_notes: str = ""


class SketchCompileBody(BaseModel):
    name: str
    boxes: List[Dict[str, str]]


class WatcherIngestBody(BaseModel):
    source: str
    event_type: str
    payload: Dict[str, Any] = Field(default_factory=dict)
    threshold: float = 0.60


class PocketCommandBody(BaseModel):
    channel: str
    sender: str = "owner"
    command_text: str


class StrictGroundBody(BaseModel):
    question: str
    limit: int = 5


class FlashcardCreateBody(BaseModel):
    front: str
    back: str
    deck: str = "default"
    source_ref: str = ""


class FlashcardReviewBody(BaseModel):
    quality: int


class ReverseAPIBody(BaseModel):
    curl_command: str


class CSVAnalyzeBody(BaseModel):
    csv_text: str




# Phase 4 Request Schemas
class CatalogSearchBody(BaseModel):
    query: str
    profession: Optional[str] = None
    top_k: int = 5


class IntentPackBody(BaseModel):
    intent: str


class AgentPackExportBody(BaseModel):
    name: str
    agent_id: Optional[str] = None
    workflow_id: Optional[str] = None


class AgentPackImportBody(BaseModel):
    archive_b64: str


class RegressionSaveBody(BaseModel):
    name: str
    workflow_id: str
    inputs: Dict[str, Any] = Field(default_factory=dict)
    expected_status: str = "succeeded"


class OfflineModeBody(BaseModel):
    enabled: bool


class OfflineQueueBody(BaseModel):
    task_type: str
    payload: Dict[str, Any] = Field(default_factory=dict)
    reason: str = "offline_airplane_mode"


class BrowserSessionCreateBody(BaseModel):
    url: str
    engine: str = "lightpanda_cdp"
    webmcp_tools: List[str] = Field(default_factory=list)


class BrowserHandoffBody(BaseModel):
    challenge_type: str = "cloudflare_turnstile"




# Phase 5 Request Schemas
class TimeMachineRecordBody(BaseModel):
    app_name: str
    action: str
    payload: Dict[str, Any] = Field(default_factory=dict)
    compensating_rollback: Dict[str, Any] = Field(default_factory=dict)
    delay_seconds: int = 60


class TwinRuleBody(BaseModel):
    category: str = "general"
    rule_text: str


class MicroAppBody(BaseModel):
    template: str
    title: str = "Mini App"
    config: Dict[str, Any] = Field(default_factory=dict)


class CapsuleCreateBody(BaseModel):
    name: str
    excerpts: List[str]
    expires_hours: int = 24
    max_chars_per_reply: int = 280


class CapsuleQueryBody(BaseModel):
    question: str


class ImmunizerValidateBody(BaseModel):
    skill_id: str
    patch: Dict[str, Any]


class ExoPeerBody(BaseModel):
    device_name: str
    ram_gb: float
    vram_gb: float = 0.0
    transport: str = "lan_wifi"


class ExoDispatchBody(BaseModel):
    required_vram_gb: float = 0.0


class KaggleJobBody(BaseModel):
    username: str
    slug: str
    script_filename: str = "run_job.py"
    enable_gpu: bool = False
    weekly_gpu_hours_used: float = 0.0


class GPUBurstBody(BaseModel):
    provider: str = "modal"
    gpu_type: str = "H100"
    max_minutes: int = 15
    hourly_rate_usd: float = 0.50




class ModeOverrideBody(BaseModel):
    mode: str
    provider: str
    model: str


class AgentFromChatBody(BaseModel):
    description: str
    provider: Optional[str] = None
    model: Optional[str] = None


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
        self.provider_store = ProviderStore(self.settings, self.db, transport=transport)
        self.router = BYOKRouter(self.settings, self.db, transport=transport)
        self.vault = MemoryVault(self.settings.vault_dir, self.db)
        self.workflows = WorkflowEngine(self.db, self.vault)
        self.agent_studio = AgentStudioManager(self.db, self.router)
        self.connectors = ConnectorsHub(self.db, self.vault, transport=transport)
        self.mcp = MCPManager(self.db)
        self.kanban = KanbanAndSketchManager(self.db, self.workflows)
        self.proactive = ProactiveEngine(self.db, self.approvals)
        self.suites = EverydaySuites(self.db)
        self.catalog = BuiltinToolCatalog(self.settings.data_dir / 'catalog_500.json.gz')
        self.agentpack = AgentPackManager(self.db, self.workflows)
        self.offline = OfflineResilienceManager(self.db)
        self.browser = BrowserAutomationController(self.db)
        self.futuristic = FuturisticSuite(self.db)
        self.remote_compute = RemoteComputeManager(self.db)


def create_app(
    settings: Optional[Settings] = None,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    if settings.api_token and len(settings.api_token) < 32:
        raise ValueError("UAP_API_TOKEN must contain at least 32 characters.")
    rt = PlatformRuntime(settings=settings, transport=transport)
    app = FastAPI(title="Unified Agent Platform", version=__version__)
    app.state.runtime = rt

    @app.middleware("http")
    async def protect_control_plane(request, call_next):
        path = request.url.path
        if not (path.startswith("/api/") or path == "/.well-known/agent-card.json"):
            return await call_next(request)
        if path == "/api/health":
            return await call_next(request)

        if rt.settings.api_token:
            scheme, separator, supplied_token = request.headers.get("authorization", "").partition(" ")
            if (
                not separator
                or scheme.lower() != "bearer"
                or not hmac.compare_digest(
                    supplied_token.encode("utf-8"),
                    rt.settings.api_token.encode("utf-8"),
                )
            ):
                return JSONResponse(
                    {"detail": "A valid bearer token is required."},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
        else:
            bind_host = rt.settings.host.strip().strip("[]").lower()
            try:
                loopback_bind = bind_host == "localhost" or ipaddress.ip_address(bind_host).is_loopback
            except ValueError:
                loopback_bind = False

            if not loopback_bind:
                return JSONResponse(
                    {"detail": "Remote control-plane access requires UAP_API_TOKEN."},
                    status_code=403,
                )

        return await call_next(request)

    studio_dist_path = Path(__file__).resolve().parent.parent / "studio" / "dist"
    studio_html_path = studio_dist_path / "index.html"

    @app.get("/", response_class=HTMLResponse)
    def serve_studio() -> HTMLResponse:
        html = studio_html_path.read_text(encoding="utf-8")
        csp = (
            "default-src 'self'; "
            "script-src 'self'; style-src 'self'; font-src 'self'; "
            "connect-src 'self' http://127.0.0.1:8420; img-src 'self' data:; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
        )
        return HTMLResponse(
            html,
            headers={
                "Content-Security-Policy": csp,
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY",
            },
        )

    app.mount(
        "/assets",
        StaticFiles(directory=str(studio_dist_path / "assets")),
        name="studio-assets",
    )

    @app.get("/.well-known/agent-card.json")
    def a2a_agent_card() -> Dict[str, Any]:
        return build_a2a_agent_card(rt.settings.host, rt.settings.port, rt.mcp.list_servers())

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

    # Providers & In-UI Key Manager
    @app.get("/api/providers")
    def list_providers() -> Dict[str, Any]:
        return rt.provider_store.list_all_public()

    @app.post("/api/providers/manage")
    def upsert_provider(body: ProviderUpsertBody) -> Dict[str, Any]:
        try:
            return rt.provider_store.upsert_provider(
                name=body.name,
                label=body.label,
                base_url=body.base_url,
                default_model=body.default_model,
                api_keys=body.api_keys,
                protocol=body.protocol,
                set_as_default=body.set_as_default,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.delete("/api/providers/manage/{name}")
    def delete_provider(name: str) -> Dict[str, Any]:
        return rt.provider_store.delete_provider(name)

    @app.post("/api/providers/{name}/test")
    async def test_provider(name: str, body: Optional[ProviderTestBody] = None) -> Dict[str, Any]:
        try:
            return await rt.provider_store.test_connection(name, model_override=body.model if body else None)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.get("/api/spend")
    def get_spend(task_id: Optional[str] = None) -> Dict[str, Any]:
        return rt.router.get_spend_summary(task_id=task_id)

    @app.post("/api/chat")
    async def chat_endpoint(body: ChatRequest) -> Dict[str, Any]:
        system_static = "You are Unified Agent Platform, a concise, accurate, local-first AI assistant."
        prov = body.provider
        model = body.model
        if body.mode and not model:
            resolved = rt.provider_store.resolve_mode_route(body.mode)
            prov = prov or resolved['provider']
            model = model or resolved['model']
        if body.agent_id:
            agt = rt.agent_studio.get_agent(body.agent_id)
            if not agt:
                raise HTTPException(status_code=404, detail=f"Custom agent '{body.agent_id}' not found")
            system_static = agt["system_prompt"]
            prov = prov or agt["provider"]
            model = model or agt["model"]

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
                provider=prov,
                model=model,
                system_static=system_static,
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
                "tokens_saved_est": res.tokens_saved_est,
                "token_reduction_pct": res.token_reduction_pct,
                "failover_attempts": res.failover_attempts,
            }
        except BudgetExceededError as exc:
            raise HTTPException(status_code=402, detail=str(exc))
        except EgressLeakBlockedError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ProviderRoutingError as exc:
            raise HTTPException(status_code=502, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # Security & Shadow Inbox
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

    # Memory Vault & Obsidian-style Graph
    @app.get("/api/memory/search")
    def search_memory(q: str, limit: int = 10, include_superseded: bool = False) -> Dict[str, Any]:
        return {"query": q, "results": rt.vault.search(q, limit=limit, include_superseded=include_superseded)}

    @app.get("/api/memory/note/{doc_id}")
    def get_memory_note(doc_id: str) -> Dict[str, Any]:
        row = rt.db.query_one("SELECT * FROM memory_docs WHERE doc_id = ?", (doc_id,))
        if not row:
            raise HTTPException(status_code=404, detail="Note not found")
        return row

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

    # Workflows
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

    # Phase 2: Custom Multi-Agent Builder & Shared Blackboard Teams
    @app.get("/api/agents")
    def list_agents() -> Dict[str, Any]:
        return {"agents": rt.agent_studio.list_agents()}

    @app.post("/api/agents")
    def create_agent(body: CustomAgentCreateBody) -> Dict[str, Any]:
        return rt.agent_studio.create_agent(
            name=body.name,
            role=body.role,
            system_prompt=body.system_prompt,
            provider=body.provider,
            model=body.model,
            persona=body.persona,
            allowed_connectors=body.allowed_connectors,
            max_usd_per_task=body.max_usd_per_task,
            shadow_mode=body.shadow_mode,
        )

    @app.delete("/api/agents/{agent_id}")
    def delete_agent(agent_id: str) -> Dict[str, Any]:
        return rt.agent_studio.delete_agent(agent_id)

    @app.get("/api/teams")
    def list_teams() -> Dict[str, Any]:
        return {"teams": rt.agent_studio.list_teams()}

    @app.post("/api/teams")
    def create_team(body: TeamCreateBody) -> Dict[str, Any]:
        try:
            return rt.agent_studio.create_team(body.name, body.description, body.agent_ids)
        except (ValueError, KeyError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/teams/{team_id}/run")
    async def run_team(team_id: str, body: TeamRunBody) -> Dict[str, Any]:
        try:
            return await rt.agent_studio.run_team(team_id, body.goal)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except (BudgetExceededError, ProviderRoutingError) as exc:
            raise HTTPException(status_code=502, detail=str(exc))

    # Phase 2: Universal Live Connectors Hub
    @app.get("/api/connectors")
    def list_connectors() -> Dict[str, Any]:
        return {"connectors": rt.connectors.list_connectors()}

    @app.post("/api/connectors")
    def create_connector(body: ConnectorCreateBody) -> Dict[str, Any]:
        try:
            return rt.connectors.create_connector(
                kind=body.kind,
                name=body.name,
                config=body.config,
                category=body.category,
                secret_value=body.secret_value,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.delete("/api/connectors/{connector_id}")
    def delete_connector(connector_id: str) -> Dict[str, Any]:
        return rt.connectors.delete_connector(connector_id)

    @app.post("/api/connectors/{connector_id}/check")
    async def check_connector(connector_id: str) -> Dict[str, Any]:
        try:
            return await rt.connectors.check_connector(connector_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/connectors/{connector_id}/query")
    def query_connector(connector_id: str, body: ConnectorQueryBody) -> Dict[str, Any]:
        try:
            return rt.connectors.query_sqlite_readonly(connector_id, body.sql, limit=body.limit)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # Phase 2: MCP 15 Presets, Rug-Pull Lock & Zero-Token Tool Router
    @app.get("/api/mcp/presets")
    def list_mcp_presets() -> Dict[str, Any]:
        return {"presets": rt.mcp.list_presets()}

    @app.post("/api/mcp/presets/{preset_id}/install")
    def install_mcp_preset(preset_id: str) -> Dict[str, Any]:
        try:
            return rt.mcp.install_preset(preset_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.get("/api/mcp/servers")
    def list_mcp_servers() -> Dict[str, Any]:
        return {"servers": rt.mcp.list_servers()}

    @app.post("/api/mcp/servers")
    def register_mcp_server(body: MCPRegisterBody) -> Dict[str, Any]:
        return rt.mcp.register_server(
            name=body.name,
            category=body.category,
            transport=body.transport,
            command_or_url=body.command_or_url,
            tools=body.tools,
        )

    @app.post("/api/mcp/servers/{server_id}/verify")
    def verify_mcp_server(server_id: str, body: MCPVerifyBody) -> Dict[str, Any]:
        try:
            return rt.mcp.verify_rug_pull(server_id, body.live_tools)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except RugPullDetectedError as exc:
            raise HTTPException(status_code=403, detail=str(exc))

    @app.post("/api/mcp/route")
    def route_mcp_tools(body: MCPRouteBody) -> Dict[str, Any]:
        return rt.mcp.route_tools_zero_token(body.prompt, top_k=body.top_k)

    # Phase 3: Coding Powerhouse (AST Guard + Git Worktree Swarm Racing)
    @app.post("/api/coding/ast-index")
    def coding_ast_index(body: ASTIndexBody) -> Dict[str, Any]:
        try:
            return index_repository_ast(body.repo_path, max_files=body.max_files)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/api/coding/shift-left")
    def coding_shift_left(body: ShiftLeftBody) -> Dict[str, Any]:
        try:
            return build_shift_left_symbol_prompt(body.repo_path, body.task, top_k=body.top_k)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/api/coding/anti-bloat-check")
    def coding_anti_bloat(body: AntiBloatBody) -> Dict[str, Any]:
        try:
            return check_diff_for_duplication(body.repo_path, body.proposed_code)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/api/coding/swarm-race")
    def coding_swarm_race(body: SwarmRaceBody) -> Dict[str, Any]:
        if not rt.settings.api_token:
            raise HTTPException(
                status_code=403,
                detail="Set UAP_API_TOKEN to enable the code-executing swarm endpoint.",
            )
        try:
            return run_speculative_swarm_race(
                repo_path=body.repo_path,
                candidates=body.candidates,
                test_command=body.test_command,
                timeout_sec=body.timeout_sec,
            )
        except (ValueError, PermissionError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # Phase 3: Autonomous Kanban, Ceremony Killer & Sketch-to-Agent
    @app.get("/api/kanban/cards")
    def kanban_list() -> Dict[str, Any]:
        return rt.kanban.list_cards()

    @app.post("/api/kanban/cards")
    def kanban_create(body: KanbanCardBody) -> Dict[str, Any]:
        return rt.kanban.create_card(
            title=body.title,
            description=body.description,
            column_name=body.column_name,
            priority=body.priority,
        )

    @app.post("/api/kanban/cards/{card_id}/move")
    def kanban_move(card_id: str, body: KanbanMoveBody) -> Dict[str, Any]:
        try:
            return rt.kanban.move_card(card_id, body.column_name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/kanban/snapshot")
    def kanban_snapshot(body: ContextSnapshotBody) -> Dict[str, Any]:
        return rt.kanban.save_context_snapshot(body.project_name, body.open_files, body.active_notes)

    @app.get("/api/kanban/standup")
    def kanban_standup() -> Dict[str, Any]:
        return rt.kanban.draft_ceremony_standup()

    @app.post("/api/sketch/compile")
    def sketch_compile(body: SketchCompileBody) -> Dict[str, Any]:
        try:
            return rt.kanban.compile_sketch_to_workflow(body.name, body.boxes)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # Phase 3: Proactive Watchers, Morning Pulse & Pocket Gateway
    @app.post("/api/watchers/ingest")
    def watcher_ingest(body: WatcherIngestBody) -> Dict[str, Any]:
        return rt.proactive.ingest_event(body.source, body.event_type, body.payload, threshold=body.threshold)

    @app.get("/api/proactive/morning-pulse")
    def proactive_pulse() -> Dict[str, Any]:
        return rt.proactive.generate_morning_pulse()

    @app.post("/api/pocket/command")
    def pocket_command(body: PocketCommandBody) -> Dict[str, Any]:
        try:
            return rt.proactive.handle_pocket_command(body.channel, body.sender, body.command_text)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    # Phase 3: Everyday Software Suites
    @app.post("/api/suites/strict-ground")
    def suites_strict_ground(body: StrictGroundBody) -> Dict[str, Any]:
        return rt.suites.strict_grounded_query(body.question, limit=body.limit)

    @app.get("/api/suites/flashcards")
    def suites_list_flashcards(deck: Optional[str] = None) -> Dict[str, Any]:
        return {"flashcards": rt.suites.list_flashcards(deck=deck)}

    @app.post("/api/suites/flashcards")
    def suites_create_flashcard(body: FlashcardCreateBody) -> Dict[str, Any]:
        return rt.suites.create_flashcard(body.front, body.back, deck=body.deck, source_ref=body.source_ref)

    @app.post("/api/suites/flashcards/{card_id}/review")
    def suites_review_flashcard(card_id: str, body: FlashcardReviewBody) -> Dict[str, Any]:
        try:
            return rt.suites.review_flashcard_sm2(card_id, body.quality)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/api/suites/reverse-api")
    def suites_reverse_api(body: ReverseAPIBody) -> Dict[str, Any]:
        try:
            return rt.suites.harvest_curl_to_api_tool(body.curl_command)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/suites/csv-analyze")
    def suites_csv_analyze(body: CSVAnalyzeBody) -> Dict[str, Any]:
        return rt.suites.analyze_csv_local(body.csv_text)

    # Phase 4: 540+ Compressed Built-In Tool Catalog & Intent-to-Pack Auto-Assembler
    @app.get("/api/catalog/stats")
    def catalog_stats() -> Dict[str, Any]:
        return rt.catalog.stats()

    @app.post("/api/catalog/search")
    def catalog_search(body: CatalogSearchBody) -> Dict[str, Any]:
        return rt.catalog.search(body.query, profession=body.profession, top_k=body.top_k)

    @app.post("/api/catalog/intent-pack")
    def catalog_intent_pack(body: IntentPackBody) -> Dict[str, Any]:
        return rt.catalog.assemble_intent_pack(body.intent)

    # Phase 4: .agentpack Portable Export/Import & Regression Suite
    @app.post("/api/agentpack/export")
    def agentpack_export(body: AgentPackExportBody) -> Dict[str, Any]:
        res = rt.agentpack.export_agentpack(body.name, agent_id=body.agent_id, workflow_id=body.workflow_id)
        archive_b64 = base64.b64encode(res.pop("archive_bytes")).decode("ascii")
        res["archive_b64"] = archive_b64
        return res

    @app.post("/api/agentpack/import")
    def agentpack_import(body: AgentPackImportBody) -> Dict[str, Any]:
        try:
            raw = base64.b64decode(body.archive_b64.encode("ascii"))
            return rt.agentpack.import_agentpack(raw)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/regression/save")
    def regression_save(body: RegressionSaveBody) -> Dict[str, Any]:
        return rt.agentpack.save_regression_test(
            body.name, body.workflow_id, body.inputs, expected_status=body.expected_status
        )

    @app.post("/api/regression/run")
    def regression_run() -> Dict[str, Any]:
        return rt.agentpack.run_all_regression_tests()

    # Phase 4: Offline Airplane Mode & Durable SQLite Outbox
    @app.post("/api/offline/mode")
    def offline_set_mode(body: OfflineModeBody) -> Dict[str, Any]:
        return rt.offline.set_offline_mode(body.enabled)

    @app.post("/api/offline/queue")
    def offline_queue(body: OfflineQueueBody) -> Dict[str, Any]:
        return rt.offline.queue_cloud_task(body.task_type, body.payload, reason=body.reason)

    @app.get("/api/offline/outbox")
    def offline_list() -> Dict[str, Any]:
        return {"offline_mode": rt.offline.offline_mode, "queued": rt.offline.list_queued()}

    @app.post("/api/offline/flush")
    def offline_flush() -> Dict[str, Any]:
        try:
            return rt.offline.flush_outbox()
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    # Phase 4: Lightpanda/CDP + WebMCP + Ghost-Hands Handoff
    @app.post("/api/browser/sessions")
    def browser_create(body: BrowserSessionCreateBody) -> Dict[str, Any]:
        return rt.browser.create_session(body.url, engine=body.engine, webmcp_tools=body.webmcp_tools)

    @app.post("/api/browser/sessions/{session_id}/handoff")
    def browser_handoff(session_id: str, body: BrowserHandoffBody) -> Dict[str, Any]:
        try:
            return rt.browser.trigger_ghost_hands_handoff(session_id, challenge_type=body.challenge_type)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/api/browser/sessions/{session_id}/resume")
    def browser_resume(session_id: str) -> Dict[str, Any]:
        try:
            return rt.browser.resume_after_human_handoff(session_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    # Phase 5: Advanced / Futuristic Capabilities & Optional Remote Compute
    @app.post("/api/advanced/time-machine/record")
    def tm_record(body: TimeMachineRecordBody) -> Dict[str, Any]:
        return rt.futuristic.record_action(
            body.app_name, body.action, body.payload, body.compensating_rollback, delay_seconds=body.delay_seconds
        )

    @app.post("/api/advanced/time-machine/{action_id}/rewind")
    def tm_rewind(action_id: str) -> Dict[str, Any]:
        try:
            return rt.futuristic.rewind_slider(action_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.get("/api/advanced/twin/rules")
    def twin_list() -> Dict[str, Any]:
        return {"rules": rt.futuristic.list_style_rules()}

    @app.post("/api/advanced/twin/rules")
    def twin_learn(body: TwinRuleBody) -> Dict[str, Any]:
        try:
            return rt.futuristic.learn_style_rule(body.category, body.rule_text)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))

    @app.delete("/api/advanced/twin/rules/{rule_id}")
    def twin_delete(rule_id: str) -> Dict[str, Any]:
        return rt.futuristic.delete_style_rule(rule_id)

    @app.post("/api/advanced/micro-app")
    def micro_app_create(body: MicroAppBody) -> Dict[str, Any]:
        try:
            return rt.futuristic.synthesize_micro_app(body.template, body.title, body.config)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/advanced/capsules")
    def capsule_create(body: CapsuleCreateBody) -> Dict[str, Any]:
        return rt.futuristic.create_vault_capsule(
            body.name, body.excerpts, expires_hours=body.expires_hours, max_chars_per_reply=body.max_chars_per_reply
        )

    @app.post("/api/advanced/capsules/{capsule_id}/query")
    def capsule_query(capsule_id: str, body: CapsuleQueryBody) -> Dict[str, Any]:
        try:
            return rt.futuristic.query_vault_capsule(capsule_id, body.question)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))

    @app.post("/api/advanced/immunizer/validate")
    def immunizer_validate(body: ImmunizerValidateBody) -> Dict[str, Any]:
        try:
            return rt.futuristic.validate_immunizer_patch(body.skill_id, body.patch)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))

    @app.post("/api/advanced/exo/peers")
    def exo_register(body: ExoPeerBody) -> Dict[str, Any]:
        return rt.futuristic.register_exo_peer(body.device_name, body.ram_gb, body.vram_gb, body.transport)

    @app.post("/api/advanced/exo/dispatch")
    def exo_dispatch(body: ExoDispatchBody) -> Dict[str, Any]:
        return rt.futuristic.dispatch_exo_task(required_vram_gb=body.required_vram_gb)

    @app.post("/api/compute/kaggle")
    def compute_kaggle(body: KaggleJobBody) -> Dict[str, Any]:
        try:
            return rt.remote_compute.prepare_kaggle_job(
                body.username, body.slug, body.script_filename, body.enable_gpu, body.weekly_gpu_hours_used
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=429, detail=str(exc))

    @app.post("/api/compute/gpu-burst")
    def compute_burst(body: GPUBurstBody) -> Dict[str, Any]:
        try:
            return rt.remote_compute.plan_cloud_gpu_burst(
                body.provider, body.gpu_type, body.max_minutes, body.hourly_rate_usd
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/compute/jobs")
    def compute_jobs() -> Dict[str, Any]:
        return {"jobs": rt.remote_compute.list_jobs()}

    # v1.1: Live Model Auto-Discovery, 4-Mode Router & Chat-to-Agent / n8n-Code Views
    @app.get("/api/providers/{name}/models")
    async def discover_provider_models(name: str) -> Dict[str, Any]:
        try:
            return await rt.provider_store.discover_models(name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.get("/api/modes/resolve")
    def resolve_mode(mode: str = "normal") -> Dict[str, Any]:
        return {"mode": mode, **rt.provider_store.resolve_mode_route(mode), "overrides": rt.provider_store.get_mode_overrides()}

    @app.post("/api/modes/override")
    def set_mode_override(body: ModeOverrideBody) -> Dict[str, Any]:
        try:
            return rt.provider_store.set_mode_override(body.mode, body.provider, body.model)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/agents/build-from-chat")
    def build_agent_from_chat(body: AgentFromChatBody) -> Dict[str, Any]:
        route = rt.provider_store.resolve_mode_route("normal")
        return rt.agent_studio.build_agent_from_prompt(
            body.description,
            provider=body.provider or route["provider"],
            model=body.model or route["model"],
        )

    @app.get("/api/agents/{agent_id}/views")
    def get_agent_views(agent_id: str) -> Dict[str, Any]:
        try:
            return rt.agent_studio.get_agent_views(agent_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    return app
