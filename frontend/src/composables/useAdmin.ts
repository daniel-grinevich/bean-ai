// Who can use what. The server refuses all of it to anyone who isn't an admin.
import { useQueryClient } from '@tanstack/vue-query'
import { computed, type MaybeRefOrGetter, toValue } from 'vue'
import { toast } from 'vue-sonner'
import * as z from 'zod/mini'
import { apiClient } from '@/lib/apiClient'
import { queryKeys } from '@/lib/queryKeys'
import { accessChanges, connections, group, groups, people, personAccess } from '@/schemas/admin'
import type { Level } from '@/schemas/admin'
import { useApi, useApiMutation } from './useApi'

// Another admin may have changed something, so nothing here is served from the cache alone.
const staleTime = 0

export function usePeople() {
  return useApi({
    queryKey: queryKeys.admin.people(),
    queryFn: () => apiClient('/api/admin/people', people),
    staleTime,
  })
}

export function usePersonAccess(id: MaybeRefOrGetter<string>) {
  return useApi(
    computed(() => {
      const personId = toValue(id)
      return {
        queryKey: queryKeys.admin.person(personId),
        queryFn: () => apiClient(`/api/admin/people/${personId}`, personAccess),
        staleTime,
      }
    }),
  )
}

export function useGroups() {
  return useApi({
    queryKey: queryKeys.admin.groups(),
    queryFn: () => apiClient('/api/admin/groups', groups),
    staleTime,
  })
}

export function useConnections() {
  return useApi({
    queryKey: queryKeys.admin.connections(),
    queryFn: () => apiClient('/api/admin/connections', connections),
    staleTime,
  })
}

export function useAccessChanges() {
  return useApi({
    queryKey: queryKeys.admin.changes(),
    queryFn: () => apiClient('/api/admin/changes', accessChanges),
    staleTime,
  })
}

// Something that is on or off, as its address: PUT turns it on, DELETE turns it off.
export const personGrant = (personId: string, connectionId: string) =>
  `people/${personId}/grants/${connectionId}`
export const groupGrant = (groupId: string, connectionId: string) =>
  `groups/${groupId}/grants/${connectionId}`
export const membership = (groupId: string, personId: string) =>
  `groups/${groupId}/members/${personId}`
export const adminRole = (personId: string) => `people/${personId}/admin`

// `level` is for grants; turning a grant on again with another level changes it.
type Turn = { what: string; on: boolean; level?: Level }

export function useTurn() {
  const queryClient = useQueryClient()
  const mutation = useApiMutation({
    mutationFn: ({ what, on, level }: Turn) =>
      apiClient(`/api/admin/${what}`, z.undefined(), {
        method: on ? 'PUT' : 'DELETE',
        ...(level && {
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ level }),
        }),
      }),
    // `me` too: an admin can stop being one.
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.admin.all }),
        queryClient.invalidateQueries({ queryKey: queryKeys.me }),
      ]),
    onError: (err) => toast.error("Couldn't change that", { description: err.message }),
  })
  // What is being changed right now.
  const pending = computed(() =>
    mutation.isPending.value ? mutation.variables.value?.what : undefined,
  )
  return { turn: mutation.mutate, pending }
}

export function useCreateGroup() {
  const queryClient = useQueryClient()
  return useApiMutation({
    mutationFn: (name: string) =>
      apiClient('/api/admin/groups', group, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.admin.all }),
    onError: (err) => toast.error("Couldn't add the group", { description: err.message }),
  })
}

export function useDeleteGroup() {
  const queryClient = useQueryClient()
  return useApiMutation({
    mutationFn: (id: string) =>
      apiClient(`/api/admin/groups/${id}`, z.undefined(), { method: 'DELETE' }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.admin.all }),
    onError: (err) => toast.error("Couldn't delete the group", { description: err.message }),
  })
}
