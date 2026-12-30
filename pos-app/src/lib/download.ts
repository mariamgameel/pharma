function save(filename: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export const downloadText = (filename: string, text: string, type: string) => save(filename, new Blob([text], { type }));

export const downloadBase64 = (filename: string, base64: string) =>
  save(filename, new Blob([Uint8Array.from(atob(base64), (c) => c.charCodeAt(0))]));
