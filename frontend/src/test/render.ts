// Renders a component with the app's plugins: a fresh Pinia, QueryClient and in-memory router.
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { render, type RenderOptions } from '@testing-library/vue'
import { createPinia, setActivePinia } from 'pinia'
import type { Component } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { routes } from '@/router'

export async function renderWithApp<C extends Component>(
  component: C,
  { route = '/', ...options }: RenderOptions<C> & { route?: string } = {},
) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: Infinity }, mutations: { retry: false } },
  })
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(route)
  await router.isReady()
  const result = render(component, {
    ...options,
    global: {
      ...options.global,
      plugins: [pinia, router, [VueQueryPlugin, { queryClient }]],
    },
  })
  return { ...result, queryClient, router }
}
