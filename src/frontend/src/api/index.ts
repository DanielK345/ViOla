import type { ApiClient } from './contracts'
import { createFakeApiClient } from './fake/fake-client'
import { createHttpApiClient } from './http-client'
import { getSessionToken } from './session-token'
import { config } from '@/lib/config'

let client: ApiClient | null = null

/** Single shared client. HTTP is the default; set `VITE_API_MODE=fake` for the offline prototype. */
export function api(): ApiClient {
  if (!client) {
    client =
      config.apiMode === 'http'
        ? createHttpApiClient({ baseUrl: config.apiBaseUrl, getToken: getSessionToken })
        : createFakeApiClient()
  }
  return client
}

export { ApiError } from './contracts'
export type { ApiClient, CallLogFilter } from './contracts'
