import React from 'react';
import { sizeLabel } from '../services/api.js';

// Keep one file row in a component so the directory table stays easy to read.
export default function FileCard({ file, selected, onSelect, local }) {
  const count = local?.chunks.length ?? 0;
  const complete = !!local && count === file.chunk_hashes.length;
  return <tr className={selected ? 'selected' : ''}>
    <td><button className="file-link" aria-pressed={selected} onClick={onSelect}>{file.file_name}</button>
      <small className="file-id" title={file.file_id}>{file.file_id.slice(0, 12)}</small>
    </td>
    <td className="numeric">{sizeLabel(file.file_size)}</td>
    <td className="numeric">{file.chunk_hashes.length}</td>
    <td><span className={complete ? 'state good' : 'state'}>{complete ? 'Đủ chunk' : count ? `${count} chunk` : 'Chưa tải'}</span></td>
  </tr>;
}
