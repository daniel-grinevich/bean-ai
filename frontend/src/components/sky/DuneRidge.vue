<script setup lang="ts">
// Sand dunes drawn in characters. Placed next to each other they form one landscape.
import { useTemplateRef } from 'vue'
import { useGlyphCanvas } from '@/composables/useGlyphCanvas'
import { duneAt } from '@/lib/sky'

const CELL = { width: 6, height: 7 }

const canvas = useTemplateRef<HTMLCanvasElement>('canvas')

useGlyphCanvas(
  canvas,
  () => null,
  ({ ctx, width, height, left, font }) => {
    ctx.font = `8px ${font}`
    // Start on the page's grid, not the canvas's, so the columns line up across regions.
    for (let x = -(left % CELL.width); x < width; x += CELL.width)
      for (let y = CELL.height; y <= height; y += CELL.height) {
        const glyph = duneAt(x + left, 1 - y / height)
        if (glyph !== ' ') ctx.fillText(glyph, x, y)
      }
  },
)
</script>

<template>
  <canvas ref="canvas" class="pointer-events-none font-mono" aria-hidden="true" />
</template>
