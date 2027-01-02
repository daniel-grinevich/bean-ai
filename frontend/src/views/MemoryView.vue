<script setup lang="ts">
import { computed } from 'vue'
import AppHeader from '@/components/AppHeader.vue'
import MemoryDetails from '@/components/memory/MemoryDetails.vue'
import MemorySection from '@/components/memory/MemorySection.vue'
import AsyncState from '@/components/shared/AsyncState.vue'
import ErrorState from '@/components/shared/ErrorState.vue'
import {
  useDeclineMemory,
  useDeleteMemory,
  useMemories,
  useUndoMerge,
} from '@/composables/useMemories'

const memories = useMemories()
const decline = useDeclineMemory()
const remove = useDeleteMemory()
const undo = useUndoMerge()

const forgetting = computed(() => (decline.isPending.value ? decline.variables.value : undefined))
const deleting = computed(() => (remove.isPending.value ? remove.variables.value : undefined))
const undoing = computed(() => (undo.isPending.value ? undo.variables.value : undefined))
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col">
    <AppHeader title="Memory" />
    <div class="min-h-0 flex-1 overflow-y-auto">
      <div class="mx-auto w-full max-w-[46rem] space-y-10 px-4 pt-6 pb-16">
        <AsyncState
          :data="memories.data.value"
          :loading="memories.isLoading.value"
          :error="memories.error.value"
          @retry="memories.refetch()"
        >
          <template #error="{ error, retry }">
            <ErrorState :error="error" title="Couldn't load memory" @retry="retry" />
          </template>
          <template #default="{ data }">
            <MemorySection
              title="About you"
              description="Bean adds these to every chat you have, including chats with cloud models."
              :notes="data.user"
              action="Forget"
              :pending-id="forgetting"
              @act="(id) => decline.mutate(id)"
            >
              <template #details="{ note }">
                <MemoryDetails
                  :note="note"
                  can-undo
                  :undoing="undoing === note.id"
                  @undo="undo.mutate(note.id)"
                />
              </template>
            </MemorySection>
            <MemorySection
              title="About your work"
              description="What Bean learned about doing tasks for you. Also in every chat."
              :notes="data.work"
              action="Delete"
              :pending-id="deleting"
              @act="(id) => remove.mutate(id)"
            />
            <MemorySection
              v-if="data.expired.length"
              title="Expired"
              description="Bean doesn't use these any more, because their last day has passed."
              :notes="data.expired"
              action="Delete"
              :pending-id="deleting"
              @act="(id) => remove.mutate(id)"
            >
              <template #details="{ note }"><MemoryDetails :note="note" /></template>
            </MemorySection>
            <MemorySection
              v-if="data.declined.length"
              title="Forgotten"
              description="Bean doesn't use these. They stay here so it won't learn them again; delete one and it may."
              :notes="data.declined"
              action="Delete"
              :pending-id="deleting"
              @act="(id) => remove.mutate(id)"
            >
              <template #details="{ note }"><MemoryDetails :note="note" /></template>
            </MemorySection>
          </template>
        </AsyncState>
      </div>
    </div>
  </div>
</template>
