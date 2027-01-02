import { screen, waitFor, within } from '@testing-library/vue'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import App from '@/App.vue'
import type { AccessReason, Connection, Group, Level, Person } from '@/schemas/admin'
import { ME } from '@/test/fixtures'
import { renderWithApp } from '@/test/render'
import { server } from '@/test/setup'

const BOB: Person = {
  id: '0b0ec1f0-6a5c-4a57-9e0c-0d6f3a1f7c11',
  email: 'bob@example.com',
  is_admin: false,
  last_seen_at: '2027-01-01T09:00:00Z',
}
const FORGEJO: Connection = {
  id: '3c1f5a52-3f0b-4a6e-8d1c-52c6f0a4b922',
  name: 'forgejo',
  description: 'Code and pull requests',
  kind: 'tools',
  type: 'openapi',
  auth: 'per_user',
}
const EVERYONE: Group = {
  id: '5d2c9e1a-7b64-4c1f-8f0e-2a9b6d3c4e55',
  name: 'everyone',
  is_everyone: true,
  member_ids: [],
  grants: [],
}
const NAVI: Group = {
  ...EVERYONE,
  id: '9a7f1c3e-2d48-4b6a-9c5d-1e0f8b7a6c33',
  name: 'navi',
  is_everyone: false,
}

const none = () => new HttpResponse(null, { status: 204 })

// A small copy of the server's rules: a direct grant, and one through navi.
function adminApi() {
  const state = {
    direct: undefined as Level | undefined,
    groups: [structuredClone(EVERYONE), structuredClone(NAVI)],
  }
  const navi = () => state.groups.find((g) => g.name === 'navi')
  const reasons = (): AccessReason[] => {
    const base = { connection_id: FORGEJO.id, connection: FORGEJO.name }
    const grant = navi()?.member_ids.includes(BOB.id) ? navi()?.grants[0] : undefined
    return [
      ...(state.direct
        ? [{ ...base, level: state.direct, source: 'direct' as const, group: null }]
        : []),
      ...(grant ? [{ ...base, level: grant.level, source: 'group' as const, group: 'navi' }] : []),
    ]
  }
  const levelIn = async (request: Request) => ((await request.json()) as { level: Level }).level
  server.use(
    http.get('/api/me', () => HttpResponse.json({ ...ME, is_admin: true })),
    http.get('/api/admin/people', () => HttpResponse.json([BOB])),
    http.get('/api/admin/people/:id', () => HttpResponse.json({ person: BOB, reasons: reasons() })),
    http.get('/api/admin/groups', () => HttpResponse.json(state.groups)),
    http.get('/api/admin/connections', () => HttpResponse.json([FORGEJO])),
    http.get('/api/admin/changes', () =>
      HttpResponse.json([
        {
          id: '7e5d3c1b-9a8f-4e6d-8c2b-0f1e2d3c4b5a',
          changed_by: 'dev@localhost',
          action: 'take_away',
          target_kind: 'person',
          target: BOB.email,
          detail: 'forgejo: use',
          created_at: '2027-01-01T09:00:00Z',
        },
      ]),
    ),
    http.put(`/api/admin/people/${BOB.id}/grants/${FORGEJO.id}`, async ({ request }) => {
      state.direct = await levelIn(request)
      return none()
    }),
    http.delete(`/api/admin/people/${BOB.id}/grants/${FORGEJO.id}`, () => {
      state.direct = undefined
      return none()
    }),
    http.put(`/api/admin/groups/${NAVI.id}/members/${BOB.id}`, () => {
      navi()!.member_ids = [BOB.id]
      return none()
    }),
    http.put(`/api/admin/groups/${NAVI.id}/grants/${FORGEJO.id}`, async ({ request }) => {
      navi()!.grants = [{ connection_id: FORGEJO.id, level: await levelIn(request) }]
      return none()
    }),
    http.delete(`/api/admin/groups/${NAVI.id}`, () => {
      state.groups = state.groups.filter((g) => g.id !== NAVI.id)
      return none()
    }),
  )
}

const toggle = (name: string) => screen.findByRole('switch', { name })
const openMenu = async () =>
  userEvent.click(await screen.findByRole('button', { name: 'Account and settings' }))

describe('the admin pages', () => {
  it('opens from the account menu and turns something on and off for a person', async () => {
    adminApi()
    await renderWithApp(App)
    await screen.findByText('dev@localhost')
    await openMenu()
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Admin' }))
    await userEvent.click(await screen.findByRole('link', { name: /bob@example.com/ }))

    expect(await toggle('forgejo')).not.toBeChecked()
    await userEvent.click(await toggle('forgejo'))
    await waitFor(async () => expect(await toggle('forgejo')).toBeChecked())
    expect(screen.getByRole('combobox', { name: 'Level for forgejo' })).toHaveTextContent('Can use')
    await userEvent.click(await toggle('forgejo'))
    await waitFor(async () => expect(await toggle('forgejo')).not.toBeChecked())
  })

  it('has no link for people who are not admins, and shows why the page is empty', async () => {
    const refused = () => HttpResponse.json({ detail: 'Only admins can do this' }, { status: 403 })
    server.use(http.get('/api/admin/*', refused))
    await renderWithApp(App, { route: '/admin' })
    expect(await screen.findAllByText('Only admins can do this')).not.toHaveLength(0)
    await screen.findByText('dev@localhost')
    await openMenu()
    await screen.findByRole('menuitem', { name: 'Settings' })
    expect(screen.queryByRole('menuitem', { name: 'Admin' })).not.toBeInTheDocument()
  })

  it('says what someone has through a group, apart from their own grant', async () => {
    adminApi()
    const { router } = await renderWithApp(App, { route: `/admin/groups/${NAVI.id}` })
    await userEvent.click(await toggle('forgejo'))
    await userEvent.click(await toggle(BOB.email))
    await waitFor(async () => expect(await toggle(BOB.email)).toBeChecked())
    await router.push(`/admin/people/${BOB.id}`)
    expect(await screen.findByText('Already on through navi (use)')).toBeInTheDocument()
    expect(await toggle('forgejo')).not.toBeChecked()
    expect(await toggle('navi')).toBeChecked()
  })

  it('leaves the switch as it was when a change is refused', async () => {
    adminApi()
    server.use(
      http.put(`/api/admin/people/${BOB.id}/admin`, () =>
        HttpResponse.json({ detail: 'Database unavailable' }, { status: 503 }),
      ),
    )
    await renderWithApp(App, { route: `/admin/people/${BOB.id}` })
    await userEvent.click(await toggle('Is an admin'))
    expect(await screen.findByText('Database unavailable')).toBeInTheDocument()
    expect(await toggle('Is an admin')).not.toBeChecked()
  })

  it('deletes a group after asking, and goes back to the list', async () => {
    adminApi()
    const { router } = await renderWithApp(App, { route: `/admin/groups/${NAVI.id}` })
    await userEvent.click(await screen.findByRole('button', { name: 'Delete group' }))
    const dialog = await screen.findByRole('alertdialog')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(router.currentRoute.value.path).toBe('/admin'))
    expect(await screen.findByRole('link', { name: /everyone/ })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /navi/ })).not.toBeInTheDocument()
  })

  it('has no members or delete button for everyone', async () => {
    adminApi()
    await renderWithApp(App, { route: `/admin/groups/${EVERYONE.id}` })
    await toggle('forgejo')
    expect(screen.queryByRole('button', { name: 'Delete group' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'People' })).not.toBeInTheDocument()
  })

  it('lists recent changes in plain words', async () => {
    adminApi()
    await renderWithApp(App, { route: '/admin' })
    expect(
      await screen.findByText('dev@localhost took forgejo: use from bob@example.com'),
    ).toBeInTheDocument()
  })
})
