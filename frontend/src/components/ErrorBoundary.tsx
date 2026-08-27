import { Component, type ErrorInfo, type ReactNode } from 'react'

interface Props {
  children: ReactNode
  /** Shown above the error detail — customize per boundary location, e.g. "This tab hit an error". */
  label: string
}

interface State {
  error: Error | null
}

/**
 * A real bug (a null API response field) once threw during render and, with
 * no boundary anywhere in the app, silently blanked the entire page with no
 * indication of what happened. This wraps risky render trees (admin tabs,
 * which fetch and render server data) so a future bug shows an actual error
 * message instead of a blank screen.
 */
export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(`[ErrorBoundary: ${this.props.label}]`, error, info)
  }

  render() {
    if (this.state.error) {
      return (
        <div className="rounded-md border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <p className="font-medium">{this.props.label}</p>
          <p className="mt-1 text-red-600">{this.state.error.message}</p>
          <button
            onClick={() => this.setState({ error: null })}
            className="mt-3 rounded-md border border-red-300 px-3 py-1 text-xs hover:bg-red-100"
          >
            Try again
          </button>
        </div>
      )
    }
    return this.props.children
  }
}
