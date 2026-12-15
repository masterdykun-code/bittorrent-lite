import React from 'react';
import { sizeLabel } from '../services/api.js';

const labels = { queued: 'Chờ tải', downloading: 'Đang tải', verifying: 'Đang kiểm tra toàn file', completed: 'Hoàn tất', failed: 'Lỗi', cancelled: 'Đã dừng' };

function emptySourceMessage({ status, total_chunks, completed_chunks }) {
  if (total_chunks === 0) return 'File rỗng, không cần tải chunk.';
  if (completed_chunks > 0) return 'Đã dùng lại chunk có sẵn trên peer này.';
  if (status === 'queued') return 'Chưa bắt đầu tải chunk.';
  if (status === 'downloading') return 'Chưa nhận được chunk qua mạng. Đang tìm nguồn hợp lệ.';
  return 'Lượt này chưa nhận chunk qua mạng.';
}

export default function DownloadProgress({ download, onCancel, onRetry, pending }) {
  const percent = download.verified ? 100 : download.total_chunks ? Math.floor(download.completed_chunks / download.total_chunks * 100) : 0;
  const retryable = ['failed', 'cancelled'].includes(download.status);
  const sources = Object.entries(download.sources);
  return <article className="panel download-card">
    <div className="panel-heading"><h2 className="filename">{download.file_name}</h2><span className={`state ${download.verified ? 'good' : download.status === 'failed' ? 'bad' : ''}`}>{labels[download.status] || download.status}</span></div>
    <div className="download-content">
      <div className="progress-label"><strong>{percent}%</strong><span>{download.completed_chunks}/{download.total_chunks} chunk · {sizeLabel(download.file_size)}</span></div>
      <progress max="100" value={percent} aria-label={`Tiến độ ${download.file_name}`} />
      <div className="download-facts"><span>{download.workers} luồng tải</span><span>{download.retries} lần thử nguồn khác</span><span>{download.strategy === 'sequential' ? 'Thứ tự chunk' : 'Ưu tiên chunk hiếm'}</span></div>
      <div className="source-summary">
        <strong>Nguồn đã tải:</strong>
        {sources.length > 0
          ? sources.map(([peer, count]) => <span key={peer}><code>{peer}</code> · {count} chunk</span>)
          : <span className="muted">{emptySourceMessage(download)}</span>}
      </div>
      {download.verified && <p className="verified-message">SHA-256 toàn file khớp metadata. File đã sẵn sàng để lưu.</p>}
      {!download.verified && percent === 100 && <p className="muted">Đã đủ chunk; chỉ hoàn tất sau khi kiểm tra SHA-256 toàn file.</p>}
      {download.error && <p className="inline-error">{download.error}</p>}
      <div className="button-group">
        {download.verified ? <a className="button primary" href={`/api/downloads/file?file_id=${download.file_id}`}>Lưu file về máy</a> : retryable ? <button disabled={pending} onClick={onRetry}>{pending ? 'Đang tiếp tục…' : 'Tiếp tục tải'}</button> : <button disabled={pending || download.status === 'verifying'} onClick={onCancel}>{pending ? 'Đang yêu cầu dừng…' : 'Dừng tải'}</button>}
      </div>
      <details className="job-details"><summary>Chi tiết lượt tải</summary><dl><dt>File ID</dt><dd className="mono hash">{download.file_id}</dd><dt>Thời gian chờ không tiến triển</dt><dd>{download.retry_timeout} giây</dd>{download.output && <><dt>File đã ghép trên peer</dt><dd className="mono hash">{download.output}</dd></>}</dl></details>
    </div>
  </article>;
}
