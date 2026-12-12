import { FOLDER_MIME, PROTECT_MARKER, type DriveItem } from '../types'
import type { DriveProvider, ItemUpdate } from './provider'

const DOC = 'application/vnd.google-apps.document'
const SHEET = 'application/vnd.google-apps.spreadsheet'

type Seed = [id: string, name: string, parent: string, mime: string, text?: string]

const SEED: Seed[] = [
  ['f-stuff', 'stuff', 'root', FOLDER_MIME],
  ['f-school', 'School', 'root', FOLDER_MIME],
  ['f-keys', 'Recovery codes', 'root', FOLDER_MIME],
  ['marker', PROTECT_MARKER, 'f-keys', 'text/plain', ''],
  ['secret', 'codes.txt', 'f-keys', 'text/plain', 'demo'],
  ['d1', 'Untitled document', 'root', DOC, 'Physics coursework: investigating the resistance of a wire. Method, results table and evaluation. Submitted 14 March 2026.'],
  ['d2', 'scan0042.txt', 'root', 'text/plain', 'INVOICE 8841. BrightNet Broadband. Date 2026-09-03. Monthly fibre service. Total due GBP 32.00.'],
  ['d3', 'Copy of final FINAL (2).txt', 'f-stuff', 'text/plain', 'Cover letter applying for a summer software engineering internship at a robotics company.'],
  ['d4', 'Sheet1', 'f-stuff', SHEET, 'Month,Rent,Food,Travel\nSeptember,450,180,60\nOctober,450,165,72\nTotal household budget 2026'],
  ['d5', 'notes.md', 'f-stuff', 'text/markdown', '# Robotics team meeting\n2026-10-12. Agreed to redesign the intake. Sam to order motors.'],
  ['d6', 'IMG_2231.jpg', 'root', 'image/jpeg'],
  ['d7', 'Chemistry revision - moles', 'f-school', DOC, 'Revision notes on moles, molar mass and titration calculations.'],
  ['d8', 'receipt.txt', 'root', 'text/plain', 'Receipt. TechBarn. 2026-11-20. USB-C hub GBP 24.99. Paid by card. Keep for warranty.'],
]

/** An in-memory Drive with made-up files, for trying the app without a Google account. */
export class DemoDrive implements DriveProvider {
  private items = new Map<string, DriveItem>()
  private text = new Map<string, string>()
  private next = 0

  constructor(seed: Seed[] = SEED) {
    for (const [id, name, parentId, mimeType, text] of seed) {
      this.items.set(id, { id, name, mimeType, parentId, modifiedTime: '2026-11-25T10:00:00Z', ownedByMe: true, canEdit: true, size: text?.length })
      if (text !== undefined) this.text.set(id, text)
    }
  }

  async email() { return 'demo' }
  async rootId() { return 'root' }
  async listOwned() { return [...this.items.values()].map((i) => ({ ...i })) }
  async protectedParents() {
    return new Set([...this.items.values()].filter((i) => i.name === PROTECT_MARKER).map((i) => i.parentId!))
  }
  async get(id: string) {
    const item = this.items.get(id)
    return item ? { ...item } : null
  }
  async children(parentId: string) { return (await this.listOwned()).filter((i) => i.parentId === parentId) }
  async createFolder(name: string, parentId: string) {
    const id = `new-${++this.next}`
    this.items.set(id, { id, name, mimeType: FOLDER_MIME, parentId, ownedByMe: true, canEdit: true })
    return id
  }
  async update(id: string, change: ItemUpdate) {
    const item = this.items.get(id)
    if (!item) throw new Error('File no longer exists')
    if (change.name) item.name = change.name
    if (change.parentId) item.parentId = change.parentId
  }
  async trash(id: string) { this.items.delete(id) }
  async download(id: string) { return new TextEncoder().encode(this.text.get(id) ?? '') }
  async exportAs(id: string) { return this.download(id) }
}
