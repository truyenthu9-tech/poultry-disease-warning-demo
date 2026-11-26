import Icon from '../components/Icon'
import './LandingPage.css'

const features = [
  { icon: 'farm', number: '01', title: 'Quản lý trang trại', text: 'Tập trung thông tin cơ sở chăn nuôi và vị trí trên một hệ thống thống nhất.' },
  { icon: 'outbreak', number: '02', title: 'Giám sát dịch bệnh', text: 'Theo dõi các ổ dịch đã xác nhận và cập nhật trạng thái xử lý.' },
  { icon: 'map', number: '03', title: 'Bản đồ dịch tễ', text: 'Quan sát ổ dịch, trang trại và phạm vi ảnh hưởng trực quan theo khu vực.' },
  { icon: 'warning', number: '04', title: 'Cảnh báo nguy cơ', text: 'Nhận diện trang trại nằm trong vùng ảnh hưởng để chủ động ứng phó.' },
]

function BrandMark() {
  return <span className="landing-brand-mark"><Icon name="bird" size={23} /></span>
}

export default function LandingPage({ onNavigate }) {
  return (
    <div className="landing-page">
      <header className="landing-header">
        <a className="landing-brand" href="#home" aria-label="Poultry Disease Warning, về đầu trang">
          <BrandMark /><span>Poultry Disease <b>Warning</b></span>
        </a>
        <nav className="landing-nav" aria-label="Điều hướng trang chủ">
          <a href="#home">Trang chủ</a><a href="#about">Giới thiệu</a><a href="#features">Tính năng</a><a href="#contact">Liên hệ</a>
        </nav>
        <button className="landing-login" type="button" onClick={() => onNavigate('login')}>Đăng nhập <Icon name="arrow" size={16} /></button>
      </header>

      <main>
        <section className="landing-hero" id="home">
          <div className="hero-copy">
            <div className="hero-eyebrow"><span className="eyebrow-dot" /> GIÁM SÁT DỊCH BỆNH GIA CẦM</div>
            <h1>Phát hiện sớm nguy cơ<span className="hero-period">.</span><br /><em>Bảo vệ tương lai</em><br />ngành chăn nuôi.</h1>
            <p>Nền tảng hỗ trợ giám sát dịch bệnh gia cầm, quản lý trang trại và theo dõi nguy cơ lây lan thông qua dữ liệu và bản đồ trực quan.</p>
            <div className="hero-actions">
              <a className="hero-primary" href="#features">Khám phá hệ thống <span>↓</span></a>
              <button className="hero-secondary" type="button" onClick={() => onNavigate('login')}>Đăng nhập ngay <Icon name="arrow" size={17} /></button>
            </div>
            <div className="hero-note"><Icon name="shield" size={17} /> Hỗ trợ phối hợp giữa cơ quan thú y và trang trại</div>
          </div>

          <div className="hero-art" aria-label="Minh họa bản đồ theo dõi nguy cơ dịch bệnh" role="img">
            <div className="art-topline"><span><i /> BẢN ĐỒ GIÁM SÁT</span><span className="live-tag">TRỰC QUAN</span></div>
            <div className="map-art">
              <svg className="map-lines" viewBox="0 0 620 430" preserveAspectRatio="none" aria-hidden="true">
                <path d="M-20 58 120 100l85-50 82 66 96-25 89 55 160-47M-12 181l112-24 66 61 103-25 54 69 112-26 89 53 113-33M-10 314l113-25 44 65 101-18 90 51 86-51 103 25 108-51M133-20l-14 130 44 76-20 106 47 154M293-15l-6 126 67 100-20 99 43 133M458-25l-12 157 32 85-19 112 56 121" />
                <path className="river" d="M-22 236c91-64 126-6 196-42s117-86 186-52 105 91 159 56 84-72 130-46" />
                <path className="boundary" d="M73 26 201 43l35 83 119 17 62 95-27 99-100 49-127-20-71-91-40-115z" />
              </svg>
              <div className="map-label label-north">KHU VỰC GIÁM SÁT</div>
              <div className="map-label label-south">DỮ LIỆU THEO VỊ TRÍ</div>
              <span className="map-pin pin-one"><i /><b>Ổ dịch</b></span><span className="map-pin pin-two"><i /><b>Trang trại</b></span>
              <span className="map-pin pin-three"><i /><b>Nguy cơ</b></span><span className="map-pin pin-four"><i /></span>
              <div className="map-legend"><span><i className="legend-red" />Ổ dịch</span><span><i className="legend-green" />Trang trại</span></div>
            </div>
            <div className="risk-card"><span className="risk-icon"><Icon name="warning" size={18} /></span><div><b>Theo dõi nguy cơ</b><small>Phạm vi ảnh hưởng trên bản đồ</small></div><span className="risk-arrow">↗</span></div>
            <div className="art-caption">DỮ LIỆU RÕ RÀNG · ỨNG PHÓ CHỦ ĐỘNG</div>
          </div>
          <div className="hero-index"><span>01</span><i /> GIÁM SÁT · PHÒNG NGỪA · BẢO VỆ</div>
        </section>

        <section className="landing-intro" id="about">
          <div className="intro-kicker">VỀ HỆ THỐNG <span>—</span></div>
          <div className="intro-content"><h2>Kết nối dữ liệu.<br /><em>Chủ động bảo vệ.</em></h2><p>Poultry Disease Warning giúp các bên cùng theo dõi tình hình dịch bệnh gia cầm. Từ thông tin trang trại đến ổ dịch đã xác nhận, dữ liệu được thể hiện trên bản đồ để hỗ trợ đánh giá nguy cơ và phối hợp xử lý.</p></div>
          <div className="intro-foot"><span><Icon name="shield" size={17} /> Theo dõi có căn cứ</span><span>HỖ TRỢ RA QUYẾT ĐỊNH TẠI ĐỊA PHƯƠNG</span></div>
        </section>

        <section className="landing-features" id="features">
          <div className="features-heading"><div><div className="intro-kicker">CÔNG CỤ TRỌNG TÂM <span>—</span></div><h2>Một góc nhìn rõ ràng<br />cho mỗi quyết định.</h2></div><p>Các chức năng thiết yếu để theo dõi, nhận biết và phản hồi trước nguy cơ dịch bệnh.</p></div>
          <div className="feature-grid">{features.map((feature) => <article className="feature-card" key={feature.number}><div className="feature-card-top"><span className="feature-icon"><Icon name={feature.icon} size={22} /></span><span>{feature.number}</span></div><h3>{feature.title}</h3><p>{feature.text}</p><div className="feature-rule" /></article>)}</div>
        </section>

        <section className="landing-cta" id="contact">
          <div className="cta-ornament" aria-hidden="true"><span /><span /><span /></div>
          <div className="cta-copy"><div className="intro-kicker">CÙNG CHỦ ĐỘNG TỪ HÔM NAY</div><h2>Chủ động giám sát hôm nay —<br /><em>bảo vệ đàn gia cầm ngày mai.</em></h2></div>
          <button className="cta-button" type="button" onClick={() => onNavigate('login')}>Truy cập hệ thống <Icon name="arrow" size={17} /></button>
        </section>
      </main>

      <footer className="landing-footer"><a className="landing-brand" href="#home"><BrandMark /><span>Poultry Disease <b>Warning</b></span></a><span>© 2026 Poultry Disease Warning. Hệ thống giám sát dịch bệnh gia cầm.</span><a href="#home">Về đầu trang ↑</a></footer>
    </div>
  )
}
