import React from 'react';
import { sizeLabel } from '../services/api.js';

function InfoTable({ rows }) {
  return <table className="info-table"><tbody>{rows.map(([label, value]) => <tr key={label}><th scope="row">{label}</th><td>{value}</td></tr>)}</tbody></table>;
}

export default function Settings({ node }) {
  const settings = node?.settings;
  const uploader = node?.uploader;
  const rate = value => value === undefined ? '—' : `${sizeLabel(value)}/s`;
  return <>
    <div className="page-heading"><div><h1>Peer & cấu hình</h1><p>Thông số đang chạy của node này. Đổi cấu hình bằng tham số CLI khi khởi động.</p></div></div>
    {!node?.peer_id && <p role="alert" className="notice error">Không đọc được peer. Kiểm tra backend đang chạy.</p>}
    {node?.tracker_error && <p className="notice error" role="alert">Lần announce gần nhất gặp lỗi: {node.tracker_error}</p>}
    <div className="settings-grid">
      <section className="panel"><div className="panel-heading"><h2>Kết nối</h2></div><InfoTable rows={[
        ['Peer ID', node?.peer_id || '—'], ['Tracker', node?.tracker_url || '—'], ['Cổng TCP uploader', node?.port ?? '—'],
        ['Heartbeat', node ? `${node.heartbeat_interval} giây` : '—'], ['Peer timeout', node ? `${node.peer_timeout} giây` : '—'], ['Chunk size', '256 KiB'], ['Hash', 'SHA-256'],
      ]} /></section>
      <section className="panel"><div className="panel-heading"><h2>Worker & hàng đợi</h2></div><InfoTable rows={[
        ['Worker upload', uploader?.workers ?? '—'], ['Kết nối đang phục vụ', uploader?.active ?? '—'], ['Kết nối chờ', uploader ? `${uploader.queued}/${uploader.queue_capacity}` : '—'],
        ['Bị từ chối do queue đầy', uploader?.rejected ?? '—'], ['Worker download', settings?.download_workers ?? '—'], ['Chờ nguồn không tiến triển', settings ? `${settings.retry_timeout} giây` : '—'],
        ['Cách chọn chunk', settings ? settings.strategy === 'sequential' ? 'Thứ tự chunk' : 'Ưu tiên chunk hiếm' : '—'],
      ]} /></section>
    </div>
    <section className="panel throttle-panel"><div className="panel-heading"><h2>Tit-for-tat</h2></div>
      <div className="policy-summary"><span>Allowance: <strong>{settings ? sizeLabel(settings.allowance) : '—'}</strong></span><span>Tốc độ thường: <strong>{rate(settings?.upload_rate)}</strong></span><span>Khi thiếu credit: <strong>{rate(settings?.slow_rate)}</strong></span></div>
      <p className="section-description">Nếu số byte gửi cho một peer lớn hơn số byte nhận từ peer đó cộng allowance, uploader giảm tốc độ. Chỉ dữ liệu nhận đúng hash mới tăng credit.</p>
      <div className="table-scroll"><table><thead><tr><th scope="col">Peer</th><th scope="col" className="numeric">Đã gửi</th><th scope="col" className="numeric">Đã nhận hợp lệ</th><th scope="col" className="numeric">Giới hạn hiện tại</th><th scope="col">Trạng thái</th></tr></thead>
        <tbody>{Object.entries(node?.accounts || {}).map(([peer, value]) => <tr key={peer}><td className="mono">{peer}</td><td className="numeric">{sizeLabel(value.uploaded)}</td><td className="numeric">{sizeLabel(value.downloaded)}</td><td className="numeric">{rate(value.rate_bytes_per_second)}</td><td>{value.reason === 'credit_deficit' ? 'Giảm tốc: thiếu credit' : 'Trong allowance / đủ credit'}</td></tr>)}{!Object.keys(node?.accounts || {}).length && <tr><td colSpan="5" className="empty-cell">Chưa có trao đổi dữ liệu với peer khác.</td></tr>}</tbody>
      </table></div>
    </section>
  </>;
}
