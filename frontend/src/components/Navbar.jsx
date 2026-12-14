import React from 'react';

export default function Navbar({ page, setPage, health, node }) {
  return <header className="app-header">
    <div className="header-row">
      <div className="app-name">BitTorrent-Lite <span>Chia sẻ file P2P</span></div>
      <div className="identity" aria-label="Peer hiện tại">
        <strong>{node?.peer_id || 'Chưa kết nối peer'}</strong>
        <span>Web {window.location.port || (window.location.protocol === 'https:' ? '443' : '80')}</span>
        <span>TCP {node?.port ?? '—'}</span>
      </div>
    </div>
    <div className="nav-row">
      <nav aria-label="Điều hướng">
        {[['home', 'Tệp chia sẻ'], ['downloads', 'Tải xuống'], ['settings', 'Peer & cấu hình']].map(([id, label]) =>
          <button key={id} aria-current={page === id ? 'page' : undefined} className={page === id ? 'tab active' : 'tab'} onClick={() => setPage(id)}>{label}</button>
        )}
      </nav>
      <span className={`tracker-status ${health ? '' : 'offline'}`}>
        {health ? `Tracker đang chạy · ${health.files} tệp · ${health.peers} lượt đăng ký peer` : 'Tracker mất kết nối'}
      </span>
    </div>
  </header>;
}
