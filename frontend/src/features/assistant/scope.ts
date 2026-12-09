import type { Session } from '../../api/client'
import { plural } from '../../lib/format'

export function scopeLabel(session: Session): string {
  return session.scope.type === 'all' ? 'All meetings' : plural(session.scope.meeting_ids.length, 'meeting')
}
