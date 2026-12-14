import React from 'react';
import FileCard from './FileCard.jsx';

export default function FileList({ files, selected, onSelect, node, searching }) {
  if (!files.length) return <div className="empty">
    <strong>{searching ? 'Không tìm thấy tệp phù hợp' : 'Chưa có tệp trên tracker'}</strong>
    <p>{searching ? 'Thử tên tệp khác hoặc xóa ô tìm kiếm.' : 'Chọn một file để chia sẻ từ peer này. Các peer khác sẽ thấy file sau khi đăng ký.'}</p>
  </div>;
  return <div className="table-scroll"><table className="file-table">
    <caption className="sr-only">Danh sách tệp đã đăng ký với tracker</caption>
    <thead><tr><th scope="col">Tên tệp</th><th scope="col" className="numeric">Dung lượng</th><th scope="col" className="numeric">Chunk</th><th scope="col">Trên máy này</th></tr></thead>
    <tbody>{files.map(file => <FileCard key={file.file_id} file={file} selected={selected === file.file_id} onSelect={() => onSelect(file.file_id)} local={node?.files?.find(local => local.file_id === file.file_id)} />)}</tbody>
  </table></div>;
}
