import { useEffect, useState } from 'react'
import MapView from '../components/MapView'
import AddressFields from '../components/AddressFields'
import AddressLookupField from '../components/AddressLookupField'
import useAdministrativeLocation from '../components/useAdministrativeLocation'
import farmService from '../services/farmService'
import farmRegistrationService from '../services/farmRegistrationService'
import { poultryLabel } from '../utils/labels'

const emptyForm = { name: '', owner_name: '', phone: '', email: '', owner_user_email: '', address: '', province: '', district: '', commune: '', hamlet: '', poultry_type: 'chicken', capacity: 0, latitude: '', longitude: '' }
const setFarmForm = (farm) => ({ ...emptyForm, ...farm, latitude: String(farm.location?.latitude ?? ''), longitude: String(farm.location?.longitude ?? ''), owner_user_email: '' })

export default function Farms({ canWrite = false, user }) {
  const [farms, setFarms] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [showForm, setShowForm] = useState(false)
  const [editingFarm, setEditingFarm] = useState(null)
  const [form, setForm] = useState(emptyForm)
  const location = useAdministrativeLocation(form, setForm, showForm)
  const [saving, setSaving] = useState(false)

  const load = () => {
    setLoading(true)
    return (canWrite ? farmService.all() : farmService.mine())
      .then(setFarms)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false))
  }
  useEffect(() => { load() }, [canWrite])

  const set = (key) => (event) => setForm((current) => ({ ...current, [key]: event.target.value }))
  const openCreate = () => { setEditingFarm(null); setForm({ ...emptyForm, owner_name: user?.full_name || '', email: user?.email || '' }); setShowForm(true) }
  const openEdit = (farm) => { setEditingFarm(farm); setForm(setFarmForm(farm)); setShowForm(true) }

  const payload = () => ({
    farm_name: form.name.trim(), owner_name: form.owner_name.trim(), phone: form.phone.trim(),
    email: form.email?.trim() || null, address: form.address?.trim() || null,
    province: form.province, district: form.district?.trim() || null, commune: form.commune || null,
    hamlet: form.hamlet?.trim() || null, poultry_type: form.poultry_type,
    capacity: Number(form.capacity) || 0,
    location: { latitude: Number(form.latitude), longitude: Number(form.longitude) },
  })

  const handleSubmit = async (event) => {
    event.preventDefault()
    const locationError = location.validate()
    if (locationError) { setError(locationError); return }
    setSaving(true)
    setError('')
    try {
      if (canWrite) {
        const { farm_name, ...farmData } = payload()
        const directPayload = { name: farm_name, ...farmData }
        if (editingFarm) await farmService.update(editingFarm.id, directPayload)
        else await farmService.create({ ...directPayload, owner_user_email: form.owner_user_email.trim() || null })
      } else if (editingFarm) {
        await farmRegistrationService.change(editingFarm.id, { operation: 'update', data: payload() })
      } else {
        await farmRegistrationService.submit(payload())
      }
      setForm(emptyForm); setEditingFarm(null); setShowForm(false); await load()
    } catch (err) { setError(err.message) }
    finally { setSaving(false) }
  }

  const remove = async (farm) => {
    const prompt = canWrite
      ? `Xóa trang trại “${farm.name}” ngay?`
      : `Gửi yêu cầu xóa trang trại “${farm.name}” để cán bộ thú y hoặc admin xét duyệt?`
    if (!window.confirm(prompt)) return
    setError('')
    try {
      if (canWrite) await farmService.remove(farm.id)
      else await farmRegistrationService.change(farm.id, { operation: 'delete' })
      await load()
    } catch (err) { setError(err.message) }
  }

  return (
    <div className="page">
      <h1>Quản lý trang trại</h1>
      {!canWrite && <p className="map-hint">Danh sách chỉ gồm các trang trại được liên kết với tài khoản của bạn. Thêm, sửa hoặc xóa cần cán bộ thú y/admin duyệt.</p>}
      <div className="card" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 16, marginBottom: 20 }}>
        <div><div className="map-hint">{canWrite ? 'Tổng số trang trại trong hệ thống' : 'Tổng số trang trại của bạn'}</div><strong style={{ fontSize: 28 }}>{loading ? '—' : farms.length}</strong></div>
        <button className="btn" type="button" onClick={() => showForm ? (setShowForm(false), setEditingFarm(null)) : openCreate()}>{showForm ? 'Đóng biểu mẫu' : 'Thêm trang trại'}</button>
      </div>

      {showForm && <div className="card" style={{ marginBottom: 20 }}><form onSubmit={handleSubmit}>
        <h2>{editingFarm ? 'Gửi yêu cầu cập nhật trang trại' : 'Đăng ký trang trại mới'}</h2>
        <div className="grid two">
          <div className="field"><label htmlFor="farm-name">Tên trang trại</label><input id="farm-name" value={form.name} onChange={set('name')} maxLength="255" required /></div>
          <div className="field"><label htmlFor="farm-owner">Chủ trại</label><input id="farm-owner" value={form.owner_name} onChange={set('owner_name')} maxLength="255" required /></div>
          <div className="field"><label htmlFor="farm-phone">Số điện thoại</label><input id="farm-phone" type="tel" value={form.phone} onChange={set('phone')} placeholder="0912345678" pattern="(0|\+84)\d{9}" title="Bắt đầu bằng 0 hoặc +84, theo sau là 9 chữ số" required /></div>
          <div className="field"><label htmlFor="farm-poultry">Loại gia cầm</label><select id="farm-poultry" value={form.poultry_type} onChange={set('poultry_type')}>{Object.entries(poultryLabel).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></div>
          <AddressFields value={form} knownAddresses={farms.map(({ province, district, commune, hamlet }) => ({ province, district, commune, hamlet }))} idPrefix="farm" onChange={(address) => setForm((current) => ({ ...current, ...address }))} />
          <AddressLookupField id="farm-address" value={form.address} onChange={set('address')} geocoding={location.geocoding} />
          <div className="field"><label htmlFor="farm-capacity">Quy mô (con)</label><input id="farm-capacity" type="number" min="0" value={form.capacity} onChange={set('capacity')} /></div>
          <div className="field"><label htmlFor="farm-email">Email liên hệ</label><input id="farm-email" type="email" value={form.email || ''} onChange={set('email')} /></div>
          {canWrite && <div className="field"><label htmlFor="farm-account-email">Email tài khoản chủ trại</label><input id="farm-account-email" type="email" value={form.owner_user_email} onChange={set('owner_user_email')} placeholder="tài khoản đã đăng ký" /></div>}
          <div className="field"><label htmlFor="farm-latitude">Vĩ độ</label><input id="farm-latitude" type="number" step="any" min="-90" max="90" value={form.latitude} onChange={location.setCoordinate('latitude')} required /></div>
          <div className="field"><label htmlFor="farm-longitude">Kinh độ</label><input id="farm-longitude" type="number" step="any" min="-180" max="180" value={form.longitude} onChange={location.setCoordinate('longitude')} required /></div>
        </div>
        <p className="map-hint">Bấm lên bản đồ để chọn vị trí; tọa độ sẽ tự điền.</p>
        {location.status && <p className="map-hint" role="status">{location.status}{location.retry && <button type="button" className="btn secondary" onClick={location.retry}>Thử lại</button>}</p>}
        <div className="picker"><MapView height={320} farms={farms} picked={location.picked} boundary={location.boundary} onPick={location.onPick} focus={location.focus} /></div>
        <button className="btn" type="submit" disabled={saving} style={{ marginTop: 12 }}>{saving ? 'Đang gửi…' : canWrite ? (editingFarm ? 'Lưu thay đổi' : 'Tạo trang trại') : (editingFarm ? 'Gửi yêu cầu cập nhật' : 'Gửi yêu cầu đăng ký')}</button>
      </form></div>}

      {error && <div className="alert error" role="alert">{error}</div>}
      {loading && <p className="loading-message">Đang tải trang trại…</p>}
      {!loading && !error && farms.length === 0 && <div className="card"><p>{canWrite ? 'Chưa có trang trại nào.' : 'Tài khoản của bạn chưa có trang trại nào được duyệt và liên kết.'}</p></div>}
      {!loading && farms.length > 0 && <div style={{ overflowX: 'auto' }}><table>
        <thead><tr><th>Tên</th><th>Chủ trại</th><th>Tỉnh</th><th>Huyện cũ</th><th>Xã</th><th>Thôn</th><th>Loại</th><th>Quy mô</th><th>Điện thoại</th><th>Email</th><th>Trạng thái</th><th>Thao tác</th></tr></thead>
        <tbody>{farms.map((farm) => <tr key={farm.id}>
          <td>{farm.name}</td><td>{farm.owner_name ?? '—'}</td><td>{farm.province}</td><td>{farm.district || '—'}</td><td>{farm.commune || '—'}</td><td>{farm.hamlet || '—'}</td><td>{poultryLabel[farm.poultry_type] || farm.poultry_type}</td><td>{farm.capacity}</td><td>{farm.phone ?? '—'}</td><td>{farm.email ?? '—'}</td><td>{farm.is_active ? 'Hoạt động' : 'Ngừng'}</td>
          <td><div style={{ display: 'flex', gap: 8 }}><button className="btn secondary" type="button" onClick={() => openEdit(farm)}>Sửa</button><button className="btn danger" type="button" onClick={() => remove(farm)}>Xóa</button></div></td>
        </tr>)}</tbody>
      </table></div>}
    </div>
  )
}
