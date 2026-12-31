import { computed, onScopeDispose, ref } from 'vue'
import { apiClient } from '@/lib/apiClient'
import { newId } from '@/lib/types'
import {
  type Attachment,
  attachment,
  ATTACHMENT_MAX_BYTES,
  ATTACHMENTS_MAX,
} from '@/schemas/attachment'

export interface PendingAttachment {
  key: string
  name: string
  // Set once the upload is done; until then, or after an error, the message can't be sent with it.
  uploaded?: Attachment
  error?: string
}

function upload(file: File, signal: AbortSignal) {
  const body = new FormData()
  body.append('file', file)
  return apiClient('/api/attachments', attachment, { method: 'POST', body, signal })
}

// The files picked for the next message. Each one uploads as soon as it's picked.
export function useAttachments() {
  const items = ref<PendingAttachment[]>([])
  const controllers = new Map<string, AbortController>()

  const ready = computed(() => items.value.every((i) => i.uploaded))
  const uploading = computed(() => items.value.some((i) => !i.uploaded && !i.error))
  const full = computed(() => items.value.length >= ATTACHMENTS_MAX)

  function patch(key: string, change: Partial<PendingAttachment>) {
    items.value = items.value.map((i) => (i.key === key ? { ...i, ...change } : i))
  }

  async function add(file: File) {
    const key = newId()
    if (file.size > ATTACHMENT_MAX_BYTES) {
      items.value = [...items.value, { key, name: file.name, error: 'Files can be up to 20 MB.' }]
      return
    }
    items.value = [...items.value, { key, name: file.name }]
    const controller = new AbortController()
    controllers.set(key, controller)
    try {
      patch(key, { uploaded: await upload(file, controller.signal) })
    } catch (err) {
      if (controller.signal.aborted) return
      patch(key, { error: err instanceof Error ? err.message : String(err) })
    } finally {
      controllers.delete(key)
    }
  }

  function addFiles(files: Iterable<File>) {
    for (const file of [...files].slice(0, ATTACHMENTS_MAX - items.value.length)) void add(file)
  }

  // A file already uploaded but never sent is deleted by the backend's daily cleanup.
  function remove(key: string) {
    controllers.get(key)?.abort()
    items.value = items.value.filter((i) => i.key !== key)
  }

  function clear() {
    for (const controller of controllers.values()) controller.abort()
    items.value = []
  }

  // The uploaded files, leaving none behind for the next message.
  function take(): Attachment[] {
    const uploaded = items.value.flatMap((i) => i.uploaded ?? [])
    clear()
    return uploaded
  }

  onScopeDispose(clear)
  return { items, ready, uploading, full, addFiles, remove, clear, take }
}
