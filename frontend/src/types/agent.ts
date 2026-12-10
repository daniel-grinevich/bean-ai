// Mirrors backend/src/bean_ai_backend/agents/schemas.py.

export interface AgentInfo {
  id: string
  // What the agent is for, from agents.yaml.
  description: string | null
}

export interface AgentList {
  default: string
  agents: AgentInfo[]
}
