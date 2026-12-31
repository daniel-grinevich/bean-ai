import { useDevicePixelRatio, useElementBounding, useMutationObserver } from '@vueuse/core'
import { type Ref, shallowRef, watch } from 'vue'

export interface GlyphPainter {
  ctx: CanvasRenderingContext2D
  width: number
  height: number
  // Where the canvas starts on the page, to line up with its neighbours.
  left: number
  font: string
  // The canvas's own text colour, and the theme's accent.
  color: string
  accent: string
}

// Draws characters on a canvas that fills its parent, sharp on any screen, in the CSS text colour.
// Paints again when the canvas changes size, the theme changes or `redraw` does.
export function useGlyphCanvas(
  canvas: Readonly<Ref<HTMLCanvasElement | null>>,
  redraw: () => unknown,
  paint: (painter: GlyphPainter) => void,
) {
  const { width, height, left } = useElementBounding(canvas)
  const { pixelRatio } = useDevicePixelRatio()

  // The theme is a class on <html>.
  const theme = shallowRef(0)
  useMutationObserver(document.documentElement, () => theme.value++, { attributeFilter: ['class'] })

  watch(
    [width, height, left, pixelRatio, theme, redraw],
    () => {
      const el = canvas.value
      const ctx = el?.getContext('2d')
      if (!el || !ctx || !width.value || !height.value) return
      const w = Math.round(width.value * pixelRatio.value)
      const h = Math.round(height.value * pixelRatio.value)
      if (el.width !== w) el.width = w
      if (el.height !== h) el.height = h
      const style = getComputedStyle(el)
      ctx.setTransform(pixelRatio.value, 0, 0, pixelRatio.value, 0, 0)
      ctx.clearRect(0, 0, width.value, height.value)
      ctx.fillStyle = style.color
      paint({
        ctx,
        width: width.value,
        height: height.value,
        left: left.value,
        font: style.fontFamily,
        color: style.color,
        accent: style.getPropertyValue('--primary'),
      })
    },
    { flush: 'post' },
  )
}
