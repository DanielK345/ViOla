import { useRestCall } from './use-call-rest'
import { useLiveKitCall } from './use-livekit-call'
import type { CallController, UseCallOptions } from './use-call-socket'
import { config } from '@/lib/config'

export type { CallController, UseCallOptions } from './use-call-socket'

/** P-160 serves customer turns over `/api/v1/sessions`; raw voice uses LiveKit. */
export function useCall(options: UseCallOptions = {}): CallController {
  if (config.apiMode === 'http') return useLiveKitCall(options)
  return useRestCall(options)
}
