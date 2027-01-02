// Mirrors backend/src/bean_ai_backend/schemas/admin.py.
import * as z from 'zod/mini'

export const level = z.enum(['use', 'control'])
export type Level = z.infer<typeof level>

export const person = z.object({
  id: z.uuid(),
  email: z.string(),
  is_admin: z.boolean(),
  last_seen_at: z.string(),
})
export type Person = z.infer<typeof person>
export const people = z.array(person)

// One grant that gives someone a connection.
export const accessReason = z.object({
  connection_id: z.uuid(),
  connection: z.string(),
  level,
  source: z.enum(['direct', 'group', 'everyone']),
  // Null for a direct grant.
  group: z.nullable(z.string()),
})
export type AccessReason = z.infer<typeof accessReason>

export const personAccess = z.object({ person, reasons: z.array(accessReason) })
export type PersonAccess = z.infer<typeof personAccess>

export const connection = z.object({
  id: z.uuid(),
  name: z.string(),
  description: z.string(),
  kind: z.enum(['tools', 'model']),
  type: z.string(),
  auth: z.enum(['none', 'shared', 'per_user']),
})
export type Connection = z.infer<typeof connection>
export const connections = z.array(connection)

export const group = z.object({
  id: z.uuid(),
  name: z.string(),
  // All users are in this one. Its members aren't listed, and it can't be deleted.
  is_everyone: z.boolean(),
  member_ids: z.array(z.uuid()),
  grants: z.array(z.object({ connection_id: z.uuid(), level })),
})
export type Group = z.infer<typeof group>
export const groups = z.array(group)

export const accessChange = z.object({
  id: z.uuid(),
  changed_by: z.string(),
  action: z.enum([
    'give',
    'take_away',
    'add_member',
    'remove_member',
    'create_group',
    'delete_group',
    'make_admin',
    'remove_admin',
  ]),
  target_kind: z.enum(['person', 'group']),
  target: z.string(),
  detail: z.string(),
  created_at: z.string(),
})
export type AccessChange = z.infer<typeof accessChange>
export const accessChanges = z.array(accessChange)
