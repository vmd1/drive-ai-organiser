import { createHash, randomBytes } from 'node:crypto'
import { createServer } from 'node:http'

const SCOPE = 'https://www.googleapis.com/auth/drive'
const TOKEN_URL = 'https://oauth2.googleapis.com/token'

export interface OAuthClient {
  client_id: string
  client_secret: string
}

export interface Tokens {
  access_token: string
  refresh_token: string
  expires_at: number
}

export function parseCredentials(json: string): OAuthClient {
  const data = JSON.parse(json)
  const client = data.installed
  if (!client?.client_id || !client?.client_secret) {
    throw new Error('That is not a "Desktop app" OAuth client file. Create one in Google Cloud Console and download its JSON.')
  }
  return { client_id: client.client_id, client_secret: client.client_secret }
}

async function tokenRequest(params: Record<string, string>) {
  const res = await fetch(TOKEN_URL, { method: 'POST', body: new URLSearchParams(params) })
  const data = await res.json() as { access_token?: string; refresh_token?: string; expires_in?: number; error?: string }
  if (!res.ok || !data.access_token) throw new Error(`Google sign-in failed: ${data.error ?? res.status}. Try connecting again.`)
  return data
}

/** OAuth for desktop apps: system browser, loopback redirect, PKCE. */
export async function signIn(client: OAuthClient, openBrowser: (url: string) => void): Promise<Tokens> {
  const verifier = randomBytes(32).toString('base64url')
  const state = randomBytes(16).toString('base64url')
  const server = createServer()
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve))
  const redirect = `http://127.0.0.1:${(server.address() as { port: number }).port}`
  try {
    const code = await new Promise<string>((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('Sign-in timed out')), 5 * 60_000)
      server.on('request', (req, res) => {
        const url = new URL(req.url ?? '/', redirect)
        if (url.searchParams.get('state') !== state) {
          res.writeHead(404).end()
          return
        }
        clearTimeout(timer)
        const got = url.searchParams.get('code')
        res.writeHead(200, { 'Content-Type': 'text/plain' })
        res.end(got ? 'Signed in. You can close this tab.' : 'Sign-in was cancelled.')
        if (got) resolve(got)
        else reject(new Error('Sign-in was cancelled'))
      })
      openBrowser(`https://accounts.google.com/o/oauth2/v2/auth?${new URLSearchParams({
        client_id: client.client_id,
        redirect_uri: redirect,
        response_type: 'code',
        scope: SCOPE,
        access_type: 'offline',
        prompt: 'consent',
        state,
        code_challenge: createHash('sha256').update(verifier).digest('base64url'),
        code_challenge_method: 'S256',
      })}`)
    })
    const data = await tokenRequest({ ...client, code, code_verifier: verifier, redirect_uri: redirect, grant_type: 'authorization_code' })
    if (!data.refresh_token) throw new Error('Google did not return a refresh token. Try connecting again.')
    return { access_token: data.access_token!, refresh_token: data.refresh_token, expires_at: Date.now() + (data.expires_in ?? 3600) * 1000 }
  } finally {
    server.close()
  }
}

export function tokenSource(client: OAuthClient, tokens: Tokens, save: (t: Tokens) => void) {
  let current = tokens
  return async () => {
    if (Date.now() > current.expires_at - 60_000) {
      const data = await tokenRequest({ ...client, refresh_token: current.refresh_token, grant_type: 'refresh_token' })
      current = { ...current, access_token: data.access_token!, expires_at: Date.now() + (data.expires_in ?? 3600) * 1000 }
      save(current)
    }
    return current.access_token
  }
}
