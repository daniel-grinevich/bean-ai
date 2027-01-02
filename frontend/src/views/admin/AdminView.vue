<script setup lang="ts">
import AdminPage from '@/components/admin/AdminPage.vue'
import AdminSection from '@/components/admin/AdminSection.vue'
import LinkRow from '@/components/admin/LinkRow.vue'
import NewGroup from '@/components/admin/NewGroup.vue'
import { useAccessChanges, useGroups, usePeople } from '@/composables/useAdmin'
import { describeChange } from '@/lib/accessText'
import { shortAge } from '@/lib/shortAge'
import type { Group, Person } from '@/schemas/admin'

const people = usePeople()
const groups = useGroups()
const changes = useAccessChanges()

const aboutPerson = (p: Person) => (p.is_admin ? 'Admin' : `Seen ${shortAge(p.last_seen_at)}`)
const aboutGroup = (g: Group) =>
  g.is_everyone
    ? 'All users'
    : `${g.member_ids.length} ${g.member_ids.length === 1 ? 'person' : 'people'}`
</script>

<template>
  <AdminPage title="Admin">
    <AdminSection
      title="People"
      description="Everyone who has logged in to Bean. Open someone to change what they can use."
      :items="people.data.value"
      :loading="people.isLoading.value"
      :error="people.error.value"
      empty="Nobody yet."
      @retry="people.refetch()"
    >
      <template #row="{ item }">
        <LinkRow :to="`/admin/people/${item.id}`" :label="item.email" :note="aboutPerson(item)" />
      </template>
    </AdminSection>
    <AdminSection
      title="Groups"
      description="People in a group get what the group has."
      :items="groups.data.value"
      :loading="groups.isLoading.value"
      :error="groups.error.value"
      empty="No groups yet."
      @retry="groups.refetch()"
    >
      <template #row="{ item }">
        <LinkRow :to="`/admin/groups/${item.id}`" :label="item.name" :note="aboutGroup(item)" />
      </template>
      <template #footer><NewGroup /></template>
    </AdminSection>
    <AdminSection
      title="Recent changes"
      description="Who changed what people can use."
      :items="changes.data.value"
      :loading="changes.isLoading.value"
      :error="changes.error.value"
      empty="No changes yet."
      @retry="changes.refetch()"
    >
      <template #row="{ item }">
        <p class="flex gap-3 py-2 text-sm">
          <span class="min-w-0 flex-1 break-words">
            {{ item.changed_by }} {{ describeChange(item) }}
          </span>
          <time :datetime="item.created_at" class="shrink-0 text-muted-foreground">
            {{ shortAge(item.created_at) }}
          </time>
        </p>
      </template>
    </AdminSection>
  </AdminPage>
</template>
