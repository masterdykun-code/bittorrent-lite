import React, { useEffect, useState } from 'react';
import { api } from '../services/api.js';
import DownloadProgress from '../components/DownloadProgress.jsx';

export default function Downloads({ node, onLibrary }) {
  const [state, setState] = useState(null);
  const [error, setError] = useState('');
  const [actionError, setActionError] = useState('');
  const [pending, setPending] = useState({});

  useEffect(() => {
    let active = true;
    let loading = false;
    async function load() {
      if (loading) return;
      loading = true;
      try { const data = await api('/downloads'); if (active) { setState(data); setError(''); } }
      catch (failure) { if (active) setError(failure.message); }
      finally { loading = false; }
    }
    load();
    const timer = setInterval(load, 1000);
    return () => { active = false; clearInterval(timer); };
  }, []);

  async function action(path, id) {
    setActionError('');
    setPending(value => ({ ...value, [id]: true }));
    try { await api(path, { file_id: id }); setState(await api('/downloads')); }
    catch (failure) { setActionError(failure.message); }
    finally { setPending(value => ({ ...value, [id]: false })); }
  }

  return <>
    <div className="page-heading"><div><h1>Tải xuống</h1><p>Các lượt tải của <strong>{node?.peer_id || 'peer này'}</strong>. Tiến độ cập nhật mỗi giây.</p></div><button onClick={onLibrary}>Chọn tệp khác</button></div>
    {error && <div role="alert" className="notice error">Không cập nhật được tiến độ: {error}</div>}
    {actionError && <div role="alert" className="notice error">{actionError}<button onClick={() => setActionError('')}>Đóng</button></div>}
    {state?.downloads.length ? state.downloads.map(download => <DownloadProgress key={download.file_id} download={download} pending={!!pending[download.file_id]} onCancel={() => action('/downloads/cancel', download.file_id)} onRetry={() => action('/downloads', download.file_id)} />) : <div className="panel empty"><strong>{state ? 'Chưa có lượt tải trên peer này' : 'Đang đọc danh sách tải…'}</strong><p>Chọn một file trong Tệp chia sẻ rồi bấm Tải về peer này.</p><button onClick={onLibrary}>Mở danh sách tệp</button></div>}
    <p className="muted">Dừng tải vẫn giữ các chunk đã xác minh. Peer tiếp tục chia sẻ chúng khi backend còn chạy.</p>
  </>;
}
