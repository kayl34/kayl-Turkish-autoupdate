// 🇹🇷 Türkçeleştir: status bar button and window. Plain ES module, no build step.
// Everything runs on this computer's own Hermes, also while the window is connected to a remote one.
import { useEffect, useRef, useState } from 'react'
import { jsx, jsxs } from 'react/jsx-runtime'
import {
  Button, Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, StatusDot, STATUSBAR_AREAS, useI18n
} from '@hermes/plugin-sdk'

const ID = 'kayl-turkish-autoupdate'
const BUTTON = `${ID}:button`
const ORDER_KEY = 'hermes.desktop.statusbarOrder.v1'
// The status bar's own order; the button goes to the left of the workspace chip ("root").
const SHIPPED = ['workspace-cwd', 'running-timer', 'context-usage', 'cache-hit-rate', 'prompt-cache', 'tokens-per-second',
  'session-timer', 'plan-usage', 'system-resources', 'approval-mode']
const HALF_DAY = 12 * 3600 * 1000
const ACTIVE = ['preparing', 'installing', 'rolling-back']

let store = null
let registerLocale = () => () => {}
let dropLocale = () => {}
let openExternal = () => {}
let setOpen = () => {}
let setDot = () => {}

const api = (path, method = 'GET', body) =>
  window.hermesDesktop.api({ path: `/api/plugins/${ID}${path}`, method, body, connectionId: 'local', profile: 'default', timeoutMs: 180000 })

/** Hermes' own plugin manager, always that of this computer, also while the window shows a remote Hermes. */
const plugins = (path, body) =>
  window.hermesDesktop.api({ path: `/api/dashboard/agent-plugins/${path}`, method: 'POST', body, connectionId: 'local', profile: 'default', timeoutMs: 300000 })

/** Update this plugin the way the Market does. Returns null when it is done, or what Hermes' security scan wants the user to
 *  decide. `git`: installed by link, so Hermes pulls; a copy from the ZIP is installed again from the project's address, and
 *  is a linked one from then on. */
async function tryUpdate({ git, repo }, force) {
  if (git) {
    const r = await plugins(`${ID}/update`, { force })
    if (r.unchanged) return { count: null, files: [] } // installed from another address, which has nothing newer: offer the official one
    if (r.scan_blocked) {
      if (r.scan_verdict !== 'caution') throw new Error("Hermes'in güvenlik taraması bu güncellemeyi engelledi. Eklenti değiştirilmedi.")
      const serious = r.scan_findings.filter(f => ['critical', 'high'].includes(f.severity))
      // Most are in translation files (texts about passwords and remote connections), which are data: explained, not listed.
      const all = [...new Set(serious.map(f => `${f.file}: ${f.description}`))]
      const files = all.filter(n => !/^data\/packages\/v[\d.]+\/(pack|source)\/[\w.]+\.(yaml|json):/.test(n))
      return { count: r.scan_findings.length, files, texts: all.length > 2 * files.length }
    }
    if (!r.ok) throw new Error(r.error || 'Hermes eklentiyi güncellemedi. Eklenti değiştirilmedi.') // never shown as done
  } else if (!force) {
    return { count: null, files: [] } // replacing the folder is the question itself
  } else {
    await plugins('install', { identifier: repo, force: true, enable: true })
  }
  await window.hermesDesktop.reconcileDesktopPlugins?.()
  return null
}

/** Hermes loads the new plugin.js as soon as it is there, which closes this window: the new one opens it again and says what to do
 *  next. So that is noted before, and taken back if nothing was installed. */
async function updatePlugin(plugin, force) {
  const note = start => { store.set('updated', start); store.set('reopen', start) }
  let question = true // also after an error
  note(performance.timeOrigin)
  try {
    question = await tryUpdate(plugin, force)
    return question
  } finally {
    if (question) note(0)
  }
}

function reason(error) {
  const text = String(error?.message ?? error).replace(/^Error invoking remote method '[^']*':\s*/, '').replace(/^Error:\s*/, '')
  if (/plugin not found|\b404\b|"detail":\s*"not found"/i.test(text)) {
    return "Eklentinin arka plan bölümü henüz açık değil. Hermes Market > Eklentiler > Yüklü bölümünde Türkçeleştir anahtarını (bir kez daha) açın. · " +
      'The background part is still off: switch Türkçeleştir on (once more) in Hermes Market > Plugins > Installed.'
  }
  const body = text.match(/\{.*\}/s)
  try {
    return JSON.parse(body[0]).detail || text
  } catch {
    return text
  }
}

/** Put the button left of the workspace chip unless the saved order already has a place for it. */
// Hermes keeps this order in the computer's shared preferences and restores it from there at every start.
function placeButton() {
  try {
    const saved = JSON.parse(localStorage.getItem(ORDER_KEY) || '[]')
    if (saved.includes(BUTTON)) return // placed before, or moved by the user
    const order = saved.length ? saved : SHIPPED
    const at = Math.max(order.indexOf('workspace-cwd'), 0)
    const next = JSON.stringify([...order.slice(0, at), BUTTON, ...order.slice(at)])
    localStorage.setItem(ORDER_KEY, next)
    window.dispatchEvent(new StorageEvent('storage', { key: ORDER_KEY, newValue: next, storageArea: localStorage }))
    void window.hermesDesktop.uiPreferences?.write({ values: { [ORDER_KEY]: next } }).catch(() => {})
  } catch {
    // The button then simply stays where Hermes puts plugin items.
  }
}

const muted = { color: 'var(--ui-text-tertiary)' }
const line = { display: 'flex', justifyContent: 'space-between', gap: 16, padding: '5px 0', borderBottom: '1px solid var(--ui-stroke-tertiary, var(--ui-stroke-secondary))' }
const box = { display: 'flex', flexDirection: 'column', gap: 8, padding: 12, borderRadius: 8, background: 'var(--ui-bg-quaternary)' }

const Row = ({ label, children }) =>
  jsxs('div', { style: line, children: [jsx('span', { style: muted, children: label }), jsx('span', { style: { textAlign: 'right' }, children })] })

const when = iso => (iso ? new Date(iso).toLocaleDateString('tr-TR', { day: 'numeric', month: 'long', year: 'numeric' }) : '')

const failed = s => s.job.phase === 'prepare' && s.job.status === 'failed'

function headline(s) {
  const j = s.job.status
  if (ACTIVE.includes(j)) return 'İşlem sürüyor'
  if (s.job.phase === 'prepare') {
    if (j === 'failed') return `${s.target} için Türkçe paket hazırlanamadı`
    return `${s.target} için hazırlık ${j === 'cancelled' ? 'durduruldu' : 'yarım kaldı'}`
  }
  if (s.optional && s.action === 'prepare') return 'Hermes Türkçe; programa gömülü bazı metinler hâlâ İngilizce'
  if (s.action === 'approve') return `${s.target} hazır, onayınızı bekliyor`
  if (s.action === 'prepare') return s.mode === 'update' ? `Yeni kararlı sürüm var: ${s.target}` : 'Türkçe paket kurulabilir'
  if (s.action === 'external') return `Yeni sürüm var: ${s.latest}. Hermes'i kendi güncelleyicisiyle güncelleyin, sonra Türkçe paketi buradan yenileyin.`
  return 'Hermes güncel ve Türkçe'
}

function Progress({ job }) {
  const at = job.steps.indexOf(job.step)
  return jsxs('div', { style: box, role: 'status', children: [
    ...job.steps.map((s, i) => jsxs('div', { style: { display: 'flex', gap: 8, alignItems: 'baseline', ...(i > at ? muted : {}) }, children: [
      jsx('span', { style: { width: 14 }, children: i < at ? '✓' : i === at ? '●' : '○' }),
      jsxs('span', { children: [job.step_names[s], i === at && job.fraction > 0 ? ` (%${Math.round(job.fraction * 100)})` : ''] })
    ] }, s)),
    job.detail ? jsx('div', { style: { ...muted, fontSize: 12, overflowWrap: 'anywhere' }, children: job.detail }) : null
  ] })
}

function Plan({ plan, s, busy, approve }) {
  const c = plan.counts
  const whole = plan.mode !== 'pack'
  return jsxs('div', { style: box, children: [
    jsx('strong', { children: whole && plan.mode === 'update' ? `${plan.installed} → ${plan.tag}` : whole ? `${plan.tag} için Türkçe paket ve programa gömülü metinler` : `${plan.tag} için Türkçe paket` }),
    c ? jsxs('div', { children: [
      `Aynen korunan çeviri: ${c.reused.toLocaleString('tr-TR')} · Yeni çevrilen: ${c.translated}`,
      c.local_edits_kept ? ` · Korunan elle düzeltmeniz: ${c.local_edits_kept}` : '',
      ` · Kaldırılan: ${c.removed}`] })
      : jsx('div', { children: `${plan.keys.toLocaleString('tr-TR')} Türkçe metin` }),
    whole ? jsx('div', { children: 'Çeviri, bütünlük, uyumluluk ve derleme sınamaları geçti.' }) : null,
    whole ? jsx('div', { children: `Yalnızca ${plan.tag} kurulur (${plan.commit.slice(0, 10)}). Önce yedek alınır; bir sorun çıkarsa önceki sürüm kendiliğinden geri gelir.` }) : null,
    jsx('div', { children: 'Düğmeye basınca bu bilgisayarda bir onay penceresi açılır; orada Evet demeden hiçbir şey kurulmaz.' }),
    whole ? jsx('div', { children: 'Onaylayınca Hermes ve bu bilgisayardaki gateway kapanır, süren işler durur. İşlem bitince Hermes yeniden açılır. Bağlı olduğunuz uzak Hermes değişmez.' }) : null,
    ...plan.notes.map(n => jsx('div', { style: { overflowWrap: 'anywhere' }, children: `Dikkat: ${n}` }, n)),
    ...plan.blocked.map(n => jsx('div', { style: { color: 'var(--dt-destructive)', overflowWrap: 'anywhere' }, children: n }, n)),
    plan.approval_code
      ? jsx('div', { children: jsx(Button, { disabled: busy, onClick: () => approve(plan), children: whole ? `Onayla ve ${plan.tag} sürümünü kur` : 'Onayla ve kur' }) })
      : null
  ] })
}

/** A newer version of this plugin itself. */
function PluginUpdate({ plugin, busy, run }) {
  const [ask, setAsk] = useState(null)
  const [done, setDone] = useState(() => store.get('updated', 0) === performance.timeOrigin) // since this start of Hermes
  const go = force => run(async () => {
    const question = await updatePlugin({ ...plugin, git: plugin.git && ask?.count !== null }, force)
    setAsk(question)
    setDone(!question)
  })
  if (done) {
    return jsxs('div', { style: box, role: 'status', children: [
      jsx('strong', { children: 'Eklenti güncellendi.' }),
      jsx('div', { children: "Yeni sürüm, Hermes yeniden açılınca tümüyle kullanılır. Türkçe metinleriniz ve yedekleriniz yerinde duruyor." }),
      window.hermesDesktop.relaunchApp
        ? jsx('div', { children: jsx(Button, { onClick: () => window.hermesDesktop.relaunchApp(), children: "Hermes'i yeniden aç" }) }) : null
    ] })
  }
  if (!plugin?.latest) return null
  return jsxs('div', { style: box, children: [
    jsx('strong', { children: `Eklentinin yeni sürümü var: ${plugin.version} → ${plugin.latest.replace(/^v/, '')}` }),
    ask ? jsx('div', { children: ask.count === null
      ? `Eklenti, resmî adresinden yeniden kurulur: ${plugin.repo}. Hermes'in taraması tehlikeli bir şey bulursa kurulmaz; yalnızca uyarı verirse kurulur.`
      : `Hermes'in güvenlik taraması engelleyici bir şey bulmadı, ama ${ask.count} yeri dikkatinize sunuyor.${ask.texts ? ' Çoğu, çeviri dosyalarında parola ve uzak bağlantıdan söz eden arayüz metinleridir; o dosyalar çalıştırılmaz.' : ''}${ask.files.length ? ' Diğer önemli yerler:' : ''}` }) : null,
    ask?.files.length ? jsx('div', { style: { ...muted, fontSize: 12, maxHeight: 120, overflowY: 'auto', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }, children: ask.files.join('\n') }) : null,
    jsxs('div', { style: { display: 'flex', gap: 8 }, children: [
      jsx(Button, { disabled: busy, onClick: () => go(Boolean(ask)), children: busy ? 'Sürüyor…' : !ask ? 'Eklentiyi güncelle' : ask.count === null ? 'Evet, güncelle' : 'Yine de güncelle' }),
      ask ? jsx(Button, { variant: 'secondary', disabled: busy, onClick: () => setAsk(null), children: 'Vazgeç' }) : null
    ] })
  ] })
}

function Result({ job, locale, setLocale }) {
  if (job.status === 'done') {
    return jsxs('div', { style: box, children: [
      jsx('strong', { children: `${job.tag} kuruldu ve doğrulandı.` }),
      job.mode === 'pack' ? jsx('div', { children: 'Hermes yeniden açılınca bütün pencereler Türkçe metinleri kullanır.' }) : null,
      jsxs('div', { style: { display: 'flex', gap: 8 }, children: [
        locale === 'tr' ? null : jsx(Button, { onClick: () => setLocale('tr'), children: 'Arayüz dilini Türkçe yap' }),
        job.mode === 'pack' && window.hermesDesktop.relaunchApp
          ? jsx(Button, { variant: 'secondary', onClick: () => window.hermesDesktop.relaunchApp(), children: "Hermes'i yeniden aç" }) : null
      ] })
    ] })
  }
  const text = {
    'rolled-back': `Önceki sürüme dönüldü: ${job.restored ?? job.tag}.`,
    cancelled: job.error || 'Hazırlık durduruldu. Yapılan çeviriler saklandı.',
    interrupted: 'İşlem yarım kaldı (Hermes veya bilgisayar kapanmış olabilir). Hazırlık kaldığı yerden sürdürülebilir.',
    failed: job.error
  }[job.status]
  return text ? jsx('div', { style: { ...box, overflowWrap: 'anywhere', whiteSpace: 'pre-wrap' }, role: job.status === 'failed' ? 'alert' : 'status', children: text }) : null
}

function Panel() {
  const { locale, setLocale } = useI18n()
  const [s, setS] = useState(null)
  const [plan, setPlan] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(true)
  const [sure, setSure] = useState(null) // what going back would do, with its one-time approval code
  const live = useRef(true)

  const run = async fn => {
    setBusy(true)
    setError('')
    try {
      await fn()
    } catch (e) {
      if (live.current) setError(reason(e))
    } finally {
      if (live.current) setBusy(false)
    }
  }

  const take = async next => {
    if (!live.current) return
    setS(next)
    remember(next)
    setPlan(next.action === 'approve' && !ACTIVE.includes(next.job.status) ? await api('/plan') : null)
  }

  const load = async () => {
    await take(await api('/status'))
    await take(await api('/check', 'POST'))
  }

  useEffect(() => {
    live.current = true
    void run(load)
    return () => { live.current = false }
  }, [])

  const working = s && ACTIVE.includes(s.job.status)

  useEffect(() => {
    if (!working) return
    const timer = setInterval(async () => {
      try {
        const job = await api('/job')
        if (!live.current) return
        if (ACTIVE.includes(job.status)) setS(old => ({ ...old, job }))
        else await take(await api('/status'))
      } catch {
        // Hermes is closing for the installation.
      }
    }, 1500)
    return () => clearInterval(timer)
  }, [working])

  const act = (path, body) => run(async () => {
    let job
    try {
      job = await api(path, 'POST', body)
    } catch (e) {
      // An approval is good for one try and 15 minutes: show the present state again, with a new one.
      setSure(null)
      if (body) await api('/status').then(take).catch(() => {})
      throw e
    }
    if (['installing', 'rolling-back'].includes(job.status)) store.set('expectResult', true)
    setSure(null)
    setPlan(null)
    if (ACTIVE.includes(job.status)) setS(old => ({ ...old, job }))
    else {
      await take(await api('/status'))
      if (path !== '/cancel') await shareTexts()
    }
  })

  return jsxs('div', { style: { display: 'flex', flexDirection: 'column', gap: 14, fontSize: 13 }, children: [
    s ? jsxs('div', { children: [
      jsx('div', { style: { fontWeight: 600, paddingBottom: 6, ...(failed(s) ? { color: 'var(--dt-destructive)' } : {}) }, role: 'status', children: headline(s) }),
      jsx(Row, { label: 'Hermes sürümü', children: s.installed }),
      jsx(Row, { label: 'Türkçe paket', children: s.pack ? `${s.pack}${s.pack_fits ? '' : ' (bu sürüme ait değil)'}` : 'kurulu değil' }),
      jsx(Row, { label: 'En yeni kararlı sürüm', children: `${s.latest}${s.published ? ` · ${when(s.published)}` : ''}` })
    ] }) : jsx('div', { style: muted, children: error ? 'Durum okunamadı.' : 'Durum okunuyor…' }),
    s?.warning ? jsx('div', { style: muted, children: s.warning }) : null,
    s && !working ? jsx(PluginUpdate, { plugin: s.plugin, busy, run }) : null,
    working ? jsx(Progress, { job: s.job }) : s ? jsx(Result, { job: s.job, locale, setLocale }) : null,
    plan ? jsx(Plan, { plan, s, busy, approve: p => act('/install', { approval_code: p.approval_code }) }) : null,
    !plan && !error && !working && s?.action === 'approve' ? jsx('div', { style: muted, role: 'status', children: 'Onay bilgileri hazırlanıyor…' }) : null,
    error ? jsx('div', { role: 'alert', style: { color: 'var(--dt-destructive)', overflowWrap: 'anywhere' }, children: error }) : null,
    !s && error ? jsx('div', { children: jsx(Button, { variant: 'secondary', disabled: busy, onClick: () => run(load), children: 'Yeniden dene' }) }) : null,
    s ? jsxs('div', { style: { display: 'flex', gap: 8, flexWrap: 'wrap' }, children: [
      !working && s.action === 'prepare' ? jsx(Button, { disabled: busy, onClick: () => act('/prepare'),
        children: s.job.phase === 'prepare' ? 'Hazırlığı yeniden dene' : s.mode === 'update' ? 'Güncellemeyi hazırla' : s.optional ? 'Gömülü metinleri de Türkçe yap' : 'Türkçe paketi hazırla' }) : null,
      !working ? jsx(Button, { variant: 'secondary', disabled: busy, onClick: () => run(async () => take(await api('/check', 'POST'))), children: 'Yeniden denetle' }) : null,
      s.job.status === 'preparing' ? jsx(Button, { variant: 'secondary', onClick: () => act('/cancel'), children: 'Durdur' }) : null,
      !working && s.backup_from && !sure ? jsx(Button, { variant: 'secondary', disabled: busy, onClick: () => run(async () => setSure(await api('/rollback-plan'))), children: `${s.backup_from} sürümüne dön` }) : null
    ] }) : null,
    s?.backup_refused && !working ? jsx('div', { style: { ...muted, fontSize: 12 }, children:
      'Eski yedeğin sonradan değiştirilmediği kanıtlanamadığı için geri dönüş sunulmuyor. Yedek dosyalarınız yerinde duruyor; sonraki kurulum yeni ve korumalı bir yedek alır.' }) : null,
    sure ? jsxs('div', { style: box, children: [
      `Türkçe paket ve Hermes ${sure.to} durumuna döner. Sohbetleriniz ve hafıza korunur. Hermes gerekirse kapanıp yeniden açılır. Son olarak bu bilgisayarda bir onay penceresi açılır.`,
      jsxs('div', { style: { display: 'flex', gap: 8 }, children: [
        jsx(Button, { variant: 'destructive', disabled: busy, onClick: () => act('/rollback', { approval_code: sure.approval_code }), children: 'Evet, geri dön' }),
        jsx(Button, { variant: 'secondary', onClick: () => setSure(null), children: 'Vazgeç' })
      ] })
    ] }) : null,
    s?.action === 'prepare' && !working ? jsx('div', { style: { ...muted, fontSize: 12 }, children: s.optional
      ? 'İsteğe bağlı. Hermes Desktop bu bilgisayarda yeniden derlenir ve sınanır; yarım saat kadar sürer ve birkaç GB boş alan ister. Bu sırada Hermes açık kalır. Onayınız olmadan hiçbir şey kurulmaz.'
      : 'Hazırlık sırasında Hermes açık kalır. Yalnızca yeni ve değişen metinler, kullandığınız yapay zekâ modeliyle ve onun kotasıyla çevrilir. Onayınız olmadan hiçbir şey kurulmaz.' }) : null,
    jsxs('div', { style: { ...muted, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, fontSize: 12, borderTop: '1px solid var(--ui-stroke-secondary)', paddingTop: 10 }, children: [
      jsx('span', { children: `Sürüm ${s?.plugin?.version ?? '…'} · Geliştirici: İlkay Engin · Firstmoon Projects` }),
      jsx(Button, { variant: 'secondary', size: 'sm', disabled: !s?.support_url, title: !s ? 'Durum okunuyor…' : s.support_url ? 'Gönüllü destek; hiçbir özelliği etkilemez' : 'Destek adresi tanımlanmadı',
        onClick: () => openExternal(s.support_url), children: '☕ Bana bir kahve ısmarla' })
    ] })
  ] })
}

/** The texts installed on this computer also serve a window connected to a remote Hermes that has no, or an older, Turkish
 *  pack. Hermes merges them per key and drops them with this plugin. Which language is shown stays the user's setting. */
async function shareTexts() {
  try {
    const { translations } = await api('/pack')
    dropLocale()
    dropLocale = Object.keys(translations).length ? registerLocale('tr', { translations }) : () => {}
    return true
  } catch {
    return false // not started yet; asked again
  }
}

/** What the button shows without asking again: a dot while something waits for the user. */
function remember(s) {
  // What is only offered gets no dot before the user has asked for it.
  const waiting = (s.optional ? s.action === 'approve' || s.job.phase === 'prepare' : ['prepare', 'approve'].includes(s.action)) || Boolean(s.plugin?.latest)
  const dot = waiting && failed(s) ? 'failed' : waiting
  store.set('waiting', dot)
  store.set('checked', Date.now())
  setDot(dot)
}

// Drawn, because Windows shows the flag emoji as the letters "TR".
function Flag() {
  return jsxs('svg', { viewBox: '0 0 30 20', 'aria-hidden': true,
    style: { height: '0.8em', width: '1.2em', flexShrink: 0, borderRadius: 1, display: 'inline-block' }, children: [
      jsx('rect', { width: 30, height: 20, fill: '#e30a17' }),
      jsx('circle', { cx: 10, cy: 10, r: 5, fill: '#fff' }),
      jsx('circle', { cx: 11.25, cy: 10, r: 4, fill: '#e30a17' }),
      jsx('polygon', { points: '13.92,10.00 15.65,9.44 15.65,7.62 16.72,9.09 18.44,8.53 17.38,10.00 18.44,11.47 16.72,10.91 15.65,12.38 15.65,10.56', fill: '#fff' })
    ] })
}

function TurkishButton() {
  const { locale } = useI18n()
  const [open, show] = useState(() => store.get('reopen', 0) === performance.timeOrigin)
  const [dot, mark] = useState(() => store.get('waiting', false))
  setOpen = show
  setDot = mark
  const label = locale === 'tr' ? 'Türkçeleştir' : 'Turkish / Türkçeleştir'
  return jsxs('span', { style: { display: 'inline-flex', height: '100%' }, children: [
    jsxs('button', {
      type: 'button',
      className: 'inline-flex h-full items-center gap-1 rounded-none px-1.5 text-[0.6875rem] text-(--ui-text-tertiary) transition-colors hover:bg-(--chrome-action-hover) hover:text-foreground disabled:cursor-default disabled:opacity-45',
      'aria-haspopup': 'dialog', 'data-kayl-turkish': 'button',
      title: dot === 'failed' ? 'Türkçe paket hazırlanamadı; ayrıntılar pencerede' : dot ? 'Türkçe güncelleme bekliyor' : 'Hermes Türkçe paketi ve güncellemeler',
      onClick: () => show(true),
      children: [jsx(Flag, {}), label, dot ? jsx(StatusDot, { tone: dot === 'failed' ? 'bad' : 'warn' }) : null]
    }),
    jsx(Dialog, { open, onOpenChange: value => { show(value); store.set('reopen', 0); if (!value) void api('/seen', 'POST').catch(() => {}) }, children:
      open ? jsxs(DialogContent, { 'data-kayl-turkish': 'window', children: [
        jsxs(DialogHeader, { children: [
          jsxs(DialogTitle, { children: [jsx(Flag, {}), ' Türkçeleştirme ve güncelleme'] }),
          jsx(DialogDescription, { children: "Bu bilgisayardaki Hermes'i Türkçe tutar ve kararlı sürümlere güvenle geçirir." })
        ] }),
        jsx(Panel, {})
      ] }) : null })
  ] })
}

let shared = false

async function background() {
  if (!shared) shared = await shareTexts()
  const expecting = store.get('expectResult', false)
  if (!expecting && Date.now() - store.get('checked', 0) < HALF_DAY) return
  try {
    const s = await api('/check', 'POST')
    remember(s)
    if (expecting && !ACTIVE.includes(s.job.status)) {
      store.set('expectResult', false)
      if (!s.job.seen) setOpen(true)
    }
  } catch {
    // Offline or still starting: the next round tries again.
  }
}

export default {
  id: ID,
  name: '🇹🇷 Türkçeleştir',
  register(ctx) {
    if (!window.hermesDesktop?.api) return // a browser window: the installation is not on this side
    store = ctx.storage
    registerLocale = ctx.i18n.registerAppLocale
    shared = false
    openExternal = url => void ctx.os.openExternal(url)
    ctx.register({ id: 'button', area: STATUSBAR_AREAS.right, order: 1, render: () => jsx(TurkishButton, {}) })
    placeButton()
    ctx.setTimeout(background, 3000)
    ctx.setInterval(() => void background(), 60 * 1000)
    ctx.onDispose(() => { setOpen = setDot = () => {} })
  }
}
