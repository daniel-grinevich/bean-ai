import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import ChatView from '@/views/ChatView.vue'
import MemoryView from '@/views/MemoryView.vue'

export const routes: RouteRecordRaw[] = [
  { path: '/', name: 'new-chat', component: ChatView },
  // A hash like #m12 opens it at that message (messageHash below).
  { path: '/c/:conversationId', name: 'conversation', component: ChatView, props: true },
  { path: '/memory', name: 'memory', component: MemoryView },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

export const messageHash = (position: number) => `#m${position}`
export function positionInHash(hash: string): number | null {
  const found = /^#m(\d+)$/.exec(hash)
  return found ? Number(found[1]) : null
}

export const router = createRouter({ history: createWebHistory(), routes })
