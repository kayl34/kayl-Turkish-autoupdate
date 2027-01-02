#!/usr/bin/env node
// Compare patched TypeScript files with the release's own ones: which problems are new? Reads the files, runs nothing of them.
//
//   KTA_DEPS=<checkout with node_modules> node check-code.mjs <list.json> <result.json>
//   list: [{file, before, after}]   result: {file: ["TS2304 Cannot find name 't'.", ...]}
import { readFileSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { join, resolve } from 'node:path'

const ts = createRequire(join(resolve(process.env.KTA_DEPS), 'apps/desktop/package.json'))('typescript')
const list = JSON.parse(readFileSync(process.argv[2], 'utf8'))
// Unknown, doubled and conflicting names. Everything else needs the whole program; the isolated build checks that.
const CODES = new Set([1117, 2300, 2304, 2440, 2448, 2451, 2552, 2663])

function problems(paths) {
  const program = ts.createProgram(paths, {
    noResolve: true, noEmit: true, jsx: ts.JsxEmit.Preserve, target: ts.ScriptTarget.ES2023, module: ts.ModuleKind.ESNext,
    moduleResolution: ts.ModuleResolutionKind.Bundler, types: [], skipLibCheck: true, strict: true
  })
  return paths.map(path => {
    const source = program.getSourceFile(path)
    const text = d => `TS${d.code} ${ts.flattenDiagnosticMessageText(d.messageText, ' ')}`
    return [...program.getSyntacticDiagnostics(source).map(text),
      ...program.getSemanticDiagnostics(source).filter(d => CODES.has(d.code)).map(text)]
  })
}

const before = problems(list.map(x => x.before))
const after = problems(list.map(x => x.after))
const result = {}
list.forEach(({ file }, i) => {
  const left = [...before[i]]
  const fresh = after[i].filter(p => {
    const at = left.indexOf(p)
    if (at >= 0) left.splice(at, 1)
    return at < 0
  })
  if (fresh.length) result[file] = fresh.slice(0, 5)
})
writeFileSync(process.argv[3], JSON.stringify(result, null, 1))
