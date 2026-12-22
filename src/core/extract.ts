import type { DriveProvider } from './drive/provider'
import type { DriveItem } from './types'

const MAX_BYTES = 20 * 1024 * 1024
export const EXCERPT_CHARS = 2000

const EXPORTS: Record<string, string> = {
  'application/vnd.google-apps.document': 'text/plain',
  'application/vnd.google-apps.presentation': 'text/plain',
  'application/vnd.google-apps.spreadsheet': 'text/csv',
}
const DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'

const decode = (bytes: Uint8Array) => new TextDecoder().decode(bytes)

/** The start of a file's text, or '' when the type has none we can read. */
export async function excerpt(drive: DriveProvider, item: DriveItem): Promise<string> {
  let text = ''
  const exportType = EXPORTS[item.mimeType]
  if (exportType) {
    text = decode(await drive.exportAs(item.id, exportType))
  } else if ((item.size ?? 0) <= MAX_BYTES) {
    if (item.mimeType.startsWith('text/') || item.mimeType === 'application/json') {
      text = decode(await drive.download(item.id))
    } else if (item.mimeType === 'application/pdf') {
      const { extractText, getDocumentProxy } = await import('unpdf')
      const pdf = await getDocumentProxy(await drive.download(item.id))
      text = (await extractText(pdf, { mergePages: true })).text
    } else if (item.mimeType === DOCX) {
      const mammoth = await import('mammoth')
      text = (await mammoth.default.extractRawText({ buffer: Buffer.from(await drive.download(item.id)) })).value
    }
  }
  return text.replace(/\s+/g, ' ').trim().slice(0, EXCERPT_CHARS)
}
