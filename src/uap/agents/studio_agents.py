"""Custom Multi-Agent Builder & Shared Blackboard Team Orchestrator."""

from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List, Optional

from uap.core.storage import LocalDatabase, utc_now_iso
from uap.router.byok import BYOKRouter


class AgentStudioManager:
    """
    Lets users create custom specialized agents inside Studio (custom role, persona,
    provider/model, connectors, budget cap, shadow mode) and group them into
    Multi-Agent Teams communicating via a typed SQLite Shared Blackboard (cutting token bloat).
    """

    def __init__(self, db: LocalDatabase, router: BYOKRouter) -> None:
        self.db = db
        self.router = router

    def create_agent(
        self,
        name: str,
        role: str,
        system_prompt: str,
        provider: str,
        model: str,
        persona: str = "developer",
        allowed_connectors: Optional[List[str]] = None,
        max_usd_per_task: float = 0.50,
        shadow_mode: bool = True,
    ) -> Dict[str, Any]:
        agent_id = f"agt_{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        self.db.execute(
            """
            INSERT INTO custom_agents
                (id, name, role, persona, system_prompt, provider, model, allowed_connectors_json, max_usd_per_task, shadow_mode, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                agent_id,
                name.strip(),
                role.strip(),
                persona.strip() or "developer",
                system_prompt.strip(),
                provider.strip().lower(),
                model.strip(),
                json.dumps(allowed_connectors or []),
                float(max_usd_per_task),
                1 if shadow_mode else 0,
                now,
                now,
            ),
        )
        return self.get_agent(agent_id)  # type: ignore[return-value]

    def get_agent(self, agent_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.query_one("SELECT * FROM custom_agents WHERE id = ?", (agent_id,))
        if not row:
            return None
        row["allowed_connectors"] = json.loads(row.pop("allowed_connectors_json"))
        row["shadow_mode"] = bool(row["shadow_mode"])
        return row

    def list_agents(self) -> List[Dict[str, Any]]:
        rows = self.db.query_all("SELECT * FROM custom_agents ORDER BY created_at DESC")
        out = []
        for r in rows:
            r["allowed_connectors"] = json.loads(r.pop("allowed_connectors_json"))
            r["shadow_mode"] = bool(r["shadow_mode"])
            out.append(r)
        return out

    def delete_agent(self, agent_id: str) -> Dict[str, Any]:
        self.db.execute("DELETE FROM custom_agents WHERE id = ?", (agent_id,))
        return {"deleted": agent_id}

    def create_team(self, name: str, description: str, agent_ids: List[str]) -> Dict[str, Any]:
        if not agent_ids:
            raise ValueError("A multi-agent team needs at least 1 agent.")
        for aid in agent_ids:
            if not self.get_agent(aid):
                raise KeyError(f"Agent '{aid}' not found")
        team_id = f"team_{uuid.uuid4().hex[:10]}"
        self.db.execute(
            """
            INSERT INTO agent_teams (id, name, description, agent_ids_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (team_id, name.strip(), description.strip(), json.dumps(agent_ids), utc_now_iso()),
        )
        return self.get_team(team_id)  # type: ignore[return-value]

    def get_team(self, team_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.query_one("SELECT * FROM agent_teams WHERE id = ?", (team_id,))
        if not row:
            return None
        row["agent_ids"] = json.loads(row.pop("agent_ids_json"))
        return row

    def list_teams(self) -> List[Dict[str, Any]]:
        rows = self.db.query_all("SELECT * FROM agent_teams ORDER BY created_at DESC")
        out = []
        for r in rows:
            r["agent_ids"] = json.loads(r.pop("agent_ids_json"))
            out.append(r)
        return out

    def get_blackboard(self, run_id: str) -> List[Dict[str, Any]]:
        rows = self.db.query_all(
            "SELECT * FROM blackboard_entries WHERE run_id = ? ORDER BY id ASC", (run_id,)
        )
        for r in rows:
            r["value"] = json.loads(r.pop("value_json"))
        return rows

    async def run_team(self, team_id: str, goal: str) -> Dict[str, Any]:
        """
        Execute a Multi-Agent Team over a typed Shared Blackboard:
        Each agent reads compact structured JSON from prior agents (never long prose chains)
        and writes its own structured output slot to the SQLite Blackboard.
        """
        team = self.get_team(team_id)
        if not team:
            raise KeyError(f"Team '{team_id}' not found")

        run_id = f"trun_{uuid.uuid4().hex[:10]}"
        blackboard: Dict[str, Any] = {"goal": goal, "steps": {}}
        self.db.execute(
            """
            INSERT INTO blackboard_entries (run_id, team_id, agent_id, slot_key, value_json, created_at)
            VALUES (?, ?, 'user', 'goal', ?, ?)
            """,
            (run_id, team_id, json.dumps({"goal": goal}), utc_now_iso()),
        )

        outputs: List[Dict[str, Any]] = []
        total_usd = 0.0
        for idx, aid in enumerate(team["agent_ids"]):
            agent = self.get_agent(aid)
            if not agent:
                continue
            compact_state = json.dumps(blackboard, separators=(",", ":"))
            res = await self.router.chat(
                messages=[
                    {
                        "role": "user",
                        "content": (
                            f"Shared Blackboard State (JSON): {compact_state}\n\n"
                            f"Execute your role ({agent['role']}) concisely for the goal above."
                        ),
                    }
                ],
                provider=agent["provider"],
                model=agent["model"],
                system_static=agent["system_prompt"],
                task_id=f"{run_id}_{idx}",
            )
            slot_key = f"agent_{idx}_{agent['name'].lower().replace(' ', '_')}"
            slot_val = {
                "agent_id": aid,
                "agent_name": agent["name"],
                "role": agent["role"],
                "output": res.content,
                "usd_cost": res.usd_cost,
            }
            blackboard["steps"][slot_key] = slot_val
            total_usd = round(total_usd + res.usd_cost, 6)
            self.db.execute(
                """
                INSERT INTO blackboard_entries (run_id, team_id, agent_id, slot_key, value_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (run_id, team_id, aid, slot_key, json.dumps(slot_val), utc_now_iso()),
            )
            outputs.append(slot_val)

        return {
            "run_id": run_id,
            "team_id": team_id,
            "team_name": team["name"],
            "goal": goal,
            "total_usd": total_usd,
            "blackboard": blackboard,
            "agent_outputs": outputs,
        }
