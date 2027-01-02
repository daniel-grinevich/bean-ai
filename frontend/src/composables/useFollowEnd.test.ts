import { render } from '@testing-library/vue'
import { describe, expect, it } from 'vitest'
import { defineComponent, nextTick, ref } from 'vue'
import { useFollowEnd } from './useFollowEnd'

// happy-dom has no layout, so the scroll area is an element with the sizes set by hand.
function setup() {
  const el = document.createElement('div')
  const height = ref(1000)
  let top = 0
  Object.defineProperties(el, {
    clientHeight: { get: () => 400 },
    scrollHeight: { get: () => height.value },
    scrollTop: {
      get: () => top,
      set: (value: number) => {
        top = Math.max(0, Math.min(value, height.value - 400))
        el.dispatchEvent(new Event('scroll'))
      },
    },
    scrollTo: { value: (options: ScrollToOptions) => (el.scrollTop = options.top ?? 0) },
  })
  let api!: ReturnType<typeof useFollowEnd>
  render(
    defineComponent({
      setup: () => {
        api = useFollowEnd(ref(el), () => height.value)
        return () => null
      },
    }),
  )
  const grow = async (by: number) => {
    height.value += by
    await nextTick()
  }
  const gap = () => height.value - el.scrollTop - 400
  return { el, api, grow, gap }
}

describe('useFollowEnd', () => {
  it('stays at the end as content grows, however much arrives at once', async () => {
    const { grow, gap } = setup()
    await grow(20)
    expect(gap()).toBe(0)
    await grow(900)
    expect(gap()).toBe(0)
  })

  it('keeps following when a scroll event finds the content already taller', async () => {
    const { el, api, grow, gap } = setup()
    api.toEnd()
    await grow(0)
    el.dispatchEvent(new Event('scroll'))
    await grow(300)
    expect(gap()).toBe(0)
  })

  it('stops when the user scrolls up, even a little', async () => {
    const { el, api, grow } = setup()
    api.toEnd()
    el.scrollTop -= 15
    const top = el.scrollTop
    await grow(500)
    expect(el.scrollTop).toBe(top)
  })

  it('offers the way back only when the end is out of reach, and follows again after it', async () => {
    const { el, api, grow, gap } = setup()
    api.toEnd()
    el.scrollTop -= 15
    expect(api.away.value).toBe(false)
    el.scrollTop -= 200
    expect(api.away.value).toBe(true)
    api.toEnd('smooth')
    expect(api.away.value).toBe(false)
    await grow(500)
    expect(gap()).toBe(0)
  })

  it('follows again once the user scrolls back down to the end', async () => {
    const { el, api, grow, gap } = setup()
    api.toEnd()
    el.scrollTop -= 200
    el.scrollTop += 150
    await grow(500)
    expect(gap()).toBe(0)
  })

  it('stays where it is once stopped, for opening at a message', async () => {
    const { el, api, grow } = setup()
    api.stop()
    const top = el.scrollTop
    await grow(500)
    expect(el.scrollTop).toBe(top)
  })
})
