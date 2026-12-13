import { useRestCall } from './use-call-rest'
import type { CallController, UseCallOptions } from './use-call-socket'

export type { CallController, UseCallOptions } from './use-call-socket'

/** P-160 serves customer turns over `/api/v1/sessions`; raw voice uses LiveKit. */
export function useCall(options: UseCallOptions = {}): CallController {
  return useRestCall(options)
}
