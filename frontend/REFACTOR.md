# Frontend stack refactor: audit and plan

Audit of `frontend/src` on `origin/production` @ 46e6321 (2026-12-09) against Daniel's frontend
rules. Paths are relative to `frontend/src`. Every item lists the rule it breaks and the fix.

## API boundary: untyped server data

1. `lib/apiClient.ts:22` casts the JSON body: `(await res.json()) as T`. No response is checked
   at runtime, so a backend change surfaces as `undefined` deep in a template. Fix: every call
   passes a Zod schema and `apiClient` parses; a mismatch is an `ApiError` (`kind: 'invalid'`).
2. `lib/apiClient.ts:20` returns `undefined as T` for 204. Fix: the schema decides (`z.undefined()`).
3. `lib/apiClient.ts:38-39` reads `body?.detail` from untyped JSON and ignores FastAPI 422 detail
   lists. Fix: parse the error body with a Zod schema (string or list of `{ msg }`).
4. `lib/chatStream.ts:52` casts each SSE event: `... as StreamEvent`. Fix: a Zod discriminated
   union; an unknown event name is skipped (with a warning), a malformed known event is an error.
5. `types/*.ts` are hand-written interfaces that mirror the backend schemas, with no check that
   they match. Fix: Zod schemas in `schemas/`, with TS types inferred from them.

## Query keys and caching

6. `lib/queryKeys.ts` is flat (`['conversations']`, `['conversation', id]`): there is no way to
   address "all conversation data", and the detail key isn't under the list key.
7. `composables/useConversations.ts:24-26` builds a key with `id ?? ''` and calls
   `toValue(id)!` (a non-null assertion) behind `enabled`. Fix: TanStack's `skipToken`.

## Server state in Pinia (2 stores: `chat`, `ui`; the brief said 3)

8. `stores/chat.ts:10` `pendingMessages`: the messages of a chat that has no id yet. That is
   (optimistic) server data, so it belongs in the query cache, not Pinia.
9. `stores/chat.ts:7` `currentConversationId` copies the route param (synced by a `watch` in
   `App.vue:25-29`). Fix: derive it from the route; no copy.
10. `stores/ui.ts:19-23` re-implements colour mode (theme + `usePreferredDark` + a `watchEffect`
    that touches `document`) inside a store. Fix: `useColorMode` from `@vueuse/core` (already a
    dependency), with the same `bean:theme` storage key.
    `ui` otherwise holds client state only (sidebar, prefs, drafts, chosen model/agent): it stays.

## Async states: ad-hoc loading / error / empty UI

11. `components/ConversationSidebar.vue:58-79` hand-rolls pending / error + retry / empty / list.
12. `views/ChatView.vue:68-99` hand-rolls a skeleton and an error panel for the conversation.
13. `components/chat/ModelPicker.vue:24` and `AgentPicker.vue:21` render nothing (`v-if="data"`)
    while loading or after an error: the pickers silently vanish if the request fails.
14. Skeleton markup is inline in `ChatView.vue:73-78` and `ConversationSidebar.vue:63`.
    Fix for 11-14: a generic `AsyncState` (props `data`, `loading`, `error`; `retry` emit; slots
    `default`, `loading`, `empty`, `error`; no root element) and reusable skeleton components.

## UI primitives: hand-rolled instead of shadcn-vue

15. Model and agent pickers are `DropdownMenu`s with hand-drawn check marks, not a `Select`.
16. Nine raw `<kbd>`s: `ChatComposer.vue:124,140,158-160`, `AppHeader.vue:41`,
    `ConversationSidebar.vue:50`. Fix: shadcn `Kbd`.
17. Sidebar layout is hand-rolled: an `<aside>` with a width transition on desktop, a `Sheet` on
    mobile (`App.vue:52-75`), its own open flags (`stores/ui.ts:9-10`), toggle logic and media
    query (`composables/useAppActions.ts:15-28`), and hand-styled menu rows
    (`ConversationSidebar.vue:82-115`). Fix: shadcn `Sidebar` (it owns desktop collapse, the
    mobile Sheet, and the menu/item/action primitives).
18. Error panels are hand-styled divs: `ChatMessage.vue:54-64`, `ChatView.vue:81-99`. Fix: `Alert`
    and `Empty`.
19. The composer frame is a hand-styled div around a `Textarea` (`ChatComposer.vue:88-143`).
    Fix: shadcn `InputGroup`.
20. `MarkdownContent.vue:41` raw `<details>` for "Raw JSON". Fix: `Collapsible`.
21. `DataTable.vue:93` raw `<button>` for sortable headers; `EmptyState.vue:35` a raw `<button>`
    wrapping a `Card`. Fix: `Button`.
22. Settings fields wire label/description/error by hand (`SettingsDialog.vue:58-96`). Fix: shadcn
    `Field`.

## Lifecycle

23. `components/chat/MarkdownContent.vue:20` `onMounted(loadHighlighter)`: non-DOM work in
    `onMounted`. Fix: call it in `<script setup>`.

## Typing

24. Casts on UI values: `AppHeader.vue:70` and `SettingsDialog.vue:28,66` (`as ThemePreference`).
    Fix: a Zod enum for the theme and a parse instead of the cast.
25. Non-null assertions: `composables/useSendMessage.ts:62`, `lib/markdown.ts:48,68,69,85`,
    `composables/useConversations.ts:26` (item 7).
26. `MessageList.vue:88` `item.key as string`; `ChatComposer.vue:22` casts a component `$el`.

## Tooling and tests

27. No tests at all.
28. The mock API (`scripts/mock-api.mjs`) has no `/api/agents`, so the agent picker never shows
    against it.
29. Tailwind classes are in no fixed order, so the same set of classes diffs differently in
    review.

## Plan (one commit each, each passing type-check, lint, format and build)

1. This audit.
2. Tests: Vitest + Testing Library + MSW, with shared fixtures; the mock API gets `/api/agents`.
3. API boundary: Zod schemas in `schemas/`, parsed in `apiClient` and `chatStream` (items 1-5).
4. Query keys: hierarchical factory, `skipToken` (items 6-7).
5. Pinia trimmed to client state (items 8-10).
6. `AsyncState` + skeleton components; sidebar, conversation and pickers use them (11-14).
7. shadcn-vue components added with the CLI, then used: Select pickers, Kbd, Alert/Empty,
   InputGroup, Collapsible, Field, Button (15-16, 18-22).
8. shadcn Sidebar replaces the hand-rolled sidebar (17).
9. Lifecycle and typing leftovers (23-26).
10. Class sorting with `prettier-plugin-tailwindcss` (29), alone in its own commit so the diff is
    pure reordering.

## Outcome (frontend/stack-refactor)

Every audit item is addressed; the commit that addresses it:

| Items                          | Commit                                                                       |
| ------------------------------ | ---------------------------------------------------------------------------- |
| 27, 28 tests, mock agents      | `4f5627c` Vitest + Testing Library + MSW                                     |
| 1-5 API boundary               | `f524503` Zod schemas, parsed in apiClient and chatStream                    |
| 6-10 query keys, Pinia         | `07374c3` nested keys, skipToken, draft in the cache, theme via useColorMode |
| 11-14 async states             | `1b3411c` AsyncState + skeletons; `7ddd9dd` pickers                          |
| 15 pickers                     | `7ddd9dd` Select                                                             |
| 16, 18, 20, 21 primitives      | `f02d14c` Kbd, Alert, Empty, Collapsible, Button, Item                       |
| 19, 22, 24 forms, theme typing | `28b3b89` Field, InputGroup, Zod theme enum                                  |
| 17 sidebar                     | `14cdbcd` shadcn Sidebar                                                     |
| 23, 25, 26 lifecycle, casts    | `06eed35`                                                                    |
| 29 class order                 | `6235931` prettier-plugin-tailwindcss                                        |

Found while checking against the mock API, both also on production:

- The generated components' `data-open:`/`data-checked:` variants never matched (reka-ui sets
  `data-state`): an invisible Switch, no dialog/menu animations. Fixed in `74b9ed0` by importing
  `shadcn-vue/tailwind.css`.
- Confirming "Delete" on a conversation sent nothing. Fixed in `5e580f3`.

Left as they are: `.prose-bean` (styles for rendered markdown, which can't carry classes; written
with `@apply`), and three class names the generated components use but nothing defines
(`cn-font-heading`, `cn-menu-translucent`, `cn-rtl-flip`).
