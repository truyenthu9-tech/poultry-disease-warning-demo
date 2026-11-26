import { useEffect, useState } from 'react'
import alertService from '../services/alertService'
import notificationService from '../services/notificationService'
import AlertCard from '../components/AlertCard'
import './Alerts.css'

const targetPath = { farm_registration: 'farm-requests', outbreak_report: 'outbreak-reports' }

export default function Alerts({ canWrite = false, onNav }) {
  const [alerts, setAlerts] = useState([])
  const [notifications, setNotifications] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const urgentNotifications = notifications.filter((item) => item.category === 'disease_alert')
  const regularNotifications = notifications.filter((item) => item.category !== 'disease_alert')
  const alertIdsInInbox = new Set(notifications.filter((item) => item.related_type === 'alert').map((item) => item.related_id))
  const unlistedAlerts = alerts.filter((alert) => !alertIdsInInbox.has(alert.id))

  const load = async () => {
    setError('')
    setLoading(true)
    try {
      const [alertItems, notificationItems] = await Promise.all([alertService.all(), notificationService.all()])
      setAlerts(alertItems)
      setNotifications(notificationItems)
    } catch (err) { setError(err.message) }
    finally { setLoading(false) }
  }

  useEffect(() => { load() }, [])

  const acknowledge = async (id) => {
    try {
      const updated = await alertService.acknowledge(id)
      setAlerts((list) => list.map((item) => item.id === id ? updated : item))
      return updated
    } catch (err) { setError(err.message); return null }
  }

  const markRead = async (item) => {
    try {
      const updated = await notificationService.markRead(item.id)
      setNotifications((items) => items.map((notification) => notification.id === item.id ? updated : notification))
    } catch (err) { setError(err.message) }
  }

  const acknowledgeNotification = async (item) => {
    const alert = alerts.find((record) => record.id === item.related_id)
    if (alert && alert.status !== 'acknowledged') {
      const updated = await acknowledge(alert.id)
      if (!updated) return
    }
    await markRead(item)
  }

  return (
    <div className="page">
      <h1>Thông báo</h1>
      {!canWrite && <p className="map-hint">Bạn chỉ thấy thông báo và cảnh báo được gửi đến tài khoản của mình.</p>}
      {loading && <p className="loading-message">Đang tải thông báo…</p>}
      {error && <div className="alert error" role="alert">{error}</div>}

      <section aria-labelledby="inbox-title">
        <h2 id="inbox-title">Thông báo</h2>
        {!loading && notifications.length === 0 && <p>Chưa có thông báo mới.</p>}
        {urgentNotifications.length > 0 && <section className="urgent-notifications" aria-labelledby="urgent-notifications-title">
          <h3 id="urgent-notifications-title"><span aria-hidden="true">!</span> CẢNH BÁO DỊCH BỆNH TRONG BÁN KÍNH</h3>
          <p className="urgent-notifications-intro">Các cảnh báo này được gửi khi ổ dịch nằm trong phạm vi theo dõi của trang trại.</p>
          <div className="grid two">
            {urgentNotifications.map((item) => <article className="urgent-notification-card" key={item.id}>
              <div className="urgent-notification-card__heading"><strong>{item.title}</strong><span>{item.is_read ? 'Đã đọc' : 'Chưa đọc'}</span></div>
              <p>{item.body}</p><time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString('vi-VN')}</time>
              <div className="urgent-notification-card__actions">
                {!item.is_read && <button type="button" onClick={() => markRead(item)}>Đánh dấu đã đọc</button>}
                {alerts.some((alert) => alert.id === item.related_id && alert.status !== 'acknowledged') && <button type="button" onClick={() => acknowledgeNotification(item)}>Xác nhận đã biết</button>}
                {targetPath[item.related_type] && <button type="button" onClick={() => onNav?.(targetPath[item.related_type])}>Mở nội dung</button>}
              </div>
            </article>)}
          </div>
        </section>}
        {regularNotifications.length > 0 && <h3 className="regular-notifications-title">Thông báo thường</h3>}
        <div className="grid two">
          {regularNotifications.map((item) => <article className="card" key={item.id} style={{ borderColor: item.is_read ? undefined : '#9dbd9e' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
              <strong>{item.title}</strong>
              <span className="map-hint">{item.is_read ? 'Đã đọc' : 'Chưa đọc'}</span>
            </div>
            <p>{item.body}</p>
            <p className="map-hint">{new Date(item.created_at).toLocaleString('vi-VN')}</p>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {!item.is_read && <button className="btn secondary" type="button" onClick={() => markRead(item)}>Đánh dấu đã đọc</button>}
              {alerts.some((alert) => alert.id === item.related_id && alert.status !== 'acknowledged') && <button className="btn secondary" type="button" onClick={() => acknowledgeNotification(item)}>Xác nhận đã biết</button>}
              {targetPath[item.related_type] && <button className="btn" type="button" onClick={() => onNav?.(targetPath[item.related_type])}>Mở nội dung</button>}
            </div>
          </article>)}
        </div>
      </section>

      <section aria-labelledby="disease-alerts-title" style={{ marginTop: 28 }}>
        <h2 id="disease-alerts-title">Cảnh báo dịch bệnh</h2>
        {!loading && unlistedAlerts.length === 0 && <p>Chưa có cảnh báo dịch bệnh khác.</p>}
        <div className="grid three">
          {unlistedAlerts.map((alert) => <AlertCard key={alert.id} alert={alert} actionLabel={alert.status === 'acknowledged' ? undefined : 'Xác nhận đã biết'} onAction={alert.status === 'acknowledged' ? undefined : () => acknowledge(alert.id)} />)}
        </div>
      </section>
    </div>
  )
}
