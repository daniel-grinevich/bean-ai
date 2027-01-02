import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import ChatView from '@/views/ChatView.vue'
import AdminView from '@/views/admin/AdminView.vue'
import GroupView from '@/views/admin/GroupView.vue'
import PersonView from '@/views/admin/PersonView.vue'
import MemoryView from '@/views/MemoryView.vue'

export const routes: RouteRecordRaw[] = [
  { path: '/', name: 'new-chat', component: ChatView },
  // A hash like #m12 opens it at that message (messageHash below).
  { path: '/c/:conversationId', name: 'conversation', component: ChatView, props: true },
  { path: '/memory', name: 'memory', component: MemoryView },
  // For admins. Others can open these, but the server gives them nothing to show.
  { path: '/admin', name: 'admin', component: AdminView },
  { path: '/admin/people/:personId', name: 'admin-person', component: PersonView, props: true },
  { path: '/admin/groups/:groupId', name: 'admin-group', component: GroupView, props: true },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

export const messageHash = (position: number) => `#m${position}`
export function positionInHash(hash: string): number | null {
  const found = /^#m(\d+)$/.exec(hash)
  return found ? Number(found[1]) : null
}

export const router = createRouter({ history: createWebHistory(), routes })
