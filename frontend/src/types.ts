export type Mode = "fast" | "normal" | "high" | "xhigh";
export type Tab = "chat" | "agents" | "keys" | "tools" | "vault" | "connectors" | "safety";

export interface Provider {
  name: string;
  label: string;
  ready: boolean;
  configured_keys: number;
  masked_keys: string[];
  base_url: string;
  protocol: string;
  default_model: string;
  discovered_models: string[];
}

export interface ProviderPreset {
  name: string;
  label: string;
  base_url: string;
  protocol: string;
  default_model: string;
}

export interface Agent {
  id: string;
  name: string;
  provider: string;
  model: string;
  role: string;
}

export interface Connector {
  id: string;
  name: string;
  kind: string;
  status: string;
}

export interface Approval {
  id: string;
  action_type: string;
  target: string;
  status: string;
}

export interface Tool {
  name: string;
  profession: string;
  description: string;
}

export interface McpPreset {
  preset_id: string;
  name: string;
  category: string;
  description: string;
  installed: boolean;
}

export interface GraphNode {
  id: string;
  label: string;
  hemisphere: string;
}

export interface PlatformSnapshot {
  version: string;
  available_ram_mb: number;
  process_rss_mb: number;
  effective_budget_mb: number;
  survival_mode: boolean;
  tier: string;
  today_usd: number;
  default_provider: string;
  providers: Provider[];
  presets: ProviderPreset[];
  agents: Agent[];
  connectors: Connector[];
  approvals: Approval[];
  pendingApprovals: number;
}
