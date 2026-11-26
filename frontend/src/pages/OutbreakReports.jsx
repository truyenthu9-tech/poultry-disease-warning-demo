import { useCallback, useEffect, useState } from 'react'
import farmService from '../services/farmService'
import outbreakReportService from '../services/outbreakReportService'
import { formatDate } from '../utils/labels'

function localDateTimeNow() {
  const now = new Date()
  now.setMinutes(now.getMinutes() - now.getTimezoneOffset())
  return now.toISOString().slice(0, 16)
}

export default function OutbreakReports({ user, canReview = false }) {
  const [records, setRecords] = useState([])
  const [farms, setFarms] = useState([])
  const [farmLoading, setFarmLoading] = useState(true)
  const [form, setForm] = useState({ farm_id: '', onset_date: localDateTimeNow(), cases_count: 1 })
  const [reviewNotes, setReviewNotes] = useState({})
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [busyId, setBusyId] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const load = useCallback(async (showLoading = true) => {
    if (showLoading) setLoading(true)
    setError('')
    try { setRecords(canReview ? await outbreakReportService.pending() : await outbreakReportService.mine()) }
    catch (err) { setError(err.message) }
    finally { if (showLoading) setLoading(false) }
  }, [canReview])

  useEffect(() => { load() }, [load])
  useEffect(() => {
    if (canReview) return
    farmService.mine()
      .then((items) => setFarms(items.filter((farm) => farm.is_active !== false && farm.location?.latitude != null && farm.location?.longitude != null)))
      .catch((err) => setError(err.message))
      .finally(() => setFarmLoading(false))
  }, [canReview])

  const set = (key) => (event) => setForm((current) => ({ ...current, [key]: event.target.value }))
  const submit = async (event) => {
    event.preventDefault()
    setSaving(true); setError(''); setNotice('')
    try {
      await outbreakReportService.submit({ farm_id: form.farm_id, onset_date: new Date(form.onset_date).toISOString(), cases_count: Number(form.cases_count) })
      setForm({ farm_id: '', onset_date: localDateTimeNow(), cases_count: 1 })
      setNotice('Đã gửi báo cáo riêng đến cán bộ thú y. Báo cáo chỉ xuất hiện trên bản đồ sau khi được xác nhận.')
      await load(false)
    } catch (err) { setError(err.message) }
    finally { setSaving(false) }
  }

  const approve = async (record) => {
    setBusyId(record.id); setError(''); setNotice('')
    try {
      await outbreakReportService.approve(record.id)
      setRecords((current) => current.filter((item) => item.id !== record.id))
      setNotice(`Đã xác nhận báo cáo tại ${[record.hamlet, record.commune, record.province].filter(Boolean).join(', ')}; ổ dịch đã được tạo.`)
    } catch (err) { setError(err.message); await load(false) }
    finally { setBusyId('') }
  }

  const reject = async (record) => {
    const review_note = (reviewNotes[record.id] || '').trim()
    if (!review_note) { setError('Vui lòng ghi lý do yêu cầu bổ sung thông tin.'); return }
    setBusyId(record.id); setError(''); setNotice('')
    try {
      await outbreakReportService.reject(record.id, review_note)
      setRecords((current) => current.filter((item) => item.id !== record.id))
      setNotice('Đã gửi yêu cầu bổ sung cho người báo cáo.')
    } catch (err) { setError(err.message); await load(false) }
    finally { setBusyId('') }
  }

  const ownerView = (
    <>
      <h1>Báo cáo dịch bệnh</h1>
      <p className="map-hint delivery-note">Chọn một trang trại thuộc tài khoản của bạn. Địa chỉ và vị trí được lấy từ hồ sơ trại; bạn chỉ cần nhập số con nhiễm và thời điểm phát hiện.</p>
      {farmLoading ? <p className="loading-message">Đang tải danh sách trang trại…</p> : farms.length === 0 ? (
        <div className="card"><h2>Không có trang trại để báo cáo</h2><p>Tài khoản của bạn hiện chưa có trang trại đang hoạt động được liên kết. Vui lòng liên hệ cán bộ thú y để đăng ký hoặc liên kết trang trại với tài khoản.</p></div>
      ) : (
        <div className="card"><form onSubmit={submit}>
          <h2>Thông tin báo cáo</h2>
          <div className="grid two">
            <div className="field"><label htmlFor="report-farm">Trang trại có dịch bệnh</label><select id="report-farm" value={form.farm_id} onChange={set('farm_id')} required><option value="">Chọn trang trại</option>{farms.map((farm) => <option key={farm.id} value={farm.id}>{farm.name} — {[farm.hamlet, farm.commune, farm.province].filter(Boolean).join(', ')}</option>)}</select></div>
            <div className="field"><label htmlFor="report-onset">Thời gian phát hiện</label><input id="report-onset" type="datetime-local" value={form.onset_date} onChange={set('onset_date')} required /></div>
            <div className="field"><label htmlFor="report-cases">Số gia cầm nhiễm bệnh</label><input id="report-cases" type="number" min="1" step="1" value={form.cases_count} onChange={set('cases_count')} required /></div>
          </div>
          <button className="btn" type="submit" disabled={saving}>{saving ? 'Đang gửi báo cáo…' : 'Gửi cán bộ thú y xác nhận'}</button>
        </form></div>
      )}
      <h2>Báo cáo của tôi</h2>
      {loading && <p className="loading-message">Đang tải báo cáo…</p>}
      {!loading && records.length === 0 && <p>Bạn chưa gửi báo cáo dịch bệnh nào.</p>}
      {records.map((record) => <article className="card" key={record.id} style={{ marginBottom: 12 }}>
        <strong>{record.virus_type} · {record.cases_count.toLocaleString('vi-VN')} con nhiễm</strong>
        <p>{[record.address, record.hamlet, record.commune, record.province].filter(Boolean).join(', ')} · phát hiện {formatDate(record.onset_date)}</p>
        <p className="map-hint">Gửi lúc {formatDate(record.created_at)}</p>
      </article>)}
    </>
  )

  const staffView = (
    <>
      <h1>Báo cáo dịch bệnh chờ xác nhận</h1><p className="map-hint">Ổ dịch chỉ được đưa lên bản đồ và dùng cho cảnh báo sau khi cán bộ thú y xác nhận.</p>
      {loading && <p className="loading-message">Đang tải báo cáo…</p>}
      {!loading && records.length === 0 && <div className="card"><p>Hiện không có báo cáo nào đang chờ xác nhận.</p></div>}
      {records.map((record) => <article className="card" key={record.id} style={{ marginBottom: 16 }}>
        <h2 style={{ marginTop: 0 }}>{record.virus_type} · {record.cases_count.toLocaleString('vi-VN')} con nhiễm</h2>
        <div className="grid two"><div><p><strong>Người báo cáo:</strong> {record.reporter_name}</p><p><strong>Điện thoại:</strong> {record.phone}</p><p><strong>Địa chỉ:</strong> {[record.address, record.hamlet, record.commune, record.district, record.province].filter(Boolean).join(', ')}</p><p><strong>Tọa độ:</strong> {record.location.latitude}, {record.location.longitude}</p></div><div><p><strong>Phát hiện:</strong> {formatDate(record.onset_date)}</p><p><strong>Gửi lúc:</strong> {formatDate(record.created_at)}</p></div></div>
        <label htmlFor={`report-review-${record.id}`}>Lý do yêu cầu bổ sung (nếu từ chối)</label><textarea id={`report-review-${record.id}`} value={reviewNotes[record.id] || ''} onChange={(event) => setReviewNotes((current) => ({ ...current, [record.id]: event.target.value }))} placeholder="Ghi rõ thông tin cần người gửi bổ sung" maxLength={2000} />
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 12 }}><button className="btn" type="button" disabled={Boolean(busyId)} onClick={() => approve(record)}>{busyId === record.id ? 'Đang xử lý…' : 'Xác nhận và tạo ổ dịch'}</button><button className="btn secondary" type="button" disabled={Boolean(busyId)} onClick={() => reject(record)}>Yêu cầu bổ sung</button></div>
      </article>)}
    </>
  )

  return <div className="page">{error && <div className="alert error" role="alert">{error}</div>}{notice && <div className="alert success" role="status">{notice}</div>}{canReview ? staffView : ownerView}</div>
}
