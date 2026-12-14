import React, { useRef, useState } from 'react';
import { api, seedFile } from '../services/api.js';

export default function UploadFile({ refresh, report, onRegistered, disabled }) {
  const [busy, setBusy] = useState('');
  const seedInput = useRef(null);
  const torrentInput = useRef(null);

  async function select(event, torrent) {
    const input = event.currentTarget;
    const file = input.files[0];
    if (!file) return;
    setBusy(torrent ? 'Đang nhập metadata…' : `Đang tạo chunk cho ${file.name}…`);
    try {
      if (torrent && file.size > 4 * 1024 * 1024) throw new Error('Metadata vượt giới hạn 4 MiB.');
      const metadata = torrent ? JSON.parse(await file.text()) : await seedFile(file);
      if (torrent) await api('/files', metadata);
      await refresh();
      onRegistered(metadata.file_id);
      report(torrent ? `Đã nhập metadata ${metadata.file_name}. Cần peer có chunk để tải file.` : `Đã chia sẻ ${metadata.file_name}. Mở file này ở peer khác để tải.`);
    } catch (error) { report(error.message, true); }
    finally { setBusy(''); input.value = ''; }
  }

  return <div className="upload-toolbar">
    <div className="button-group">
      <button className="primary" disabled={!!busy || disabled} onClick={() => seedInput.current.click()}>Chọn file để chia sẻ</button>
      <button disabled={!!busy || disabled} onClick={() => torrentInput.current.click()}>Nhập .torrent</button>
      <input ref={seedInput} className="sr-only" type="file" aria-label="Chọn file để chia sẻ" tabIndex={-1} onChange={event => select(event, false)} />
      <input ref={torrentInput} className="sr-only" type="file" accept=".torrent,application/json" aria-label="Nhập file torrent" tabIndex={-1} onChange={event => select(event, true)} />
    </div>
    <span className="muted" role="status">{busy || 'File gốc tối đa 256 MiB. Tracker chỉ lưu metadata.'}</span>
  </div>;
}
