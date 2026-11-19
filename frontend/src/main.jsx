import { StrictMode, Component } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'

// ErrorBoundary — показывает текст ошибки вместо серого экрана
class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false, error: null, info: null }
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error }
  }

  componentDidCatch(error, info) {
    console.error('[ErrorBoundary] Uncaught error:', error, info)
    this.setState({ info })
  }

  render() {
    if (this.state.hasError) {
      return (
        <div style={{
          background: '#090d16', color: '#f87171', minHeight: '100vh',
          display: 'flex', flexDirection: 'column', alignItems: 'center',
          justifyContent: 'center', padding: '1.5rem', fontFamily: 'sans-serif'
        }}>
          <div style={{
            background: '#1e293b', borderRadius: '1rem', padding: '1.5rem',
            border: '1px solid #ef4444', maxWidth: '90vw', width: '100%'
          }}>
            <h2 style={{ color: '#fbbf24', marginTop: 0 }}>⚠️ Ошибка приложения</h2>
            <pre style={{
              color: '#fca5a5', fontSize: '0.75rem', whiteSpace: 'pre-wrap',
              wordBreak: 'break-word', background: '#0f172a',
              padding: '0.75rem', borderRadius: '0.5rem', overflow: 'auto'
            }}>
              {this.state.error?.toString()}
              {'\n\n'}
              {this.state.info?.componentStack}
            </pre>
            <button
              onClick={() => window.location.reload()}
              style={{
                marginTop: '1rem', padding: '0.5rem 1.5rem',
                background: '#2563eb', color: '#fff', border: 'none',
                borderRadius: '0.5rem', cursor: 'pointer', fontSize: '0.9rem'
              }}
            >
              🔄 Перезагрузить
            </button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
)

