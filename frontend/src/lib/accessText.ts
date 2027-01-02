import type { AccessChange, AccessReason, Level } from '@/schemas/admin'

export const LEVELS: Record<Level, string> = { use: 'Can use', control: 'Can control' }

// Where someone's access comes from besides their own grant: "Already on through everyone (use), navi (control)".
export function fromGroups(reasons: AccessReason[]): string | null {
  const groups = reasons.flatMap((r) => (r.group === null ? [] : [`${r.group} (${r.level})`]))
  return groups.length ? `Already on through ${groups.join(', ')}` : null
}

export function describeChange({ action, target, detail }: AccessChange): string {
  switch (action) {
    case 'give':
      return `gave ${target} ${detail}`
    case 'take_away':
      return `took ${detail} from ${target}`
    case 'add_member':
      return `added ${target} to ${detail}`
    case 'remove_member':
      return `removed ${target} from ${detail}`
    case 'create_group':
      return `added the group ${target}`
    case 'delete_group':
      return `deleted the group ${target}`
    case 'make_admin':
      return `made ${target} an admin`
    case 'remove_admin':
      return `removed ${target} as admin`
  }
}
