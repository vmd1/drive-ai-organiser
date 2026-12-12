const MAX_DEPTH = 3

const clean = (s: string) => s.replace(/[\u0000-\u001f\u007f]/g, '').replace(/\s+/g, ' ').trim()

/** "Finance/Invoices" form, or null if nothing usable is left. */
export function cleanFolderPath(path: string): string | null {
  const parts = path.split('/').map((p) => clean(p).slice(0, 80)).filter((p) => p && p !== '.' && p !== '..')
  return parts.length ? parts.slice(0, MAX_DEPTH).join('/') : null
}

export function cleanTaxonomy(paths: unknown[]): string[] {
  const out = new Map<string, string>()
  for (const raw of paths) {
    if (typeof raw !== 'string') continue
    const path = cleanFolderPath(raw)
    if (!path) continue
    const parts = path.split('/')
    for (let i = 1; i <= parts.length; i++) {
      const prefix = parts.slice(0, i).join('/')
      if (!out.has(prefix.toLowerCase())) out.set(prefix.toLowerCase(), prefix)
    }
  }
  return [...out.values()].sort((a, b) => a.localeCompare(b))
}

const extensionOf = (name: string) => /\.[A-Za-z0-9]{1,8}$/.exec(name)?.[0] ?? ''

/** A safe version of a suggested name. The original extension always wins. */
export function cleanName(suggested: string, original: string): string {
  const ext = extensionOf(original)
  let stem = clean(suggested).replace(/[/\\:*?"<>|]/g, '-')
  // Drop whatever extension the model put on, including ones added to Google Docs.
  stem = stem.replace(/\.(pdf|docx?|xlsx?|pptx?|txt|md|csv|jpe?g|png|gif|heic|mp4|mov|zip)$/i, '')
  if (ext && stem.toLowerCase().endsWith(ext.toLowerCase())) stem = stem.slice(0, -ext.length)
  stem = stem.replace(/^[.\s-]+|[.\s]+$/g, '').slice(0, 150)
  return stem ? stem + ext : original
}

const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']

/** Small models invent dates. Drop a date prefix unless the file or its old name actually says it. */
export function dropInventedDate(name: string, source: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})[\s_-]+/.exec(name)
  if (!match) return name
  const [prefix, year, mm, dd] = match
  const d = `0?${Number(dd)}(?!\\d)`
  const m = `0?${Number(mm)}`
  const month = `${MONTHS[Number(mm) - 1]}[a-z]*\\.?`
  const forms = [
    `${year}[-/.]?${mm}[-/.]?${dd}`,
    `(?<!\\d)${d}(st|nd|rd|th)?( of)? ${month},? ${year}`,
    `${month} ${d}(st|nd|rd|th)?,? ${year}`,
    // Day first or month first: both are in common use.
    `(?<!\\d)0?${Number(dd)}[-/.]${m}[-/.](${year}|${year.slice(2)}(?!\\d))`,
    `(?<!\\d)${m}[-/.]0?${Number(dd)}[-/.](${year}|${year.slice(2)}(?!\\d))`,
  ]
  const supported = !!MONTHS[Number(mm) - 1] && forms.some((f) => new RegExp(f, 'i').test(source))
  return supported ? name : name.slice(prefix.length) || name
}
