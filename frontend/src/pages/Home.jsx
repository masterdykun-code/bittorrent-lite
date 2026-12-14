import React, { useEffect, useState } from 'react';
import FileList from '../components/FileList.jsx';
import UploadFile from '../components/UploadFile.jsx';
import { api, saveTorrent, sizeLabel, chunkRanges } from '../services/api.js';

const CHUNKS_PER_PAGE = 64;

export default function Home({ files, health, node, refresh, report, onDownloads }) {
  const [selected, setSelected] = useState(null);
  const [search, setSearch] = useState('');
  const [peers, setPeers] = useState([]);
  const [peerError, setPeerError] = useState('');
  const [loading, setLoading] = useState(false);
  const [chunk, setChunk] = useState(null);
  const [chunkPage, setChunkPage] = useState(0);
  const [busy, setBusy] = useState(false);
  const file = files.find(value => value.file_id === selected);
  const local = node?.files?.find(value => value.file_id === selected);
  const localChunks = new Set(local?.chunks || []);
  const complete = !!file && !!local && localChunks.size === file.chunk_hashes.length;
  const filteredFiles = files.filter(value => value.file_name.toLocaleLowerCase().includes(search.toLocaleLowerCase()));
  const visiblePeers = chunk === null ? peers : peers.filter(peer => peer.chunks.includes(chunk));
  const otherSources = visiblePeers.filter(peer => peer.peer_id !== node?.peer_id);

  function choose(id) {
    setSelected(id);
    setChunk(null);
    setChunkPage(0);
  }

  useEffect(() => {
    if ((!selected || !files.some(value => value.file_id === selected)) && files.length) choose(files[0].file_id);
  }, [files, selected]);

  useEffect(() => {
    if (!selected) return;
    let active = true;
    let pending = false;
    setPeers([]);
    setPeerError('');
    setLoading(true);
    async function load() {
      if (pending) return;
      pending = true;
      try {
        const data = await api(`/peers?file_id=${selected}`);
        if (active) { setPeers(data.peers); setPeerError(''); }
      } catch (error) {
        if (active) { setPeers([]); setPeerError(error.message); }
      } finally { pending = false; if (active) setLoading(false); }
    }
    load();
    const timer = setInterval(load, 2000);
    return () => { active = false; clearInterval(timer); };
  }, [selected]);

  async function startDownload() {
    setBusy(true);
    try {
      await api('/downloads', { file_id: selected });
      report(complete ? `Đang ghép và kiểm tra ${file.file_name} từ các chunk đã có.` : `Đã bắt đầu tải ${file.file_name}.`);
      onDownloads();
    } catch (error) { report(error.message, true); }
    finally { setBusy(false); }
  }

  return <>
    <div className="page-heading"><h1>Tệp chia sẻ</h1><button onClick={refresh}>Làm mới</button></div>
    <UploadFile refresh={refresh} report={report} onRegistered={choose} disabled={!node?.peer_id} />
    <details className="demo-help"><summary>Cách demo với 3 peer</summary>
      <ol><li>Ở peer A, chọn file để chia sẻ.</li><li>Ở peer B, chọn file trong bảng rồi bấm <strong>Tải về peer này</strong>.</li><li>Ở peer C, tải cùng file. Xem nguồn chunk và tiến độ để theo dõi A/B đang chia sẻ.</li></ol>
      <p>Đóng tab không dừng peer. Muốn thử mất kết nối, dừng tiến trình peer đang cung cấp file.</p>
    </details>
    <div className="workspace">
      <section className="panel directory-panel" aria-labelledby="directory-title">
        <div className="panel-heading"><h2 id="directory-title">Danh sách tệp <span className="count">{files.length}</span></h2></div>
        <div className="search-row"><label className="sr-only" htmlFor="file-search">Tìm tên tệp</label><input id="file-search" placeholder="Tìm theo tên tệp" value={search} onChange={event => setSearch(event.target.value)} /></div>
        <FileList files={filteredFiles} selected={selected} onSelect={choose} node={node} searching={!!search} />
      </section>
      <section className="panel file-detail" aria-labelledby="detail-title">
        {!file ? <div className="empty"><h2 id="detail-title">Chọn một tệp</h2><p>Thông tin chunk và các peer giữ file sẽ hiển thị ở đây.</p></div> : <>
          <div className="panel-heading"><h2 id="detail-title" className="filename">{file.file_name}</h2><button onClick={() => saveTorrent(file)}>Lưu .torrent</button></div>
          <div className="file-summary"><span>{sizeLabel(file.file_size)}</span><span>{file.chunk_hashes.length} chunk · 256 KiB/chunk</span><span>Máy này: <strong>{localChunks.size}/{file.chunk_hashes.length}</strong> chunk</span></div>
          <div className="download-toolbar">
            <button className="primary" disabled={busy || !node?.peer_id || !health} onClick={startDownload}>{busy ? 'Đang bắt đầu…' : complete ? 'Kiểm tra & lưu file' : 'Tải về peer này'}</button>
            <span className="muted">{complete ? 'Đã đủ chunk. Ghép và kiểm tra hash từ dữ liệu local, không tải lại từ mạng.' : !otherSources.length && chunk === null && !loading ? 'Chưa có nguồn khác. Có thể bắt đầu tải để chờ nguồn.' : 'Chunk đã tải và xác minh sẽ được chia sẻ ngay.'}</span>
          </div>
          <div className="detail-section">
            <div className="section-heading"><h3>Peer giữ file {chunk !== null && `· chunk ${chunk}`}</h3><span className="muted">{loading ? 'Đang cập nhật…' : `${visiblePeers.length} peer`}</span></div>
            {peerError ? <p className="inline-error" role="alert">Không lấy được nguồn: {peerError}</p> : <div className="table-scroll"><table>
              <caption className="sr-only">Nguồn cung cấp chunk của tệp đang chọn</caption>
              <thead><tr><th scope="col">Peer</th><th scope="col">Địa chỉ TCP</th><th scope="col">Chunk đang có</th></tr></thead>
              <tbody>{visiblePeers.map(peer => <tr key={peer.peer_id}><td><strong>{peer.peer_id}</strong>{peer.peer_id === node?.peer_id && <small className="local-label">máy này</small>}</td><td className="mono nowrap">{peer.host}:{peer.port}</td><td className="mono" title={chunkRanges(peer.chunks)}>{peer.chunks.length ? `${peer.chunks.length} · ${chunkRanges(peer.chunks)}` : 'Chưa có'}</td></tr>)}
                {!visiblePeers.length && <tr><td colSpan="3" className="empty-cell">{loading ? 'Đang hỏi tracker…' : chunk !== null ? `Chưa có peer giữ chunk ${chunk}.` : 'Tracker chưa có nguồn cho file này.'}</td></tr>}
              </tbody>
            </table></div>}
            <p className="table-note">Danh sách nguồn cập nhật mỗi 2 giây. Peer mất heartbeat được tracker loại sau timeout.</p>
          </div>
          <div className="detail-section">
            <div className="section-heading"><h3>Các chunk</h3>{chunk !== null && <button className="quiet" onClick={() => setChunk(null)}>Bỏ lọc chunk {chunk}</button>}</div>
            <p className="muted">Bấm số chunk để lọc nguồn. Màu xanh là chunk máy này đã có.</p>
            <div className="chunk-grid" aria-label="Danh sách chunk">{file.chunk_hashes.slice(chunkPage * CHUNKS_PER_PAGE, (chunkPage + 1) * CHUNKS_PER_PAGE).map((hash, offset) => {
              const id = chunkPage * CHUNKS_PER_PAGE + offset;
              return <button key={id} className={`chunk ${localChunks.has(id) ? 'owned' : ''} ${chunk === id ? 'chosen' : ''}`} aria-pressed={chunk === id} aria-label={`Chunk ${id}${localChunks.has(id) ? ', đã có trên máy này' : ', chưa tải'}`} title={hash} onClick={() => setChunk(chunk === id ? null : id)}>{id}</button>;
            })}</div>
            {!file.chunk_hashes.length && <p className="muted">File rỗng, không có chunk.</p>}
            {file.chunk_hashes.length > CHUNKS_PER_PAGE && <div className="pagination"><button disabled={chunkPage === 0} onClick={() => setChunkPage(chunkPage - 1)}>Trang trước</button><span>{chunkPage + 1}/{Math.ceil(file.chunk_hashes.length / CHUNKS_PER_PAGE)}</span><button disabled={(chunkPage + 1) * CHUNKS_PER_PAGE >= file.chunk_hashes.length} onClick={() => setChunkPage(chunkPage + 1)}>Trang sau</button></div>}
          </div>
          <details className="metadata"><summary>Metadata & SHA-256</summary><dl><dt>File ID / SHA-256 toàn file</dt><dd className="mono hash">{file.file_id}</dd>{chunk !== null && <><dt>SHA-256 chunk {chunk}</dt><dd className="mono hash">{file.chunk_hashes[chunk]}</dd></>}</dl><p className="muted">Chọn chunk ở trên để xem hash của chunk đó.</p></details>
        </>}
      </section>
    </div>
  </>;
}
