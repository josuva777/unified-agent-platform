import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode, RefObject } from "react";
import {
  Activity,
  ArrowRight,
  Bot,
  Check,
  ChevronDown,
  Command,
  Database,
  Eye,
  EyeOff,
  FileCode2,
  FolderOpen,
  KeyRound,
  LoaderCircle,
  Menu,
  MessageSquareText,
  Network,
  Plus,
  RefreshCw,
  Search,
  Send,
  Shield,
  Sparkles,
  Store,
  Wallet,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { api, errorMessage } from "./api";
import type {
  Agent,
  Approval,
  Connector,
  GraphNode,
  McpPreset,
  Mode,
  Provider,
  ProviderPreset,
  Tab,
  Tool,
} from "./types";

interface Hardware {
  available_ram_mb: number;
  process_rss_mb: number;
  effective_budget_mb: number;
  survival_mode: boolean;
  tier: string;
  [key: string]: unknown;
}

interface Snapshot {
  version: string;
  hardware: Hardware;
  todayUsd: number;
  defaultProvider: string;
  providers: Provider[];
  presets: ProviderPreset[];
  agents: Agent[];
  connectors: Connector[];
  approvals: Approval[];
}

interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  meta?: string;
}

interface ChatResponse {
  content: string;
  provider: string;
  model: string;
  token_reduction_pct: number;
  usd_cost: number;
  pii_redacted_count: number;
}

interface AgentViews {
  python_code: string;
  n8n_graph: {
    nodes: Array<{ id: string; label: string; x: number; y: number }>;
    edges: Array<{ from: string; to: string }>;
  };
}

interface MemoryGraph {
  nodes: GraphNode[];
  edges: Array<{ source: string; target: string }>;
}

interface CommandItem {
  label: string;
  description: string;
  tab: Tab;
  icon: LucideIcon;
}

const navigation: Array<{ id: Tab; label: string; icon: LucideIcon }> = [
  { id: "chat", label: "Chat", icon: MessageSquareText },
  { id: "agents", label: "Agents", icon: Bot },
  { id: "keys", label: "Models & keys", icon: KeyRound },
  { id: "tools", label: "Tools & MCP", icon: Store },
  { id: "vault", label: "Knowledge vault", icon: Network },
  { id: "connectors", label: "Connections", icon: Database },
  { id: "safety", label: "Safety & system", icon: Shield },
];

const modes: Array<{ id: Mode; label: string }> = [
  { id: "fast", label: "Fast" },
  { id: "normal", label: "Balanced" },
  { id: "high", label: "High" },
  { id: "xhigh", label: "Max" },
];

function App() {
  const [activeTab, setActiveTab] = useState<Tab>("chat");
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [serviceError, setServiceError] = useState("");
  const [pending, setPending] = useState("");
  const [toast, setToast] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [commandQuery, setCommandQuery] = useState("");
  const [mode, setMode] = useState<Mode>("normal");
  const [selectedProvider, setSelectedProvider] = useState("");
  const [selectedModel, setSelectedModel] = useState("");
  const [selectedAgent, setSelectedAgent] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatText, setChatText] = useState("");
  const [agentText, setAgentText] = useState("");
  const [agentView, setAgentView] = useState<"office" | "flow" | "code">("office");
  const [activeAgent, setActiveAgent] = useState("");
  const [agentViews, setAgentViews] = useState<AgentViews | null>(null);
  const [providerPreset, setProviderPreset] = useState("");
  const [customProviderName, setCustomProviderName] = useState("");
  const [customBaseUrl, setCustomBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [showKey, setShowKey] = useState(false);
  const [toolsQuery, setToolsQuery] = useState("");
  const [tools, setTools] = useState<Tool[]>([]);
  const [mcpPresets, setMcpPresets] = useState<McpPreset[]>([]);
  const [customMcpName, setCustomMcpName] = useState("");
  const [customMcpUrl, setCustomMcpUrl] = useState("");
  const [customMcpTool, setCustomMcpTool] = useState("");
  const [memoryGraph, setMemoryGraph] = useState<MemoryGraph>({ nodes: [], edges: [] });
  const [selectedNote, setSelectedNote] = useState<{ title: string; content: string } | null>(null);
  const [memoryTitle, setMemoryTitle] = useState("");
  const [memoryContent, setMemoryContent] = useState("");
  const [mountPath, setMountPath] = useState("");
  const [mountLabel, setMountLabel] = useState("");
  const [connectorKind, setConnectorKind] = useState("sqlite_db");
  const [connectorName, setConnectorName] = useState("");
  const [connectorTarget, setConnectorTarget] = useState("");
  const [connectorSecret, setConnectorSecret] = useState("");
  const [connectorSql, setConnectorSql] = useState("SELECT name FROM sqlite_master WHERE type = 'table'");
  const [connectorQueryResult, setConnectorQueryResult] = useState<{
    rows: Array<Record<string, unknown>>;
    row_count: number;
  } | null>(null);
  const [ramCap, setRamCap] = useState("0");
  const [shadowMode, setShadowMode] = useState(true);
  const [approvalFilter, setApprovalFilter] = useState<"pending" | "all">("pending");
  const [commandRef, setCommandRef] = useState<HTMLInputElement | null>(null);
  const chatEndRef = useRef<HTMLDivElement>(null);
  const toastTimer = useRef<number | undefined>(undefined);

  const notify = useCallback((message: string) => {
    setToast(message);
    window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(""), 3200);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [health, hardware, spend, providerData, agentData, connectorData, approvalData] =
        await Promise.all([
          api<{ version: string }>("/api/health"),
          api<Hardware>("/api/hardware"),
          api<{ today_usd: number }>("/api/spend"),
          api<{ default_provider: string; providers: Provider[]; presets: ProviderPreset[] }>("/api/providers"),
          api<{ agents: Agent[] }>("/api/agents"),
          api<{ connectors: Connector[] }>("/api/connectors"),
          api<{ items: Approval[]; shadow_mode: boolean }>("/api/approvals"),
        ]);
      setSnapshot({
        version: health.version,
        hardware,
        todayUsd: spend.today_usd,
        defaultProvider: providerData.default_provider,
        providers: providerData.providers,
        presets: providerData.presets,
        agents: agentData.agents,
        connectors: connectorData.connectors,
        approvals: approvalData.items,
      });
      setServiceError("");
      setShadowMode(approvalData.shadow_mode);
    } catch (error) {
      setServiceError(errorMessage(error));
    }
  }, []);

  const loadPresets = useCallback(async () => {
    try {
      const response = await api<{ presets: McpPreset[] }>("/api/mcp/presets");
      setMcpPresets(response.presets);
    } catch (error) {
      notify(errorMessage(error));
    }
  }, [notify]);

  const run = useCallback(
    async (label: string, operation: () => Promise<void>) => {
      setPending(label);
      try {
        await operation();
      } catch (error) {
        notify(errorMessage(error));
      } finally {
        setPending("");
      }
    },
    [notify],
  );

  useEffect(() => {
    void refresh();
    void loadPresets();
    return () => window.clearTimeout(toastTimer.current);
  }, [refresh, loadPresets]);

  useEffect(() => {
    if (!snapshot?.providers.length) return;
    setSelectedProvider((current) =>
      snapshot.providers.some((provider) => provider.name === current)
        ? current
        : snapshot.defaultProvider || snapshot.providers[0].name,
    );
  }, [snapshot]);

  const provider = snapshot?.providers.find((item) => item.name === selectedProvider);
  const availableModels =
    provider?.discovered_models?.length ? provider.discovered_models : [provider?.default_model || "auto"];

  useEffect(() => {
    if (!availableModels.includes(selectedModel)) setSelectedModel(availableModels[0] || "");
  }, [availableModels, selectedModel]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  useEffect(() => {
    if (!commandOpen) return;
    commandRef?.focus();
  }, [commandOpen, commandRef]);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCommandOpen((open) => !open);
      } else if (event.key === "Escape") {
        setCommandOpen(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  const openTab = useCallback((tab: Tab) => {
    setActiveTab(tab);
    setSidebarOpen(false);
    if (tab === "vault") void loadGraph();
  }, []);

  async function loadGraph() {
    try {
      const result = await api<MemoryGraph>("/api/memory/graph");
      setMemoryGraph(result);
    } catch (error) {
      notify(errorMessage(error));
    }
  }

  async function chooseMode(nextMode: Mode) {
    await run("mode", async () => {
      const resolved = await api<{ provider: string; model: string }>(
        `/api/modes/resolve?mode=${nextMode}`,
      );
      setMode(nextMode);
      setSelectedProvider(resolved.provider);
      setSelectedModel(resolved.model);
      notify(`Using ${resolved.provider} · ${resolved.model}`);
    });
  }

  async function pinModel() {
    await run("pin", async () => {
      await api("/api/modes/override", {
        method: "POST",
        body: JSON.stringify({ mode, provider: selectedProvider, model: selectedModel }),
      });
      notify(`Saved ${selectedProvider} / ${selectedModel} for ${mode}.`);
    });
  }

  function pushMessage(message: Omit<ChatMessage, "id">) {
    setMessages((items) => [...items, { ...message, id: Date.now() + items.length }]);
  }

  async function sendChat() {
    const content = chatText.trim();
    if (!content || pending === "chat") return;
    setChatText("");
    pushMessage({ role: "user", content });
    await run("chat", async () => {
      try {
        const reply = await api<ChatResponse>("/api/chat", {
          method: "POST",
          body: JSON.stringify({
            message: content,
            mode,
            provider: selectedProvider || null,
            model: selectedModel || null,
            agent_id: selectedAgent || null,
          }),
        });
        pushMessage({
          role: "assistant",
          content: reply.content,
          meta: `${reply.provider} · ${reply.model} · ${reply.token_reduction_pct}% tokens saved · $${reply.usd_cost.toFixed(5)} · ${reply.pii_redacted_count} PII redactions`,
        });
        await refresh();
      } catch (error) {
        pushMessage({ role: "assistant", content: `Request failed: ${errorMessage(error)}` });
      }
    });
  }

  async function createAgent(description: string) {
    if (!description.trim()) {
      notify("Describe what you want the agent to do first.");
      return;
    }
    await run("agent", async () => {
      const result = await api<{ id: string; name: string }>("/api/agents/build-from-chat", {
        method: "POST",
        body: JSON.stringify({ description }),
      });
      setAgentText("");
      setActiveAgent(result.id);
      await refresh();
      notify(`Created ${result.name}.`);
    });
  }

  async function buildAgentFromChat() {
    const description = chatText.trim();
    if (!description) {
      notify("Describe the agent you want to build.");
      return;
    }
    await run("agent-from-chat", async () => {
      const result = await api<{ id: string; name: string }>("/api/agents/build-from-chat", {
        method: "POST",
        body: JSON.stringify({ description }),
      });
      setChatText("");
      setActiveAgent(result.id);
      pushMessage({ role: "assistant", content: `Created agent "${result.name}". You can inspect it in Agents.` });
      await refresh();
    });
  }

  async function loadAgent(id: string) {
    await run("agent-view", async () => {
      const result = await api<AgentViews>(`/api/agents/${encodeURIComponent(id)}/views`);
      setActiveAgent(id);
      setAgentViews(result);
    });
  }

  async function saveProvider() {
    const chosen = snapshot?.presets.find((item) => item.name === providerPreset);
    const name = providerPreset === "custom" ? customProviderName.trim() || "custom" : providerPreset;
    const keys = apiKey.split(",").map((key) => key.trim()).filter(Boolean);
    if (!keys.length) {
      notify("Enter at least one API key.");
      return;
    }
    const baseUrl =
      providerPreset === "custom" || providerPreset === "omnirouter"
        ? customBaseUrl || chosen?.base_url || ""
        : chosen?.base_url || "";
    await run("save-provider", async () => {
      await api("/api/providers/manage", {
        method: "POST",
        body: JSON.stringify({
          name,
          label: chosen?.label || name,
          base_url: baseUrl,
          protocol: chosen?.protocol || "openai",
          api_keys: keys,
          set_as_default: true,
        }),
      });
      setApiKey("");
      await refresh();
      await discoverModels(name);
    });
  }

  async function discoverModels(name: string) {
    await run("models", async () => {
      const result = await api<{ ok: boolean; count: number; error?: string }>(
        `/api/providers/${encodeURIComponent(name)}/models`,
      );
      notify(result.ok ? `Loaded ${result.count} models from ${name}.` : result.error || "Model discovery failed.");
      await refresh();
    });
  }

  async function testProvider(name: string) {
    await run(`test-${name}`, async () => {
      const result = await api<{ ok: boolean; message?: string; error?: string }>(
        `/api/providers/${encodeURIComponent(name)}/test`,
        { method: "POST", body: "{}" },
      );
      notify(result.ok ? result.message || "Provider connected." : result.error || "Provider test failed.");
    });
  }

  async function searchTools() {
    await run("search-tools", async () => {
      const response = await api<{ tools: Tool[] }>("/api/catalog/search", {
        method: "POST",
        body: JSON.stringify({ query: toolsQuery.trim() || "invoice", top_k: 12 }),
      });
      setTools(response.tools);
    });
  }

  async function installPreset(preset: McpPreset) {
    await run("install-mcp", async () => {
      await api(`/api/mcp/presets/${encodeURIComponent(preset.preset_id)}/install`, {
        method: "POST",
      });
      await loadPresets();
      notify(`Installed ${preset.name}.`);
    });
  }

  async function addMcp() {
    const raw = customMcpTool.trim() || "custom_tool: Custom tool";
    const separator = raw.indexOf(":");
    const toolName = separator < 0 ? "custom_tool" : raw.slice(0, separator).trim();
    const toolDescription = separator < 0 ? raw : raw.slice(separator + 1).trim();
    await run("add-mcp", async () => {
      await api("/api/mcp/servers", {
        method: "POST",
        body: JSON.stringify({
          name: customMcpName.trim() || "Custom MCP",
          category: "custom",
          transport: "http",
          command_or_url: customMcpUrl.trim(),
          tools: [{ name: toolName, description: toolDescription }],
        }),
      });
      setCustomMcpName("");
      setCustomMcpUrl("");
      setCustomMcpTool("");
      notify("MCP server registered.");
      await loadPresets();
    });
  }

  async function openNote(node: GraphNode) {
    await run("note", async () => {
      const note = await api<{ rel_path: string; content: string }>(
        `/api/memory/note/${encodeURIComponent(node.id)}`,
      );
      setSelectedNote({ title: note.rel_path, content: note.content });
    });
  }

  async function proposeMemory() {
    await run("memory", async () => {
      await api("/api/memory/propose", {
        method: "POST",
        body: JSON.stringify({ title: memoryTitle, content: memoryContent }),
      });
      setMemoryTitle("");
      setMemoryContent("");
      notify("Memory note saved.");
      await loadGraph();
    });
  }

  async function mountMemory() {
    await run("mount", async () => {
      const result = await api<{ indexed_files: number }>("/api/memory/mount", {
        method: "POST",
        body: JSON.stringify({ folder_path: mountPath, label: mountLabel || "folder" }),
      });
      notify(`Indexed ${result.indexed_files} notes.`);
      await loadGraph();
    });
  }

  async function createConnector() {
    const configKey =
      connectorKind === "github_repo"
        ? "repo"
        : connectorKind === "vercel"
          ? "project_id"
          : connectorKind === "http_health"
            ? "url"
            : "path";
    await run("connector", async () => {
      await api("/api/connectors", {
        method: "POST",
        body: JSON.stringify({
          kind: connectorKind,
          name: connectorName.trim() || connectorKind,
          config: { [configKey]: connectorTarget.trim() },
          secret_value: connectorSecret,
        }),
      });
      setConnectorName("");
      setConnectorTarget("");
      setConnectorSecret("");
      await refresh();
      notify("Connection added.");
    });
  }

  async function checkConnector(connector: Connector) {
    await run(`check-${connector.id}`, async () => {
      const result = await api<{ status: string; last_result?: { error?: string } }>(
        `/api/connectors/${encodeURIComponent(connector.id)}/check`,
        { method: "POST" },
      );
      await refresh();
      notify(result.last_result?.error || `Check complete: ${result.status}.`);
    });
  }

  async function queryConnector(connector: Connector) {
    await run(`query-${connector.id}`, async () => {
      const result = await api<{ rows: Array<Record<string, unknown>>; row_count: number }>(
        `/api/connectors/${encodeURIComponent(connector.id)}/query`,
        { method: "POST", body: JSON.stringify({ sql: connectorSql, limit: 100 }) },
      );
      setConnectorQueryResult(result);
      notify(`Query returned ${result.row_count} row(s).`);
    });
  }

  async function setHardwareCap() {
    const maxRam = Number.parseInt(ramCap, 10);
    if (!Number.isFinite(maxRam) || maxRam < 0) {
      notify("RAM cap must be zero or a positive number.");
      return;
    }
    await run("ram-cap", async () => {
      await api("/api/hardware/cap", {
        method: "POST",
        body: JSON.stringify({ max_ram_mb: maxRam }),
      });
      await refresh();
      notify("RAM cap updated.");
    });
  }

  async function setShadow(enabled: boolean) {
    await run("shadow", async () => {
      await api("/api/security/shadow-mode", {
        method: "POST",
        body: JSON.stringify({ enabled }),
      });
      setShadowMode(enabled);
      notify(`Shadow mode ${enabled ? "enabled" : "disabled"}.`);
    });
  }

  async function queueSample() {
    await run("sample", async () => {
      await api("/api/approvals/request", {
        method: "POST",
        body: JSON.stringify({
          action_type: "file_write",
          target: "demo.md",
          payload: { ok: true },
          source: "user",
        }),
      });
      await refresh();
      notify("Sample approval queued.");
    });
  }

  async function decideApproval(approval: Approval, approve: boolean) {
    await run(`approval-${approval.id}`, async () => {
      await api(`/api/approvals/${encodeURIComponent(approval.id)}/decide`, {
        method: "POST",
        body: JSON.stringify({ approve }),
      });
      await refresh();
    });
  }

  const commands: CommandItem[] = useMemo(
    () => [
      { label: "Open chat", description: "Start a conversation", tab: "chat", icon: MessageSquareText },
      { label: "Open agents", description: "Build and inspect agents", tab: "agents", icon: Bot },
      { label: "Manage models and keys", description: "Connect a provider", tab: "keys", icon: KeyRound },
      { label: "Search tools and MCP", description: "Browse integrations", tab: "tools", icon: Store },
      { label: "Open knowledge vault", description: "Browse memory graph", tab: "vault", icon: Network },
      { label: "Open connections", description: "Databases and services", tab: "connectors", icon: Database },
      { label: "Open safety center", description: "Approvals and hardware", tab: "safety", icon: Shield },
    ],
    [],
  );
  const filteredCommands = commands.filter((command) =>
    `${command.label} ${command.description}`.toLowerCase().includes(commandQuery.trim().toLowerCase()),
  );
  const currentTitle = navigation.find((item) => item.id === activeTab)?.label || "Workspace";
  const pendingCount = snapshot?.approvals.filter((item) => item.status === "pending").length || 0;
  const visibleApprovals =
    approvalFilter === "pending"
      ? snapshot?.approvals.filter((item) => item.status === "pending") || []
      : snapshot?.approvals || [];

  return (
    <div className="studio">
      <aside className={`sidebar ${sidebarOpen ? "sidebar-open" : ""}`}>
        <div className="brand-row">
          <div className="brand-mark"><Sparkles size={19} /></div>
          <div className="brand-copy">
            <strong>Unified Agent</strong>
            <span>LOCAL AI WORKSPACE</span>
          </div>
          <button className="icon-button mobile-menu" onClick={() => setSidebarOpen((open) => !open)} aria-label="Toggle navigation">
            {sidebarOpen ? <X size={18} /> : <Menu size={18} />}
          </button>
        </div>
        <div className="workspace-label">WORKSPACE</div>
        <nav className="navigation" aria-label="Main navigation">
          {navigation.map(({ id, label, icon: Icon }) => (
            <button
              className={`nav-item ${activeTab === id ? "nav-item-active" : ""}`}
              key={id}
              onClick={() => openTab(id)}
              aria-current={activeTab === id ? "page" : undefined}
            >
              <Icon size={17} strokeWidth={1.8} />
              <span>{label}</span>
              {id === "safety" && pendingCount > 0 && <b className="nav-count">{pendingCount}</b>}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="sidebar-health"><span className={`health-dot ${serviceError ? "health-dot-error" : ""}`} />{serviceError ? "API unavailable" : "Local runtime ready"}</div>
          <div className="sidebar-version">UAP Studio · v{snapshot?.version || "1.1.0"}</div>
        </div>
      </aside>

      <main className="main-panel">
        <header className="topbar">
          <div className="topbar-left">
            <button className="mobile-menu topbar-menu" onClick={() => setSidebarOpen((open) => !open)} aria-label="Open navigation"><Menu size={18} /></button>
            <div className="breadcrumb"><span>Workspace</span><ArrowRight size={13} /><strong>{currentTitle}</strong></div>
          </div>
          <div className="topbar-actions">
            <div className="runtime-chip"><span className={`health-dot ${serviceError ? "health-dot-error" : ""}`} />{serviceError ? "Needs attention" : "Connected"}</div>
            <div className="spend-chip"><Wallet size={14} />${snapshot?.todayUsd.toFixed(4) || "0.0000"}</div>
            <button className="command-button" onClick={() => { setCommandQuery(""); setCommandOpen(true); }}><Command size={14} /><span>Quick open</span><kbd>Ctrl K</kbd></button>
            <button className="button button-primary button-small" onClick={() => openTab("keys")}><Plus size={15} />Add model</button>
          </div>
        </header>

        {serviceError && (
          <div className="service-banner" role="status">
            <Activity size={16} /><span>Could not load platform status: {serviceError}</span>
            <button className="text-button" onClick={() => void refresh()}>Retry</button>
          </div>
        )}

        <section className="page-content" key={activeTab}>
          {activeTab === "chat" && (
            <ChatPage
              agents={snapshot?.agents || []}
              availableModels={availableModels}
              busy={pending === "chat"}
              chatText={chatText}
              messages={messages}
              mode={mode}
              providers={snapshot?.providers || []}
              provider={selectedProvider}
              model={selectedModel}
              selectedAgent={selectedAgent}
              setChatText={setChatText}
              setMode={(value) => void chooseMode(value)}
              setProvider={setSelectedProvider}
              setModel={setSelectedModel}
              setAgent={setSelectedAgent}
              send={sendChat}
              buildAgent={() => void buildAgentFromChat()}
              pinModel={() => void pinModel()}
              chatEndRef={chatEndRef}
            />
          )}
          {activeTab === "agents" && (
            <AgentsPage
              agents={snapshot?.agents || []}
              description={agentText}
              view={agentView}
              activeAgent={activeAgent}
              agentViews={agentViews}
              pending={pending}
              setDescription={setAgentText}
              setView={setAgentView}
              create={() => void createAgent(agentText)}
              loadAgent={(id) => void loadAgent(id)}
            />
          )}
          {activeTab === "keys" && (
            <KeysPage
              providers={snapshot?.providers || []}
              presets={snapshot?.presets || []}
              selectedPreset={providerPreset}
              customName={customProviderName}
              baseUrl={customBaseUrl}
              apiKey={apiKey}
              showKey={showKey}
              pending={pending}
              setPreset={(value) => {
                setProviderPreset(value);
                const preset = snapshot?.presets.find((item) => item.name === value);
                if (preset) setCustomBaseUrl(preset.base_url);
              }}
              setCustomName={setCustomProviderName}
              setBaseUrl={setCustomBaseUrl}
              setApiKey={setApiKey}
              setShowKey={setShowKey}
              save={() => void saveProvider()}
              discover={(name) => void discoverModels(name)}
              test={(name) => void testProvider(name)}
            />
          )}
          {activeTab === "tools" && (
            <ToolsPage
              query={toolsQuery}
              tools={tools}
              presets={mcpPresets}
              mcpName={customMcpName}
              mcpUrl={customMcpUrl}
              mcpTool={customMcpTool}
              pending={pending}
              setQuery={setToolsQuery}
              setMcpName={setCustomMcpName}
              setMcpUrl={setCustomMcpUrl}
              setMcpTool={setCustomMcpTool}
              search={() => void searchTools()}
              addMcp={() => void addMcp()}
              install={(preset) => void installPreset(preset)}
            />
          )}
          {activeTab === "vault" && (
            <VaultPage
              graph={memoryGraph}
              note={selectedNote}
              title={memoryTitle}
              content={memoryContent}
              mountPath={mountPath}
              mountLabel={mountLabel}
              pending={pending}
              setTitle={setMemoryTitle}
              setContent={setMemoryContent}
              setMountPath={setMountPath}
              setMountLabel={setMountLabel}
              refresh={() => void loadGraph()}
              openNote={(node) => void openNote(node)}
              propose={() => void proposeMemory()}
              mount={() => void mountMemory()}
            />
          )}
          {activeTab === "connectors" && (
            <ConnectorsPage
              connectors={snapshot?.connectors || []}
              kind={connectorKind}
              name={connectorName}
              target={connectorTarget}
              secret={connectorSecret}
              pending={pending}
              setKind={setConnectorKind}
              setName={setConnectorName}
              setTarget={setConnectorTarget}
              setSecret={setConnectorSecret}
              add={() => void createConnector()}
              check={(connector) => void checkConnector(connector)}
              sql={connectorSql}
              queryResult={connectorQueryResult}
              setSql={(value) => { setConnectorSql(value); setConnectorQueryResult(null); }}
              runQuery={(connector) => void queryConnector(connector)}
            />
          )}
          {activeTab === "safety" && (
            <SafetyPage
              hardware={snapshot?.hardware}
              approvals={visibleApprovals}
              pendingCount={pendingCount}
              shadowMode={shadowMode}
              ramCap={ramCap}
              filter={approvalFilter}
              pending={pending}
              setRamCap={setRamCap}
              setFilter={setApprovalFilter}
              setCap={() => void setHardwareCap()}
              setShadow={(enabled) => void setShadow(enabled)}
              sample={() => void queueSample()}
              decide={(approval, approve) => void decideApproval(approval, approve)}
            />
          )}
        </section>
      </main>

      {toast && <div className="toast" role="status">{toast}</div>}
      {commandOpen && (
        <div className="command-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setCommandOpen(false); }}>
          <div className="command-modal" role="dialog" aria-modal="true" aria-label="Quick open">
            <div className="command-search-row"><Search size={17} /><input ref={setCommandRef} value={commandQuery} onChange={(event) => setCommandQuery(event.target.value)} placeholder="Jump to a page or action..." /><kbd>ESC</kbd></div>
            <div className="command-results">
              {filteredCommands.length ? filteredCommands.map((item) => {
                const Icon = item.icon;
                return <button key={item.tab} className="command-result" onClick={() => { setCommandOpen(false); openTab(item.tab); }}>
                  <Icon size={17} /><span><strong>{item.label}</strong><small>{item.description}</small></span><ArrowRight size={15} />
                </button>;
              }) : <div className="empty-state">No matching destinations.</div>}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function PageHeader({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: ReactNode }) {
  return <div className="page-header"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>{action}</div>;
}

function ChatPage(props: {
  agents: Agent[];
  availableModels: string[];
  busy: boolean;
  chatText: string;
  messages: ChatMessage[];
  mode: Mode;
  providers: Provider[];
  provider: string;
  model: string;
  selectedAgent: string;
  setChatText: (value: string) => void;
  setMode: (value: Mode) => void;
  setProvider: (value: string) => void;
  setModel: (value: string) => void;
  setAgent: (value: string) => void;
  send: () => void;
  buildAgent: () => void;
  pinModel: () => void;
  chatEndRef: RefObject<HTMLDivElement>;
}) {
  const selectedProvider = props.providers.find((item) => item.name === props.provider);
  return <div className="chat-page">
    <div className="chat-heading">
      <div><div className="eyebrow">YOUR WORKSPACE</div><h1>What are we working on?</h1><p>Choose a model and start a focused conversation.</p></div>
      <div className="chat-context"><span className="health-dot" />{selectedProvider?.ready ? selectedProvider.label : "Choose a connected model"}</div>
    </div>
    <div className="chat-settings panel">
      <div className="mode-selector" aria-label="Reasoning mode">
        {modes.map((item) => <button key={item.id} className={props.mode === item.id ? "mode-active" : ""} onClick={() => props.setMode(item.id)}>{item.label}</button>)}
      </div>
      <div className="chat-select-row">
        <label><span>PROVIDER</span><select value={props.provider} onChange={(event) => props.setProvider(event.target.value)}>{props.providers.map((item) => <option key={item.name} value={item.name}>{item.label}{item.ready ? " · Ready" : " · No key"}</option>)}</select></label>
        <label><span>MODEL</span><select value={props.model} onChange={(event) => props.setModel(event.target.value)}>{props.availableModels.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
        <label><span>AGENT</span><select value={props.selectedAgent} onChange={(event) => props.setAgent(event.target.value)}><option value="">Default assistant</option>{props.agents.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        <button className="button button-muted button-small pin-button" onClick={props.pinModel} title="Save this provider and model for the selected mode">Pin mode</button>
      </div>
    </div>
    <div className="chat-transcript">
      {!props.messages.length ? <div className="welcome-card">
        <div className="welcome-icon"><Sparkles size={20} /></div><div className="eyebrow">LOCAL-FIRST · BYOK</div>
        <h2>One workspace for your AI tools.</h2><p>Bring your own provider, keep control of your keys, and move from idea to an agent without leaving your workspace.</p>
        <div className="welcome-suggestions">
          <button onClick={() => props.setChatText("Help me plan a small feature and break it into steps.")}>Plan a feature <ArrowRight size={14} /></button>
          <button onClick={() => props.setChatText("Explain how this repository is structured.")}>Explore a codebase <ArrowRight size={14} /></button>
          <button onClick={() => props.setChatText("Help me design a reliable workflow for a recurring task.")}>Design a workflow <ArrowRight size={14} /></button>
        </div>
      </div> : <div className="message-list">{props.messages.map((message) => <article key={message.id} className={`message message-${message.role}`}><div className="message-avatar">{message.role === "user" ? "Y" : <Sparkles size={15} />}</div><div className="message-body"><div className="message-role">{message.role === "user" ? "You" : "Assistant"}</div><div className="message-content">{message.content}</div>{message.meta && <div className="message-meta">{message.meta}</div>}</div></article>)}<div ref={props.chatEndRef} /></div>}
    </div>
    <div className="composer panel">
      <textarea value={props.chatText} onChange={(event) => props.setChatText(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); props.send(); } }} placeholder="Message your assistant… (Enter to send, Shift+Enter for a new line)" rows={2} />
      <div className="composer-footer"><span>AI can make mistakes. Review important output.</span><div><button className="button button-muted" onClick={props.buildAgent} disabled={!props.chatText.trim()}><Bot size={15} />Build agent</button><button className="button button-primary" onClick={props.send} disabled={!props.chatText.trim() || props.busy}>{props.busy ? <LoaderCircle className="spin" size={16} /> : <Send size={15} />}Send</button></div></div>
    </div>
  </div>;
}

function AgentsPage(props: {
  agents: Agent[];
  description: string;
  view: "office" | "flow" | "code";
  activeAgent: string;
  agentViews: AgentViews | null;
  pending: string;
  setDescription: (value: string) => void;
  setView: (value: "office" | "flow" | "code") => void;
  create: () => void;
  loadAgent: (id: string) => void;
}) {
  const active = props.agents.find((agent) => agent.id === props.activeAgent);
  return <div className="page-stack">
    <PageHeader eyebrow="AUTOMATION" title="Agents" description="Create task-focused assistants and inspect the workflow each one runs." />
    <section className="panel create-agent"><div className="section-title"><div className="section-icon"><Bot size={18} /></div><div><h2>Create an agent</h2><p>Describe the job. You can tune the result afterward.</p></div></div><div className="input-action"><input value={props.description} onChange={(event) => props.setDescription(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") props.create(); }} placeholder="e.g. Watch my issue tracker and summarize new bugs" /><button className="button button-primary" onClick={props.create} disabled={props.pending === "agent"}>{props.pending === "agent" ? <LoaderCircle className="spin" size={16} /> : <Plus size={16} />}Create agent</button></div></section>
    <div className="section-heading"><div><h2>Your agents</h2><p>{props.agents.length} configured</p></div><div className="segmented">{(["office", "flow", "code"] as const).map((view) => <button key={view} className={props.view === view ? "segment-active" : ""} onClick={() => props.setView(view)}>{view === "office" ? "Overview" : view === "flow" ? "Workflow" : "Code"}</button>)}</div></div>
    {props.view === "office" && (props.agents.length ? <div className="agent-grid">{props.agents.map((agent) => <button className={`agent-card ${props.activeAgent === agent.id ? "agent-card-active" : ""}`} key={agent.id} onClick={() => props.loadAgent(agent.id)}><div className="agent-card-top"><div className="agent-avatar"><Bot size={19} /></div><span className="status-tag"><span className="health-dot" />Ready</span></div><h3>{agent.name}</h3><p>{agent.role}</p><div className="agent-model">{agent.provider} <span>/</span> {agent.model}</div></button>)}</div> : <EmptyState icon={Bot} title="No agents yet" description="Create your first agent above. It will appear here with its model and role." />)}
    {props.view === "flow" && <div className="panel flow-panel"><div className="section-title"><div className="section-icon"><Network size={18} /></div><div><h2>{active ? `${active.name} workflow` : "Workflow preview"}</h2><p>Select an agent to load its generated workflow.</p></div></div>{props.agentViews ? <AgentFlow graph={props.agentViews.n8n_graph} /> : <EmptyState icon={Network} title="Choose an agent" description="Select an agent from Overview, then return here to inspect its flow." />}</div>}
    {props.view === "code" && <div className="panel code-panel"><div className="section-title"><div className="section-icon"><FileCode2 size={18} /></div><div><h2>Generated code</h2><p>{active?.name || "Select an agent to inspect its code."}</p></div></div><pre>{props.agentViews?.python_code || "# Choose an agent from Overview to load its generated code."}</pre></div>}
  </div>;
}

function AgentFlow({ graph }: { graph: AgentViews["n8n_graph"] }) {
  const width = Math.max(720, ...graph.nodes.map((node) => node.x + 220));
  const height = Math.max(360, ...graph.nodes.map((node) => node.y + 100));
  const byId = new Map(graph.nodes.map((node) => [node.id, node]));
  return <div className="flow-scroll"><svg width={width} height={height} role="img" aria-label="Agent workflow graph">
    {graph.edges.map((edge) => { const from = byId.get(edge.from); const to = byId.get(edge.to); return from && to ? <path key={`${edge.from}-${edge.to}`} d={`M ${from.x + 170} ${from.y + 30} C ${from.x + 210} ${from.y + 30}, ${to.x - 40} ${to.y + 30}, ${to.x} ${to.y + 30}`} /> : null; })}
    {graph.nodes.map((node) => <g key={node.id} className="flow-node" transform={`translate(${node.x}, ${node.y})`}><rect width="170" height="62" rx="12" /><text x="14" y="27">{node.label}</text><text className="flow-node-id" x="14" y="46">{node.id}</text></g>)}
  </svg></div>;
}

function KeysPage(props: {
  providers: Provider[];
  presets: ProviderPreset[];
  selectedPreset: string;
  customName: string;
  baseUrl: string;
  apiKey: string;
  showKey: boolean;
  pending: string;
  setPreset: (value: string) => void;
  setCustomName: (value: string) => void;
  setBaseUrl: (value: string) => void;
  setApiKey: (value: string) => void;
  setShowKey: (value: boolean) => void;
  save: () => void;
  discover: (name: string) => void;
  test: (name: string) => void;
}) {
  const custom = props.selectedPreset === "custom" || props.selectedPreset === "omnirouter";
  return <div className="page-stack">
    <PageHeader eyebrow="PROVIDERS" title="Models & keys" description="Connect the providers you trust. Keys stay in your local platform vault." />
    <div className="content-grid content-grid-keys">
      <section className="panel form-panel"><div className="section-title"><div className="section-icon"><KeyRound size={18} /></div><div><h2>Connect a provider</h2><p>Paste a key to discover the models available to you.</p></div></div>
        <label className="field"><span>PROVIDER</span><select value={props.selectedPreset} onChange={(event) => props.setPreset(event.target.value)}><option value="">Choose provider</option>{props.presets.map((preset) => <option key={preset.name} value={preset.name}>{preset.label}</option>)}</select></label>
        {custom && <><label className="field"><span>{props.selectedPreset === "custom" ? "PROVIDER NAME" : "CUSTOM BASE URL NAME"}</span><input value={props.customName} onChange={(event) => props.setCustomName(event.target.value)} placeholder="my-provider" /></label><label className="field"><span>BASE URL</span><input value={props.baseUrl} onChange={(event) => props.setBaseUrl(event.target.value)} placeholder="https://api.example.com/v1" /></label></>}
        <label className="field"><span>API KEY(S) <small>Comma-separated keys enable failover.</small></span><div className="password-field"><input type={props.showKey ? "text" : "password"} value={props.apiKey} onChange={(event) => props.setApiKey(event.target.value)} autoComplete="new-password" placeholder="Paste provider key" /><button className="icon-button" onClick={() => props.setShowKey(!props.showKey)} aria-label={props.showKey ? "Hide key" : "Show key"}>{props.showKey ? <EyeOff size={16} /> : <Eye size={16} />}</button></div></label>
        <button className="button button-primary button-full" onClick={props.save} disabled={!props.selectedPreset || props.pending === "save-provider"}>{props.pending === "save-provider" ? <LoaderCircle className="spin" size={16} /> : <Plus size={16} />}Save key & discover models</button>
        <p className="form-note"><Shield size={14} /> Credentials are never rendered back in full.</p>
      </section>
      <section className="panel"><div className="section-title section-title-spread"><div><h2>Connected providers</h2><p>{props.providers.filter((item) => item.ready).length} ready · {props.providers.length} available</p></div><Activity size={18} className="subtle-icon" /></div>
        <div className="provider-list">{props.providers.map((provider) => <article className="provider-row" key={provider.name}><div className="provider-main"><div className={`provider-logo ${provider.ready ? "provider-logo-ready" : ""}`}>{provider.label.slice(0, 1)}</div><div><h3>{provider.label}</h3><p>{provider.ready ? `${provider.discovered_models.length} models · ${provider.configured_keys} key(s)` : "No key configured"}</p></div></div><div className="provider-actions"><span className={`state-pill ${provider.ready ? "state-ready" : ""}`}>{provider.ready ? "Connected" : "Not set up"}</span><button className="icon-button" title="Fetch models" aria-label={`Fetch models for ${provider.name}`} onClick={() => props.discover(provider.name)}><RefreshCw size={15} /></button>{provider.ready && <button className="icon-button" title="Test provider" aria-label={`Test ${provider.name}`} onClick={() => props.test(provider.name)}><Check size={15} /></button>}</div><div className="provider-detail">{provider.base_url} {provider.masked_keys?.length ? `· ${provider.masked_keys.join(", ")}` : ""}</div></article>)}</div>
      </section>
    </div>
  </div>;
}

function ToolsPage(props: {
  query: string;
  tools: Tool[];
  presets: McpPreset[];
  mcpName: string;
  mcpUrl: string;
  mcpTool: string;
  pending: string;
  setQuery: (value: string) => void;
  setMcpName: (value: string) => void;
  setMcpUrl: (value: string) => void;
  setMcpTool: (value: string) => void;
  search: () => void;
  addMcp: () => void;
  install: (preset: McpPreset) => void;
}) {
  return <div className="page-stack">
    <PageHeader eyebrow="INTEGRATIONS" title="Tools & MCP" description="Find a built-in tool or register a trusted MCP server for your workspace." />
    <div className="content-grid content-grid-tools">
      <section className="panel"><div className="section-title"><div className="section-icon"><Search size={18} /></div><div><h2>Tool catalog</h2><p>Search available capabilities by task or domain.</p></div></div><div className="input-action"><input value={props.query} onChange={(event) => props.setQuery(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") props.search(); }} placeholder="Try: invoice, database, PDF…" /><button className="button button-primary" onClick={props.search}><Search size={15} />Search</button></div><div className="tool-results">{props.tools.map((tool) => <article key={tool.name} className="tool-row"><div className="tool-icon"><Sparkles size={15} /></div><div><h3>{tool.name}</h3><p>{tool.description}</p></div><span className="tag">{tool.profession}</span></article>)}{!props.tools.length && <EmptyState icon={Search} title="Search the catalog" description="Results will appear here." />}</div></section>
      <section className="panel form-panel"><div className="section-title"><div className="section-icon"><Network size={18} /></div><div><h2>Register an MCP</h2><p>Only add servers and commands you trust.</p></div></div><label className="field"><span>SERVER NAME</span><input value={props.mcpName} onChange={(event) => props.setMcpName(event.target.value)} placeholder="Documentation server" /></label><label className="field"><span>COMMAND OR URL</span><input value={props.mcpUrl} onChange={(event) => props.setMcpUrl(event.target.value)} placeholder="https://mcp.example.com" /></label><label className="field"><span>PRIMARY TOOL</span><input value={props.mcpTool} onChange={(event) => props.setMcpTool(event.target.value)} placeholder="search_docs: Search the documentation" /></label><button className="button button-secondary button-full" onClick={props.addMcp} disabled={props.pending === "add-mcp"}><Plus size={15} />Register server</button></section>
    </div>
    <section className="panel"><div className="section-title section-title-spread"><div><h2>Verified presets</h2><p>Review each server before installing.</p></div><span className="count-pill">{props.presets.length} presets</span></div><div className="preset-grid">{props.presets.map((preset) => <article key={preset.preset_id} className="preset-card"><div className="preset-top"><div className="section-icon"><Network size={16} /></div><span className={`state-pill ${preset.installed ? "state-ready" : ""}`}>{preset.installed ? "Installed" : preset.category}</span></div><h3>{preset.name}</h3><p>{preset.description}</p><button className={`button ${preset.installed ? "button-muted" : "button-secondary"} button-small`} onClick={() => props.install(preset)} disabled={preset.installed}>{preset.installed ? <Check size={14} /> : <Plus size={14} />}{preset.installed ? "Installed" : "Review & install"}</button></article>)}</div></section>
  </div>;
}

function VaultPage(props: {
  graph: MemoryGraph;
  note: { title: string; content: string } | null;
  title: string;
  content: string;
  mountPath: string;
  mountLabel: string;
  pending: string;
  setTitle: (value: string) => void;
  setContent: (value: string) => void;
  setMountPath: (value: string) => void;
  setMountLabel: (value: string) => void;
  refresh: () => void;
  openNote: (node: GraphNode) => void;
  propose: () => void;
  mount: () => void;
}) {
  const positions = props.graph.nodes.map((node, index) => {
    const angle = (index / Math.max(1, props.graph.nodes.length)) * Math.PI * 2;
    return { ...node, x: 220 + Math.cos(angle) * 145, y: 180 + Math.sin(angle) * 125 };
  });
  const byId = new Map(positions.map((node) => [node.id, node]));
  return <div className="page-stack">
    <PageHeader eyebrow="MEMORY" title="Knowledge vault" description="Browse local notes and the links between them." action={<button className="button button-muted button-small" onClick={props.refresh}><RefreshCw size={15} />Refresh graph</button>} />
    <div className="content-grid vault-grid"><section className="panel graph-panel"><div className="section-title"><div><h2>Memory graph</h2><p>{positions.length} notes in this workspace</p></div></div>{positions.length ? <div className="graph-canvas"><svg viewBox="0 0 440 360" role="img" aria-label="Knowledge graph">{props.graph.edges.map((edge, index) => { const source = byId.get(edge.source); const target = byId.get(edge.target); return source && target ? <line key={`${edge.source}-${edge.target}-${index}`} x1={source.x} y1={source.y} x2={target.x} y2={target.y} /> : null; })}{positions.map((node) => <g key={node.id} className="memory-node" role="button" tabIndex={0} onClick={() => props.openNote(node)} onKeyDown={(event) => { if (event.key === "Enter") props.openNote(node); }}><circle cx={node.x} cy={node.y} r="8" /><text x={node.x + 13} y={node.y + 4}>{node.label}</text></g>)}</svg></div> : <EmptyState icon={Network} title="Your graph is empty" description="Save a note or mount a folder to start building your knowledge graph." />}</section><section className="panel note-panel"><div className="section-title"><div className="section-icon"><FileCode2 size={17} /></div><div><h2>{props.note?.title || "Note preview"}</h2><p>{props.note ? "Local Markdown note" : "Select a graph node to read it."}</p></div></div><pre className="note-content">{props.note?.content || "Your selected note will appear here."}</pre></section></div>
    <div className="content-grid vault-forms"><section className="panel form-panel"><div className="section-title"><div className="section-icon"><Plus size={17} /></div><div><h2>Propose a memory</h2><p>Save a note in the agent memory inbox.</p></div></div><label className="field"><span>TITLE</span><input value={props.title} onChange={(event) => props.setTitle(event.target.value)} placeholder="Project decisions" /></label><label className="field"><span>CONTENT</span><textarea rows={4} value={props.content} onChange={(event) => props.setContent(event.target.value)} placeholder="Write a concise note…" /></label><button className="button button-primary" onClick={props.propose}><Plus size={15} />Save note</button></section><section className="panel form-panel"><div className="section-title"><div className="section-icon"><FolderOpen size={17} /></div><div><h2>Mount a local folder</h2><p>Index Markdown notes from a folder you own.</p></div></div><label className="field"><span>FOLDER PATH</span><input value={props.mountPath} onChange={(event) => props.setMountPath(event.target.value)} placeholder="D:\\Notes\\Project" /></label><label className="field"><span>LABEL</span><input value={props.mountLabel} onChange={(event) => props.setMountLabel(event.target.value)} placeholder="Project notes" /></label><button className="button button-secondary" onClick={props.mount}><FolderOpen size={15} />Mount folder</button></section></div>
  </div>;
}

function ConnectorsPage(props: {
  connectors: Connector[];
  kind: string;
  name: string;
  target: string;
  secret: string;
  pending: string;
  sql: string;
  queryResult: { rows: Array<Record<string, unknown>>; row_count: number } | null;
  setKind: (value: string) => void;
  setName: (value: string) => void;
  setTarget: (value: string) => void;
  setSecret: (value: string) => void;
  setSql: (value: string) => void;
  add: () => void;
  check: (connector: Connector) => void;
  runQuery: (connector: Connector) => void;
}) {
  const targets: Record<string, { label: string; placeholder: string }> = {
    sqlite_db: { label: "DATABASE FILE", placeholder: "D:\\data\\app.sqlite" },
    github_repo: { label: "REPOSITORY", placeholder: "owner/repository" },
    vercel: { label: "PROJECT ID", placeholder: "project-id" },
    http_health: { label: "HEALTH URL", placeholder: "https://service.example.com/health" },
    local_folder: { label: "FOLDER PATH", placeholder: "D:\\Projects\\app" },
  };
  return <div className="page-stack">
    <PageHeader eyebrow="INTEGRATIONS" title="Connections" description="Connect databases and services. Health checks are restricted to public destinations." />
    <div className="content-grid connector-grid">
      <section className="panel form-panel">
        <div className="section-title"><div className="section-icon"><Database size={18} /></div><div><h2>Add a connection</h2><p>Credentials are stored locally by the platform.</p></div></div>
        <label className="field"><span>CONNECTION TYPE</span><select value={props.kind} onChange={(event) => props.setKind(event.target.value)}><option value="sqlite_db">SQLite database</option><option value="github_repo">GitHub repository</option><option value="vercel">Vercel project</option><option value="http_health">HTTP health check</option><option value="local_folder">Local folder</option></select></label>
        <label className="field"><span>DISPLAY NAME</span><input value={props.name} onChange={(event) => props.setName(event.target.value)} placeholder="Production API" /></label>
        <label className="field"><span>{targets[props.kind]?.label}</span><input value={props.target} onChange={(event) => props.setTarget(event.target.value)} placeholder={targets[props.kind]?.placeholder} /></label>
        {props.kind !== "sqlite_db" && props.kind !== "local_folder" && <label className="field"><span>TOKEN <small>Optional</small></span><input type="password" autoComplete="new-password" value={props.secret} onChange={(event) => props.setSecret(event.target.value)} placeholder="Paste token" /></label>}
        <button className="button button-primary" onClick={props.add} disabled={props.pending === "connector"}><Plus size={15} />Add connection</button>
      </section>
      <section className="panel">
        <div className="section-title section-title-spread"><div><h2>Your connections</h2><p>{props.connectors.length} configured</p></div><Database size={18} className="subtle-icon" /></div>
        {props.connectors.length ? <div className="connection-list">{props.connectors.map((connector) => <article key={connector.id} className="connection-card">
          <div className="connection-row"><div className="connection-symbol"><Database size={17} /></div><div className="connection-copy"><h3>{connector.name}</h3><p>{connector.kind} <span>·</span> {connector.status}</p></div><button className="button button-muted button-small" onClick={() => props.check(connector)}><Activity size={14} />Check</button></div>
          {connector.kind === "sqlite_db" && <div className="connection-query"><label className="field"><span>READ-ONLY SQL <small>Up to 100 rows · starts by listing tables</small></span><textarea rows={3} value={props.sql} onChange={(event) => props.setSql(event.target.value)} aria-label={`Read-only query for ${connector.name}`} /></label><button className="button button-secondary button-small" onClick={() => props.runQuery(connector)}><Database size={14} />Run query</button>{props.queryResult && <pre className="query-result">{JSON.stringify({ rows: props.queryResult.rows, row_count: props.queryResult.row_count }, null, 2)}</pre>}</div>}
        </article>)}</div> : <EmptyState icon={Database} title="No connections yet" description="Add a database or service to see it here." />}
      </section>
    </div>
  </div>;
}

function SafetyPage(props: {
  hardware?: Hardware;
  approvals: Approval[];
  pendingCount: number;
  shadowMode: boolean;
  ramCap: string;
  filter: "pending" | "all";
  pending: string;
  setRamCap: (value: string) => void;
  setFilter: (value: "pending" | "all") => void;
  setCap: () => void;
  setShadow: (enabled: boolean) => void;
  sample: () => void;
  decide: (approval: Approval, approve: boolean) => void;
}) {
  return <div className="page-stack">
    <PageHeader eyebrow="CONTROL CENTER" title="Safety & system" description="Review pending actions and understand the local runtime’s resource limits." />
    <div className="content-grid safety-grid"><section className="panel"><div className="section-title"><div className="section-icon"><Activity size={18} /></div><div><h2>System status</h2><p>Live hardware and memory budget.</p></div><span className={`state-pill ${props.hardware?.survival_mode ? "state-warn" : "state-ready"}`}>{props.hardware?.survival_mode ? "Low-memory mode" : "Normal"}</span></div><div className="metric-grid"><Metric label="Available memory" value={`${props.hardware?.available_ram_mb ?? "—"} MB`} /><Metric label="UAP process" value={`${props.hardware?.process_rss_mb ?? "—"} MB`} /><Metric label="Safe budget" value={`${props.hardware?.effective_budget_mb ?? "—"} MB`} /></div><label className="field"><span>MANUAL MEMORY CAP <small>0 = automatic</small></span><div className="input-action"><input type="number" min="0" value={props.ramCap} onChange={(event) => props.setRamCap(event.target.value)} /><button className="button button-secondary" onClick={props.setCap}>Apply cap</button></div></label><details className="hardware-details"><summary>Show diagnostic details <ChevronDown size={14} /></summary><pre>{JSON.stringify(props.hardware || {}, null, 2)}</pre></details></section><section className="panel"><div className="section-title"><div className="section-icon"><Shield size={18} /></div><div><h2>Approval policy</h2><p>Require a human decision for privileged actions.</p></div></div><div className="shadow-status"><span className={`health-dot ${props.shadowMode ? "" : "health-dot-error"}`} /><div><strong>Shadow mode {props.shadowMode ? "enabled" : "disabled"}</strong><p>{props.shadowMode ? "Actions wait in the inbox for your review." : "Actions may proceed without a shadow review."}</p></div></div><div className="button-row"><button className={`button ${props.shadowMode ? "button-primary" : "button-muted"}`} onClick={() => props.setShadow(true)}><Shield size={15} />Enable</button><button className={`button ${!props.shadowMode ? "button-danger" : "button-muted"}`} onClick={() => props.setShadow(false)}>Disable</button><button className="button button-muted" onClick={props.sample}>Create sample request</button></div></section></div>
    <section className="panel"><div className="section-title section-title-spread"><div><h2>Approval inbox</h2><p>{props.pendingCount} pending request(s)</p></div><div className="segmented"><button className={props.filter === "pending" ? "segment-active" : ""} onClick={() => props.setFilter("pending")}>Pending</button><button className={props.filter === "all" ? "segment-active" : ""} onClick={() => props.setFilter("all")}>All</button></div></div>{props.approvals.length ? <div className="approval-list">{props.approvals.map((approval) => <article className="approval-row" key={approval.id}><div className="approval-icon"><Shield size={16} /></div><div className="approval-copy"><h3>{approval.action_type}</h3><p>{approval.target}</p><span className={`state-pill ${approval.status === "pending" ? "state-warn" : ""}`}>{approval.status}</span></div>{approval.status === "pending" && <div className="button-row"><button className="button button-primary button-small" onClick={() => props.decide(approval, true)}><Check size={14} />Approve</button><button className="button button-danger button-small" onClick={() => props.decide(approval, false)}><X size={14} />Reject</button></div>}</article>)}</div> : <EmptyState icon={Shield} title="Inbox is clear" description="There are no requests to review." />}</section>
  </div>;
}

function Metric({ label, value }: { label: string; value: string }) {
  return <div className="metric-card"><span>{label}</span><strong>{value}</strong></div>;
}

function EmptyState({ icon: Icon, title, description }: { icon: LucideIcon; title: string; description: string }) {
  return <div className="empty-state"><div className="empty-icon"><Icon size={19} /></div><strong>{title}</strong><p>{description}</p></div>;
}

export default App;
