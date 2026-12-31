<script setup lang="ts">
// Stars behind a region of the app. Regions next to each other show one continuous sky.
import { useTemplateRef } from 'vue'
import { useGlyphCanvas } from '@/composables/useGlyphCanvas'
import { useSky } from '@/composables/useSky'
import { FIELD, STARS, wrap } from '@/lib/sky'

// Dims the stars in a centred column this wide (px), where there is text to read.
const { quietWidth = 0 } = defineProps<{ quietWidth?: number }>()

const canvas = useTemplateRef<HTMLCanvasElement>('canvas')
// Characters in the longest line a star of the nearest layer can draw.
const LONGEST = 16
const { offset, depth: chatDepth } = useSky()

useGlyphCanvas(
  canvas,
  () => [offset.value, chatDepth.value, quietWidth],
  ({ ctx, width, height, left, font, color, accent }) => {
    const quietFrom = (width - quietWidth) / 2
    for (const { depth, fontSize, alpha, stars } of STARS) {
      const length = Math.round(chatDepth.value * LONGEST * (0.25 + 0.75 * depth))
      const tall = (length + 1) * fontSize
      // Only the few nearest stars are blue.
      ctx.fillStyle = depth > 0.5 ? accent : color
      ctx.font = `${fontSize}px ${font}`
      for (const star of stars) {
        const y0 = wrap(star.y - offset.value * depth, FIELD.height)
        for (let x = wrap(star.x - left, FIELD.width); x < width; x += FIELD.width) {
          const quiet = quietWidth > 0 && x > quietFrom && x < width - quietFrom
          const strength = quiet ? alpha * 0.18 : alpha
          for (let y = y0 - FIELD.height; y < height + tall; y += FIELD.height) {
            if (y < -tall) continue
            ctx.globalAlpha = strength
            ctx.fillText(star.glyph, x, y)
            // The tail, fading as it gets longer.
            for (let i = 1; i <= length; i++) {
              ctx.globalAlpha = strength * 0.75 * (1 - i / (length + 1))
              ctx.fillText('|', x, y + i * fontSize)
            }
          }
        }
      }
    }
    ctx.globalAlpha = 1
  },
)
</script>

<template>
  <canvas
    ref="canvas"
    class="pointer-events-none absolute inset-0 size-full font-mono text-foreground/60"
    aria-hidden="true"
  />
</template>
