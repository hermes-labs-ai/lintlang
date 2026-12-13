import { readFileSync } from 'node:fs'
import { dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'hermes-lintlang-skill'
export const inject = ['skills']

export function apply(ctx) {
  const path = fileURLToPath(new URL('./skills/lintlang/SKILL.md', import.meta.url))
  const markdown = readFileSync(path, 'utf8')
  const end = markdown.indexOf('\n---\n', 4)
  if (!markdown.startsWith('---\n') || end === -1) {
    throw new Error('The bundled LintLang skill is missing its frontmatter')
  }

  ctx.skills.register({
    name: 'lintlang',
    description: 'Audit a named agent instruction, skill, or tool definition for ambiguous instructions, missing boundaries, and schema mismatches before runtime.',
    content: markdown.slice(end + '\n---\n'.length).trim(),
    path,
    source: 'bundled',
    resourceBase: { kind: 'directory', path: dirname(path) },
  })
}
