# Components

Look here before writing a new component.

## Layers

| Layer                             | Owns                                                          | May import                 |
| --------------------------------- | ------------------------------------------------------------- | -------------------------- |
| `components/ui`                   | shadcn-vue primitives, as generated                           | `ui`                       |
| `components/shared`               | Generic layout and styling. Plain props in, slots for content | `shared`, `ui`, pure `lib` |
| Feature (`components/`, `views/`) | Data, routes, stores. Fetches, then fills the slots           | everything above           |

ESLint enforces this. It also makes components reach the server through a composable built on
`useApi` or `useApiMutation`.

- A new shared component needs two real uses. If a `ui` primitive does the job, use that.
- Change how something looks through a slot or `class`, not a new boolean prop.
- A component owns its inner spacing; its parent places it.

## Shared components

| Component       | What it is                                                                                                            | Slots                                |
| --------------- | --------------------------------------------------------------------------------------------------------------------- | ------------------------------------ |
| `AsyncState`    | One region of server data: data, loading, empty or error. Every region that loads something uses it                   | default, `loading`, `empty`, `error` |
| `OptionPicker`  | A small dropdown over a list from the server, with its loading and error states                                       | `value`, `option`                    |
| `ConfirmDialog` | Asks before something that is hard to undo. `v-model` is what it asks about: set it to open                           | `title`, default (`{ target }`)      |
| `IconButton`    | A button with only an icon. `label` is its name and its tooltip                                                       | default (the icon), `tooltip`        |
| `ErrorState`    | "Couldn't load this", with a retry button                                                                             |                                      |
| `BeanLoader`    | The loading state for anything bigger than a line. `ListSkeleton` and `TextSkeleton` hold the shape of a list or text |                                      |
| `AsciiBean`     | The rocking bean                                                                                                      |                                      |
| `AsciiSpinner`  | A spinner of one character, for a line of text                                                                        |                                      |
| `CountdownText` | Seconds as `1:32`                                                                                                     |                                      |
| `HighlightText` | Text with the searched words marked                                                                                   |                                      |
| `StatusLabel`   | A dot and a few words                                                                                                 | default                              |
| `FileDrop`      | Drop files anywhere in the window                                                                                     |                                      |
| `LaunchOutline` | The outlines that fly out from the message box                                                                        |                                      |

`composables/useFollowEnd` keeps a scroll area at its end until the user scrolls up.

## Loading states

Skeletons wait 200 ms before they show, so a fast load doesn't flash. That is one rule in
`style.css`. Give any other placeholder the `appear-late` class.

## Known gaps

The generated `ui` components use three class names that nothing defines: `cn-font-heading`,
`cn-menu-translucent` and `cn-rtl-flip`. They do nothing.
