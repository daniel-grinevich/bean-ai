<script setup lang="ts">
import { computed } from 'vue'
import AdminPage from '@/components/admin/AdminPage.vue'
import AdminSection from '@/components/admin/AdminSection.vue'
import GrantRow from '@/components/admin/GrantRow.vue'
import SwitchRow from '@/components/admin/SwitchRow.vue'
import {
  adminRole,
  membership,
  personGrant,
  useConnections,
  useGroups,
  usePersonAccess,
  useTurn,
} from '@/composables/useAdmin'
import { fromGroups } from '@/lib/accessText'

const props = defineProps<{ personId: string }>()

const access = usePersonAccess(() => props.personId)
const connections = useConnections()
const groups = useGroups()
const { turn, pending } = useTurn()

// Each connection with this person's own grant, and what their groups give them.
const grants = computed(() => {
  const reasons = access.data.value?.reasons
  if (!reasons) return undefined
  return connections.data.value?.map((connection) => {
    const mine = reasons.filter((r) => r.connection_id === connection.id)
    return {
      id: connection.id,
      connection,
      level: mine.find((r) => r.source === 'direct')?.level,
      note: fromGroups(mine) ?? undefined,
    }
  })
})
const normalGroups = computed(() => groups.data.value?.filter((g) => !g.is_everyone))
const person = computed(() => access.data.value && [access.data.value.person])

function retryGrants() {
  void access.refetch()
  void connections.refetch()
}
</script>

<template>
  <AdminPage :title="access.data.value?.person.email ?? 'Person'" back>
    <AdminSection
      title="Can use"
      description="What you give this person here is on top of what their groups have."
      :items="grants"
      :loading="access.isLoading.value || connections.isLoading.value"
      :error="access.error.value ?? connections.error.value"
      empty="There is nothing to give yet. Plugins show up here once they're installed."
      @retry="retryGrants"
    >
      <template #row="{ item }">
        <GrantRow
          :connection="item.connection"
          :level="item.level"
          :note="item.note"
          :pending="pending === personGrant(personId, item.id)"
          @give="(level) => turn({ what: personGrant(personId, item.id), on: true, level })"
          @take-away="turn({ what: personGrant(personId, item.id), on: false })"
        />
      </template>
    </AdminSection>
    <AdminSection
      title="Groups"
      description="Everyone is always in the group everyone."
      :items="normalGroups"
      :loading="groups.isLoading.value"
      :error="groups.error.value"
      empty="No other groups yet."
      @retry="groups.refetch()"
    >
      <template #row="{ item }">
        <SwitchRow
          :label="item.name"
          :on="item.member_ids.includes(personId)"
          :pending="pending === membership(item.id, personId)"
          @turn="(on) => turn({ what: membership(item.id, personId), on })"
        />
      </template>
    </AdminSection>
    <AdminSection
      title="Admin"
      description="Admins manage people and groups. It doesn't give them anything to use."
      :items="person"
      :loading="access.isLoading.value"
      :error="access.error.value"
      empty=""
      @retry="access.refetch()"
    >
      <template #row="{ item }">
        <SwitchRow
          label="Is an admin"
          :on="item.is_admin"
          :pending="pending === adminRole(item.id)"
          @turn="(on) => turn({ what: adminRole(item.id), on })"
        />
      </template>
    </AdminSection>
  </AdminPage>
</template>
