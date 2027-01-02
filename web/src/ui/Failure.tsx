import { Component, type ReactNode } from 'react'

/** Catches every error while React draws the page, so that the visitor never sees an empty one. */
export class Failure extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div className="status" role="alert">
        <p>The page stopped because of an error</p>
        <button className="text-button" onClick={() => location.reload()}>
          Load the page again
        </button>
      </div>
    )
  }
}
