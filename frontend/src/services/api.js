export async function api(path, body) {
  const response = await fetch(`/api${path}`, body === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || `HTTP ${response.status}`);
  return value;
}

export async function seedFile(file) {
  if (file.size > 256 * 1024 * 1024) throw new Error('File vượt 256 MiB. Dùng CLI --seed với đường dẫn trên máy peer.');
  const response = await fetch(`/api/upload?name=${encodeURIComponent(file.name)}`, {
    method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file,
  });
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || `HTTP ${response.status}`);
  return value;
}

export function saveTorrent(metadata) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(metadata, null, 2)], { type: 'application/json' }));
  const link = document.createElement('a');
  link.href = url; link.download = `${metadata.file_name}.torrent`; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function sizeLabel(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1048576) return `${(bytes / 1024).toFixed(1)} KiB`;
  return `${(bytes / 1048576).toFixed(1)} MiB`;
}

export function chunkRanges(chunks) {
  if (!chunks.length) return '';
  const sorted = [...new Set(chunks)].sort((a, b) => a - b);
  const ranges = [];
  let start = sorted[0];
  let end = start;
  for (const id of sorted.slice(1)) {
    if (id === end + 1) { end = id; continue; }
    ranges.push(start === end ? String(start) : `${start}–${end}`);
    start = end = id;
  }
  ranges.push(start === end ? String(start) : `${start}–${end}`);
  return ranges.join(', ');
}
