import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import ChatView from '@/views/ChatView.vue'

export const routes: RouteRecordRaw[] = [
  { path: '/', name: 'new-chat', component: ChatView },
  { path: '/c/:conversationId', name: 'conversation', component: ChatView, props: true },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

export const router = createRouter({ history: createWebHistory(), routes })
