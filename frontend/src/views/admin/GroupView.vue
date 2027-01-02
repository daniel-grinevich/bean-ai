<script setup lang="ts">
import { computed } from 'vue'
import AdminPage from '@/components/admin/AdminPage.vue'
import AdminSection from '@/components/admin/AdminSection.vue'
import DeleteGroup from '@/components/admin/DeleteGroup.vue'
import GrantRow from '@/components/admin/GrantRow.vue'
import SwitchRow from '@/components/admin/SwitchRow.vue'
import {
  groupGrant,
  membership,
  useConnections,
  useGroups,
  usePeople,
  useTurn,
} from '@/composables/useAdmin'

const props = defineProps<{ groupId: string }>()

const groups = useGroups()
const connections = useConnections()
const people = usePeople()
const { turn, pending } = useTurn()

const group = computed(() => groups.data.value?.find((g) => g.id === props.groupId))
const gone = computed(() => groups.data.value !== undefined && !group.value)

const grants = computed(() => {
  const given = group.value?.grants
  if (!given) return undefined
  return connections.data.value?.map((connection) => ({
    id: connection.id,
    connection,
    level: given.find((g) => g.connection_id === connection.id)?.level,
  }))
})

function retryGrants() {
  void groups.refetch()
  void connections.refetch()
}
</script>

<template>
  <AdminPage :title="group?.name ?? 'Group'" back>
    <p v-if="gone" class="text-sm text-muted-foreground">This group doesn't exist anymore.</p>
    <template v-else>
      <AdminSection
        title="Can use"
        :description="
          group?.is_everyone
            ? 'All users get what is on here, also people who log in later.'
            : 'Everyone in this group gets what is on here.'
        "
        :items="grants"
        :loading="groups.isLoading.value || connections.isLoading.value"
        :error="groups.error.value ?? connections.error.value"
        empty="There is nothing to give yet. Plugins show up here once they're installed."
        @retry="retryGrants"
      >
        <template #row="{ item }">
          <GrantRow
            :connection="item.connection"
            :level="item.level"
            :pending="pending === groupGrant(groupId, item.id)"
            @give="(level) => turn({ what: groupGrant(groupId, item.id), on: true, level })"
            @take-away="turn({ what: groupGrant(groupId, item.id), on: false })"
          />
        </template>
      </AdminSection>
      <template v-if="group && !group.is_everyone">
        <AdminSection
          title="People"
          description="Who is in this group."
          :items="people.data.value"
          :loading="people.isLoading.value"
          :error="people.error.value"
          empty="Nobody yet."
          @retry="people.refetch()"
        >
          <template #row="{ item }">
            <SwitchRow
              :label="item.email"
              :on="group.member_ids.includes(item.id)"
              :pending="pending === membership(groupId, item.id)"
              @turn="(on) => turn({ what: membership(groupId, item.id), on })"
            />
          </template>
        </AdminSection>
        <DeleteGroup :group="group" />
      </template>
    </template>
  </AdminPage>
</template>
