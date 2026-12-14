import React, { useCallback, useEffect, useState } from 'react';
import Navbar from './components/Navbar.jsx';
import Home from './pages/Home.jsx';
import Downloads from './pages/Downloads.jsx';
import Settings from './pages/Settings.jsx';
import { api } from './services/api.js';

export default function App() {
  const [page, setPage] = useState('home');
  const [files, setFiles] = useState([]);
  const [health, setHealth] = useState(null);
  const [node, setNode] = useState(null);
  const [notice, setNotice] = useState(null);
  const [connectionError, setConnectionError] = useState('');
  const [updated, setUpdated] = useState(null);
  const report = useCallback((message, error = false) => setNotice({ message, error }), []);

  const refresh = useCallback(async () => {
    const [directory, list, peer] = await Promise.allSettled([
      api('/health'), api('/files'), api('/node'),
    ]);
    setHealth(directory.status === 'fulfilled' ? directory.value : null);
    setNode(peer.status === 'fulfilled' ? peer.value : null);
    if (list.status === 'fulfilled') setFiles(list.value.files);
    const failed = [directory, list, peer].find(result => result.status === 'rejected');
    setConnectionError(failed ? failed.reason.message : '');
    if (!failed) setUpdated(new Date());
  }, []);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 3000);
    return () => clearInterval(timer);
  }, [refresh]);

  useEffect(() => {
    document.title = `${node?.peer_id || 'Peer'} — BitTorrent-Lite`;
  }, [node?.peer_id]);

  return <>
    <Navbar page={page} setPage={setPage} health={health} node={node} />
    <main>
      {connectionError && <div className="notice error" role="alert">
        <span>Không cập nhật được dữ liệu: {connectionError}</span>
        <button onClick={refresh}>Thử lại</button>
      </div>}
      {notice && <div className={`notice ${notice.error ? 'error' : 'success'}`} role={notice.error ? 'alert' : 'status'}>
        <span>{notice.message}</span>
        <button className="quiet" aria-label="Đóng thông báo" onClick={() => setNotice(null)}>Đóng</button>
      </div>}
      {page === 'home' && <Home files={files} health={health} node={node} refresh={refresh} report={report} onDownloads={() => setPage('downloads')} />}
      {page === 'downloads' && <Downloads node={node} onLibrary={() => setPage('home')} />}
      {page === 'settings' && <Settings node={node} />}
    </main>
    <footer>
      <span>{node?.tracker_url ? `Tracker: ${node.tracker_url}` : 'Chưa kết nối backend'}</span>
      <span>{updated ? `Cập nhật ${updated.toLocaleTimeString('vi-VN')}` : 'Đang kết nối…'} · Tự làm mới mỗi 3 giây</span>
    </footer>
  </>;
}
