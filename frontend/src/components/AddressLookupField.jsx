export default function AddressLookupField({ id, value, onChange, geocoding }) {
  const { canSearch, search, result } = geocoding
  const found = result?.found
  return (
    <div className="field">
      <label htmlFor={id}>Số nhà, đường / địa chỉ chi tiết</label>
      <input id={id} value={value || ''} onChange={onChange} maxLength={250} />
      <button className="btn secondary" type="button" style={{ marginTop: 8 }}
        disabled={!canSearch || result?.pending} onClick={search}>
        {result?.pending ? 'Đang tìm vị trí…' : 'Tìm vị trí trên bản đồ'}
      </button>
      <p className="map-hint">Khi bấm tìm, địa chỉ được gửi tới <a href="https://www.geoapify.com/">Geoapify</a>.
        {' '}Dữ liệu bản đồ © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>.</p>
      <div role="status">
        {result?.message && <p className="map-hint">{result.message}</p>}
        {found && <>
          <p><strong>{found.match === 'house_number' ? 'Kết quả khớp số nhà' : 'Kết quả gần đúng theo đường hoặc khu dân cư'}</strong> · {found.label}</p>
          <p className="map-hint">Đây là vị trí gần đúng. Vui lòng kiểm tra và điều chỉnh nếu cần.</p>
        </>}
      </div>
    </div>
  )
}
