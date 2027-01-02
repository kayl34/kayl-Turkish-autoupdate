// 🇹🇷 Türkçeleştir: installer. Hermes puts a plugin that is only a window on THIS computer, whichever machine the window is
// connected to. This one asks once, lets this computer's own Hermes install the plugin itself, and removes itself afterwards.
import { useEffect, useState } from 'react'
import { jsx, jsxs } from 'react/jsx-runtime'
import { Button, Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, STATUSBAR_AREAS } from '@hermes/plugin-sdk'

const ID = 'kayl-Turkish-kurulum'
const PLUGIN = 'kayl-turkish-autoupdate'
const VERSION = '1.2.2'
const REPO = 'https://github.com/kayl34/kayl-Turkish-autoupdate'
// Where Hermes keeps the user's on/off choices for window plugins. Its own installation window writes the same choice.
const CHOICES = 'hermes.desktop.pluginDecisions.v2'

const local = (path, method = 'GET', body) =>
  window.hermesDesktop.api({ path, method, body, connectionId: 'local', profile: 'default', timeoutMs: 300000 })

const number = v => String(v).split('.').reduce((n, part) => n * 1000 + (parseInt(part, 10) || 0), 0)

/** 'install', 'restart' (installed since this window started, so it still shows the old button or none), 'ready', or 'off' (the
 *  button is missing). `during`: the start of the window in which this installer installed it. */
async function look(during) {
  await local('/api/dashboard/plugins/rescan').catch(() => null) // Hermes keeps the list from earlier, also when the plugin was changed elsewhere
  const found = (await local('/api/dashboard/plugins')).find(p => p.name === PLUGIN)
  if (!found || number(found.version) < number(VERSION)) return { step: 'install', from: found?.version }
  if (during === performance.timeOrigin) return { step: 'restart' }
  return { step: document.querySelector('[data-kayl-turkish="button"]') ? 'ready' : 'off' }
}

/** The scan's notes for the user. Most are in translation files (texts about passwords and remote connections), which are data: counted, not listed. */
function scanned(count, serious) {
  const notes = [...new Set(serious)]
  const code = notes.filter(n => !/data\/packages\/v[\d.]+\/(pack|source)\/[\w.]+\.(yaml|json)/.test(n))
  return { count, notes: code, texts: notes.length > 2 * code.length }
}

/** Returns null when it is installed, or what the user has to decide first: { notes } of Hermes' security scan, or { replace }, a
 *  copy that Hermes can only replace as a whole. Nothing is forced before the user has read that (`asked`). */
async function install(from, asked) {
  let r = {}
  if (from && !asked?.replace) {
    r = await local(`/api/dashboard/agent-plugins/${PLUGIN}/update`, 'POST', { force: Boolean(asked) }).catch(e => {
      if (/not a git checkout/i.test(String(e?.message))) return { unchanged: true } // it came from the ZIP
      throw e
    })
    if (r.scan_blocked) {
      if (r.scan_verdict !== 'caution') throw new Error("Hermes'in güvenlik taraması bu sürümü engelledi. Hiçbir şey değiştirilmedi.")
      const serious = r.scan_findings.filter(f => ['critical', 'high'].includes(f.severity))
      return scanned(r.scan_findings.length, serious.map(f => `${f.file}: ${f.description}`))
    }
    if (r.unchanged) return { replace: true }
  } else {
    try {
      r = await local('/api/dashboard/agent-plugins/install', 'POST', { identifier: REPO, force: Boolean(asked), enable: true })
    } catch (e) {
      const text = reason(e)
      const count = text.match(/Requires confirmation .*?(\d+) findings/)?.[1]
      if (asked || !count) throw e
      return scanned(count, text.split('\n').filter(l => /^\s+(CRITICAL|HIGH)\s/.test(l)).map(l => l.trim().replace(/\s+/g, ' ')))
    }
  }
  if (!r.ok) throw new Error(r.error || r.detail || 'Hermes eklentiyi kurmadı.')
  await window.hermesDesktop.reconcileDesktopPlugins?.()
  const choices = JSON.parse(localStorage.getItem(CHOICES) || '{}')
  localStorage.setItem(CHOICES, JSON.stringify({ ...choices, [PLUGIN]: true }))
  return null
}

function reason(error) {
  const text = String(error?.message ?? error).replace(/^Error invoking remote method '[^']*':\s*/, '').replace(/^Error:\s*/, '')
  try {
    return JSON.parse(text.match(/\{.*\}/s)[0]).detail || text
  } catch {
    return text
  }
}

const TEXT = {
  install: "Türkçe dil paketi ve 🇹🇷 düğmesi bu bilgisayardaki Hermes'e kurulur. Başka bir makineye (VPS) bağlı olsanız da oraya dokunulmaz. Çevirileriniz ve yedekleriniz korunur.",
  restart: "Kuruldu. Hermes'i yeniden açın; 🇹🇷 düğmesi en altta görünür.",
  ready: 'Hazır. En alttaki 🇹🇷 düğmesini kullanabilirsiniz; sonraki güncellemeler de oradan gelir.',
  off: 'Kuruldu, ama 🇹🇷 düğmesi henüz görünmüyor. Hermes Market > Eklentiler > Yüklü bölümünde Türkçeleştir anahtarını açıp Hermes\'i yeniden açın.'
}

function Installer({ storage }) {
  const [state, setState] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [open, setOpen] = useState(true)
  const [ask, setAsk] = useState(null)

  const run = async fn => {
    setBusy(true)
    setError('')
    try {
      await fn()
    } catch (e) {
      setError(reason(e))
    } finally {
      setBusy(false)
    }
  }
  const check = () => run(async () => setState(await look(storage.get('installed', 0))))

  useEffect(() => {
    const timer = setTimeout(check, 2500) // after a start the other plugins need a moment to draw their buttons
    return () => clearTimeout(timer)
  }, [])

  const leave = async () => {
    setOpen(false)
    storage.set('installed', 0)
    await window.hermesDesktop.removeDesktopPlugin({ name: ID })
  }
  const go = () => run(async () => {
    const question = await install(state.from, ask)
    setAsk(question)
    if (question) return
    storage.set('installed', performance.timeOrigin)
    setState({ step: 'restart' })
  })
  const reopen = () => run(() => window.hermesDesktop.relaunchApp())

  const step = state?.step
  // Closing the window before the restart keeps the installer: after the next start it says whether all is well, then goes.
  const close = () => {
    if (busy || (!step && !error)) return
    if (step !== 'restart') return void leave()
    setOpen(false)
  }
  // It opens while Hermes' own installation window is still there: a second click meant for that window, or a key, must not close and remove it.
  const stay = event => event.preventDefault()
  return jsx(Dialog, { open, onOpenChange: value => { if (!value) close() }, children:
    jsxs(DialogContent, { 'data-kayl-turkish': 'installer', onInteractOutside: stay, onEscapeKeyDown: stay, children: [
      jsxs(DialogHeader, { children: [
        jsx(DialogTitle, { children: "Hermes'i Türkçe yap" }),
        jsx(DialogDescription, { children: step ? TEXT[step] : error ? 'Bu bilgisayardaki Hermes yanıt vermedi.' : "Bu bilgisayardaki Hermes'e bakılıyor…" })
      ] }),
      step === 'install' ? jsx('div', { style: { fontSize: 12, color: 'var(--ui-text-tertiary)', overflowWrap: 'anywhere' }, children:
        `${state.from ? `Sürüm ${state.from} → ${VERSION}` : `Sürüm ${VERSION}`} · ${REPO} · Hermes kodu kurmadan önce tarar; tehlikeli bulursa kurmaz.` }) : null,
      ask ? jsx('div', { role: 'status', style: { overflowWrap: 'anywhere' }, children: ask.replace
        ? `Kurulu kopya, resmî adresten yeniden kurulur: ${REPO}. Hermes'in taraması tehlikeli bir şey bulursa kurulmaz; yalnızca uyarı verirse kurulur.`
        : `Hermes'in güvenlik taraması engelleyici bir şey bulmadı, ama ${ask.count} yeri dikkatinize sunuyor.${ask.texts ? ' Çoğu, çeviri dosyalarında parola ve uzak bağlantıdan söz eden arayüz metinleridir; o dosyalar çalıştırılmaz.' : ''}${ask.notes.length ? ' Diğer önemli yerler:' : ''}` }) : null,
      ask?.notes?.length ? jsx('div', { style: { fontSize: 12, color: 'var(--ui-text-tertiary)', maxHeight: 120, overflowY: 'auto', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }, children: ask.notes.join('\n') }) : null,
      error ? jsx('div', { role: 'alert', style: { color: 'var(--dt-destructive)', overflowWrap: 'anywhere' }, children: error }) : null,
      jsxs('div', { style: { display: 'flex', gap: 8 }, children: [
        !step && error ? jsx(Button, { disabled: busy, onClick: check, children: 'Yeniden dene' }) : null,
        step === 'install' ? jsx(Button, { disabled: busy, onClick: go, children: busy ? 'Kuruluyor…' : ask ? (ask.replace ? 'Evet, güncelle' : 'Yine de kur') : state.from ? 'Bu bilgisayarda güncelle' : 'Bu bilgisayara kur' }) : null,
        step === 'restart' ? jsx(Button, { disabled: busy, onClick: reopen, children: "Hermes'i yeniden aç" }) : null,
        step === 'ready' || step === 'off' ? jsx(Button, { onClick: leave, children: 'Tamam' }) : null,
        step === 'install' || (!step && error) ? jsx(Button, { variant: 'secondary', disabled: busy, onClick: leave, children: 'Vazgeç' }) : null
      ] })
    ] }) })
}

export default {
  id: ID,
  name: '🇹🇷 Türkçeleştir kurulumu',
  register(ctx) {
    if (!window.hermesDesktop?.api) return // a browser window: nothing can be installed on this side
    ctx.register({ id: 'installer', area: STATUSBAR_AREAS.right, order: 99, render: () => jsx(Installer, { storage: ctx.storage }) })
  }
}
