import { Link } from 'react-router-dom'
import { EmptyState } from './States'

export function NotFound() {
  return (
    <EmptyState title="Page not found">
      <Link className="text-accent" to="/">
        Back to meetings
      </Link>
    </EmptyState>
  )
}
