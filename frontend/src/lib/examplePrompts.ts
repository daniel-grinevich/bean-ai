// Openers on the new-chat page, by agent id. Suggestions only for now: live data arrives once bean
// is wired to the Navi MCP server and crumb. An agent without any just shows its greeting.
export const EXAMPLE_PROMPTS: Record<string, string[]> = {
  bean: [
    'Which machines are offline?',
    'How did HQ Lobby do this week?',
    'Which machines need descaling soon?',
    'What were our top 5 drinks last month?',
  ],
}
