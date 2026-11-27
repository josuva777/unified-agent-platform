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

    def build_agent_from_prompt(self, user_description: str, provider: str = "openrouter", model: str = "openrouter/free") -> Dict[str, Any]:
        """Chat-to-Agent Builder: turns plain English into a real saved agent with n8n nodes + editable code."""
        desc = user_description.strip()
        words = [w for w in desc.replace(",", " ").split() if len(w) > 2]
        name = " ".join(w.capitalize() for w in words[:3]) + " Agent" if words else "Custom Specialist Agent"
        system_prompt = (
            f"You are {name}. Your primary mission: {desc}. "
            "Be concise, use connected tools safely, respect Shadow Mode, and minimize token usage."
        )
        agent = self.create_agent(
            name=name,
            role=desc[:140],
            system_prompt=system_prompt,
            provider=provider,
            model=model,
        )
        return {**agent, "views": self.get_agent_views(agent["id"])}

    def get_agent_views(self, agent_id: str) -> Dict[str, Any]:
        """Return both n8n-style visual node graph AND runnable Python code for any agent."""
        agt = self.get_agent(agent_id)
        if not agt:
            raise KeyError(f"Agent '{agent_id}' not found")
        n8n_nodes = [
            {"id": "n1", "type": "trigger", "label": "Chat / Webhook Trigger", "x": 40, "y": 90},
            {"id": "n2", "type": "optimizer", "label": "Token Compressor (60%+) & PII Airlock", "x": 240, "y": 90},
            {"id": "n3", "type": "agent", "label": f"{agt['name']} ({agt['provider']}/{agt['model']})", "x": 480, "y": 90},
            {"id": "n4", "type": "tools", "label": f"Connectors & MCP ({len(agt['allowed_connectors'])} attached)", "x": 740, "y": 90},
            {"id": "n5", "type": "output", "label": "Shadow Gate & Response", "x": 980, "y": 90},
        ]
        n8n_edges = [
            {"from": "n1", "to": "n2"},
            {"from": "n2", "to": "n3"},
            {"from": "n3", "to": "n4"},
            {"from": "n4", "to": "n5"},
        ]
        code = (
            f"# Auto-generated runnable agent definition: {agt['name']}\n"
            "import asyncio\n"
            "from uap.api.server import PlatformRuntime\n\n"
            "async def run(prompt: str):\n"
            "    rt = PlatformRuntime()\n"
            "    res = await rt.router.chat(\n"
            "        messages=[{'role': 'user', 'content': prompt}],\n"
            f"        provider={agt['provider']!r},\n"
            f"        model={agt['model']!r},\n"
            f"        system_static={agt['system_prompt']!r},\n"
            "    )\n"
            "    return res.content\n\n"
            "if __name__ == '__main__':\n"
            "    print(asyncio.run(run('Run your primary task')))\n"
        )
        return {"agent_id": agent_id, "n8n_graph": {"nodes": n8n_nodes, "edges": n8n_edges}, "python_code": code}
