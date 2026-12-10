import { describe, expect, it } from 'vitest'
import { toSegments } from './markdown'

const json = (value: unknown) => '```json\n' + JSON.stringify(value) + '\n```'

describe('toSegments', () => {
  it('turns a markdown table into a table segment with plain-text cells', () => {
    const segments = toSegments('Intro\n\n| Machine | Cups |\n| --- | --- |\n| **NV-1** | 212 |\n')
    expect(segments).toEqual([
      { kind: 'html', html: '<p>Intro</p>\n' },
      {
        kind: 'table',
        columns: ['Machine', 'Cups'],
        rows: [{ Machine: 'NV-1', Cups: '212' }],
        source: 'markdown',
      },
    ])
  })

  it('renders a table whose last row is still streaming in, with the missing cells empty', () => {
    expect(toSegments('| a | b |\n| --- | --- |\n| 1 |')).toEqual([
      { kind: 'table', columns: ['a', 'b'], rows: [{ a: '1', b: '' }], source: 'markdown' },
    ])
  })

  it('turns a JSON array of objects into a table, stringifying nested values', () => {
    const rows = [
      { id: 1, ok: true, tags: ['a'] },
      { id: 2, note: null },
    ]
    const [segment] = toSegments(json(rows))
    expect(segment).toMatchObject({
      kind: 'table',
      source: 'json',
      columns: ['id', 'ok', 'tags', 'note'],
      rows: [
        { id: 1, ok: true, tags: '["a"]', note: null },
        { id: 2, ok: null, tags: null, note: null },
      ],
    })
  })

  it('leaves JSON that is not a list of objects as a code block', () => {
    for (const value of [{ a: 1 }, [], [[1, 2]], [1, 2]]) {
      expect(toSegments(json(value))).toEqual([
        { kind: 'html', html: expect.stringContaining('code-block') },
      ])
    }
  })

  it('escapes code and opens links in a new tab', () => {
    const [segment] = toSegments('```\n<script>x</script>\n```\n\n[docs](https://example.com)')
    expect(segment).toMatchObject({ kind: 'html' })
    const html = segment?.kind === 'html' ? segment.html : ''
    expect(html).toContain('&lt;script&gt;')
    expect(html).toContain('target="_blank"')
    expect(html).toContain('rel="noopener noreferrer"')
  })
})
