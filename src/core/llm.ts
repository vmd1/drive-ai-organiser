export interface Message {
  role: 'system' | 'user' | 'assistant'
  content: string
}

export interface Model {
  chat(messages: Message[], maxTokens: number, signal?: AbortSignal): Promise<string>
}

export const isLocalUrl = (url: string) => ['127.0.0.1', 'localhost', '[::1]'].includes(new URL(url).hostname)

/** Throws unless the address is safe to send files and keys to. */
export function checkUrl(url: string) {
  const { protocol } = new URL(url)
  if (protocol === 'https:' || (protocol === 'http:' && isLocalUrl(url))) return
  throw new Error('Use an https:// address. Plain http:// is only allowed for servers on this computer.')
}

export interface ServerOptions {
  baseUrl: string
  model: string
  apiKey?: string
  /** Extra request fields. Dropped if the server rejects them. */
  extra?: Record<string, unknown>
  wait?: (ms: number) => Promise<void>
}

/** Any OpenAI-compatible endpoint: mlx_lm.server, Ollama, LM Studio, vLLM, or a hosted API. */
export class OpenAiCompatible implements Model {
  private tokenField = 'max_tokens'
  private temperature = true
  private extra: Record<string, unknown>

  constructor(private o: ServerOptions) {
    checkUrl(o.baseUrl)
    this.extra = o.extra ?? {}
  }

  async chat(messages: Message[], maxTokens: number, signal?: AbortSignal): Promise<string> {
    const wait = this.o.wait ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)))
    for (let attempt = 0; ; attempt++) {
      const res = await fetch(`${this.o.baseUrl.replace(/\/$/, '')}/chat/completions`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(this.o.apiKey ? { Authorization: `Bearer ${this.o.apiKey}` } : {}),
        },
        // A redirect could carry file contents somewhere the user did not agree to.
        redirect: 'error',
        signal: AbortSignal.any([AbortSignal.timeout(15 * 60_000), ...(signal ? [signal] : [])]),
        body: JSON.stringify({
          model: this.o.model,
          messages,
          // Hosted reasoning models count their thinking against the limit.
          [this.tokenField]: this.tokenField === 'max_tokens' ? maxTokens : maxTokens + 4000,
          ...(this.temperature ? { temperature: 0.1 } : {}),
          stream: false,
          ...this.extra,
        }),
      })
      if (res.ok) {
        const data = await res.json() as { choices?: { message?: { content?: string } }[] }
        return data.choices?.[0]?.message?.content ?? ''
      }
      const body = (await res.text()).slice(0, 300)
      if (attempt < 5) {
        if (res.status === 429 || res.status >= 500) {
          await wait(2 ** attempt * 1000)
          continue
        }
        // Servers differ in which fields they accept, so adapt and try again.
        if (res.status === 400) {
          if (this.tokenField === 'max_tokens' && body.includes('max_completion_tokens')) {
            this.tokenField = 'max_completion_tokens'
            continue
          }
          if (this.temperature && body.includes('temperature')) {
            this.temperature = false
            continue
          }
          if (Object.keys(this.extra).length) {
            this.extra = {}
            continue
          }
        }
      }
      throw new Error(`Model server ${res.status}: ${body}`)
    }
  }
}

/** The first complete JSON object in a reply, ignoring thinking blocks and code fences. */
export function parseJson(reply: string): Record<string, unknown> | null {
  const text = reply.replace(/<think>[\s\S]*?<\/think>/g, '')
  for (let start = text.indexOf('{'); start !== -1; start = text.indexOf('{', start + 1)) {
    let depth = 0
    let inString = false
    for (let i = start; i < text.length; i++) {
      const c = text[i]
      if (inString) {
        if (c === '\\') i++
        else if (c === '"') inString = false
      } else if (c === '"') inString = true
      else if (c === '{') depth++
      else if (c === '}' && --depth === 0) {
        try {
          return JSON.parse(text.slice(start, i + 1))
        } catch {
          break
        }
      }
    }
  }
  return null
}

export async function askJson(model: Model, messages: Message[], maxTokens: number, signal?: AbortSignal) {
  const first = await model.chat(messages, maxTokens, signal)
  const parsed = parseJson(first)
  if (parsed) return parsed
  const second = await model.chat(
    [...messages, { role: 'assistant', content: first }, { role: 'user', content: 'Reply again with only the JSON object.' }],
    maxTokens,
    signal,
  )
  const retry = parseJson(second)
  if (!retry) throw new Error('The model did not return usable JSON')
  return retry
}
