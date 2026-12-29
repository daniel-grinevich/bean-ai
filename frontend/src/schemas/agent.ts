// Mirrors backend/src/bean_ai_backend/agents/schemas.py.
import * as z from 'zod/mini'

export const agentInfo = z.object({
  id: z.string(),
  // What the agent is for, from agents.yaml.
  description: z.nullable(z.string()),
})
export type AgentInfo = z.infer<typeof agentInfo>

export const agentList = z.object({
  default: z.string(),
  agents: z.array(agentInfo),
})
export type AgentList = z.infer<typeof agentList>
