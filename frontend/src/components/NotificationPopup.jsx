import { useEffect, useRef, useState } from 'react'
import Icon from './Icon'
import notificationService from '../services/notificationService'
import './NotificationPopup.css'

export default function NotificationPopup({ user, onNavigate }) {
  const [unread, setUnread] = useState([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const dialog = useRef(null)
  const readButton = useRef(null)

  useEffect(() => {
    let active = true
    setLoading(true)
    notificationService.unread()
      .then((items) => {
        if (!active) return
        setUnread([...items].sort((a, b) => Number(b.category === 'disease_alert') - Number(a.category === 'disease_alert') || new Date(b.created_at) - new Date(a.created_at)))
      })
      .catch((err) => { if (active) setError(err.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [user?.id])

  useEffect(() => { if (unread.length) readButton.current?.focus() }, [unread.length])

  const current = unread[0]
  if (loading || !current) return null
  const isDiseaseAlert = current.category === 'disease_alert'

  const markRead = async (open) => {
    setBusy(true); setError('')
    try {
      await notificationService.markRead(current.id)
      if (open) {
        setUnread([])
        onNavigate('alerts')
      } else {
        setUnread((items) => items.filter((item) => item.id !== current.id))
      }
    } catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }

  return (
    <div className="notification-overlay" role="presentation">
      <section
        ref={dialog}
        className={`notification-dialog ${isDiseaseAlert ? 'notification-dialog--urgent' : ''}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby="notification-title"
        aria-describedby="notification-body"
        onKeyDown={(event) => {
          if (event.key !== 'Tab') return
          const controls = dialog.current?.querySelectorAll('button:not(:disabled)')
          if (!controls?.length) return
          if (event.shiftKey && document.activeElement === controls[0]) { event.preventDefault(); controls[controls.length - 1].focus() }
          else if (!event.shiftKey && document.activeElement === controls[controls.length - 1]) { event.preventDefault(); controls[0].focus() }
        }}
      >
        <div className="notification-dialog-top"><span className="notification-dialog-icon"><Icon name={isDiseaseAlert ? 'warning' : 'bell'} size={22} /></span><span className={`notification-count ${isDiseaseAlert ? 'notification-count--urgent' : ''}`}>{unread.length} CHƯA ĐỌC</span></div>
        <p className={`notification-eyebrow ${isDiseaseAlert ? 'notification-eyebrow--urgent' : ''}`}>{isDiseaseAlert ? 'CẢNH BÁO DỊCH BỆNH' : 'THÔNG BÁO MỚI'}</p>
        <h2 id="notification-title">{current.title}</h2>
        <p id="notification-body" className="notification-message">{current.body}</p>
        <p className="notification-time">{new Date(current.created_at).toLocaleString('vi-VN')}</p>
        {error && <p className="notification-error" role="alert">{error}</p>}
        <div className="notification-actions">
          <button ref={readButton} type="button" className="notification-open" disabled={busy} onClick={() => markRead(true)}>Vào đọc <Icon name="arrow" size={16} /></button>
          <button type="button" className="notification-dismiss" disabled={busy} onClick={() => markRead(false)}>Đã đọc</button>
        </div>
        <p className="notification-hint">Bạn có thể xem lại các thông báo trong mục Thông báo.</p>
      </section>
    </div>
  )
}
