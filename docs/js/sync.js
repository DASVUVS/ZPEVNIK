/**
 * Encrypted 6-digit temporary internet transfer code engine (ntfy.sh relay).
 * Byte-for-byte compatible with Desktop Python `zpevnik/core/songbook_sync.py`.
 * Uses pure-JS SHA-256 + HMAC-SHA256 so it works on both HTTPS and localhost HTTP.
 */

const NTFY_BASE_URL = "https://ntfy.sh";
const textEncoder = new TextEncoder();
const textDecoder = new TextDecoder();

// --- Compact pure-JS SHA-256 (FIPS 180-4) ---
const K256 = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);

function sha256Bytes(input) {
  const msg = input instanceof Uint8Array ? input : textEncoder.encode(String(input));
  const bitLen = msg.length * 8;
  const paddedLen = Math.ceil((msg.length + 9) / 64) * 64;
  const padded = new Uint8Array(paddedLen);
  padded.set(msg);
  padded[msg.length] = 0x80;
  const view = new DataView(padded.buffer);
  view.setUint32(paddedLen - 8, Math.floor(bitLen / 0x100000000), false);
  view.setUint32(paddedLen - 4, bitLen >>> 0, false);

  let h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372, h3 = 0xa54ff53a;
  let h4 = 0x510e527f, h5 = 0x9b05688c, h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
  const w = new Uint32Array(64);

  for (let offset = 0; offset < paddedLen; offset += 64) {
    for (let i = 0; i < 16; i++) w[i] = view.getUint32(offset + i * 4, false);
    for (let i = 16; i < 64; i++) {
      const s0 = ((w[i - 15] >>> 7) | (w[i - 15] << 25)) ^ ((w[i - 15] >>> 18) | (w[i - 15] << 14)) ^ (w[i - 15] >>> 3);
      const s1 = ((w[i - 2] >>> 17) | (w[i - 2] << 15)) ^ ((w[i - 2] >>> 19) | (w[i - 2] << 13)) ^ (w[i - 2] >>> 10);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
    }
    let a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
    for (let i = 0; i < 64; i++) {
      const S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
      const ch = (e & f) ^ (~e & g);
      const temp1 = (h + S1 + ch + K256[i] + w[i]) >>> 0;
      const S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (S0 + maj) >>> 0;
      h = g; g = f; f = e; e = (d + temp1) >>> 0;
      d = c; c = b; b = a; a = (temp1 + temp2) >>> 0;
    }
    h0 = (h0 + a) >>> 0; h1 = (h1 + b) >>> 0; h2 = (h2 + c) >>> 0; h3 = (h3 + d) >>> 0;
    h4 = (h4 + e) >>> 0; h5 = (h5 + f) >>> 0; h6 = (h6 + g) >>> 0; h7 = (h7 + h) >>> 0;
  }

  const out = new Uint8Array(32);
  const outView = new DataView(out.buffer);
  outView.setUint32(0, h0, false); outView.setUint32(4, h1, false);
  outView.setUint32(8, h2, false); outView.setUint32(12, h3, false);
  outView.setUint32(16, h4, false); outView.setUint32(20, h5, false);
  outView.setUint32(24, h6, false); outView.setUint32(28, h7, false);
  return out;
}

function bytesToHex(bytes) {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function concatBytes(...arrays) {
  const total = arrays.reduce((acc, a) => acc + a.length, 0);
  const out = new Uint8Array(total);
  let offset = 0;
  for (const arr of arrays) {
    out.set(arr, offset);
    offset += arr.length;
  }
  return out;
}

function hmacSha256(keyBytes, messageBytes) {
  const blockSize = 64;
  let k = keyBytes.length > blockSize ? sha256Bytes(keyBytes) : keyBytes;
  const kPad = new Uint8Array(blockSize);
  kPad.set(k);
  const oPad = new Uint8Array(blockSize);
  const iPad = new Uint8Array(blockSize);
  for (let i = 0; i < blockSize; i++) {
    oPad[i] = kPad[i] ^ 0x5c;
    iPad[i] = kPad[i] ^ 0x36;
  }
  const inner = sha256Bytes(concatBytes(iPad, messageBytes));
  return sha256Bytes(concatBytes(oPad, inner));
}

function normalizeSyncCode(rawCode) {
  const digits = String(rawCode || "").replace(/\D+/g, "");
  if (digits.length !== 6) {
    throw new Error("Přenosový kód musí mít přesně 6 číslic (např. 482 915).");
  }
  return digits;
}

function generateSyncCode() {
  const buf = new Uint32Array(1);
  crypto.getRandomValues(buf);
  return String(buf[0] % 1000000).padStart(6, "0");
}

function formatSyncCode(code) {
  const digits = normalizeSyncCode(code);
  return `${digits.slice(0, 3)} ${digits.slice(3)}`;
}

function deriveSyncTopic(code) {
  const digits = normalizeSyncCode(code);
  const hex = bytesToHex(sha256Bytes(`zpevnik-topic-v1:${digits}`));
  return `zpevnik_sync_${hex.slice(0, 24)}`;
}

function deriveKeys(code) {
  const digits = normalizeSyncCode(code);
  return {
    encKey: sha256Bytes(`zpevnik-enc-v1:${digits}`),
    macKey: sha256Bytes(`zpevnik-mac-v1:${digits}`),
  };
}

function sha256CtrXor(data, encKey, nonce) {
  const out = new Uint8Array(data.length);
  const ctrBuf = new Uint8Array(4);
  const ctrView = new DataView(ctrBuf.buffer);
  let offset = 0;
  let counter = 0;
  while (offset < data.length) {
    ctrView.setUint32(0, counter, false);
    const keystream = sha256Bytes(concatBytes(encKey, nonce, ctrBuf));
    const chunkLen = Math.min(32, data.length - offset);
    for (let i = 0; i < chunkLen; i++) {
      out[offset + i] = data[offset + i] ^ keystream[i];
    }
    offset += chunkLen;
    counter++;
  }
  return out;
}

function encryptSyncPayload(payloadObj, code) {
  const { encKey, macKey } = deriveKeys(code);
  const plaintext = textEncoder.encode(JSON.stringify(payloadObj));
  const nonce = new Uint8Array(16);
  crypto.getRandomValues(nonce);
  const ciphertext = sha256CtrXor(plaintext, encKey, nonce);
  const magic = textEncoder.encode("ZPV1");
  const headerAndBody = concatBytes(magic, nonce, ciphertext);
  const tag = hmacSha256(macKey, headerAndBody);
  return concatBytes(headerAndBody, tag);
}

function decryptSyncPayload(blob, code) {
  const bytes = blob instanceof Uint8Array ? blob : new Uint8Array(blob);
  if (bytes.length < 4 + 16 + 32 || textDecoder.decode(bytes.slice(0, 4)) !== "ZPV1") {
    throw new Error("Stažená data nejsou platný balíček Zpěvníku.");
  }
  const { encKey, macKey } = deriveKeys(code);
  const headerAndBody = bytes.slice(0, bytes.length - 32);
  const receivedTag = bytes.slice(bytes.length - 32);
  const expectedTag = hmacSha256(macKey, headerAndBody);
  let diff = 0;
  for (let i = 0; i < 32; i++) diff |= receivedTag[i] ^ expectedTag[i];
  if (diff !== 0) {
    throw new Error("Kód nesouhlasí nebo byla data poškozena.");
  }
  const nonce = bytes.slice(4, 20);
  const ciphertext = bytes.slice(20, bytes.length - 32);
  const plaintext = sha256CtrXor(ciphertext, encKey, nonce);
  return JSON.parse(textDecoder.decode(plaintext));
}

async function uploadSongbookByCode(payloadObj, customCode = null) {
  const code = customCode ? normalizeSyncCode(customCode) : generateSyncCode();
  const blob = encryptSyncPayload(payloadObj, code);
  const topic = deriveSyncTopic(code);

  const resp = await fetch(`${NTFY_BASE_URL}/${topic}`, {
    method: "PUT",
    headers: {
      Filename: "zpevnik_sync.bin",
      Title: "Zpevnik Sync",
    },
    body: blob,
  });
  if (!resp.ok) {
    throw new Error(`Přenosový server vrátil chybu (${resp.status}). Zkuste to znovu.`);
  }
  return {
    code,
    formattedCode: formatSyncCode(code),
    songsCount: (payloadObj.songs || []).length,
    foldersCount: (payloadObj.folders || []).length,
  };
}

async function downloadSongbookByCode(rawCode) {
  const code = normalizeSyncCode(rawCode);
  const topic = deriveSyncTopic(code);
  const pollUrl = `${NTFY_BASE_URL}/${topic}/json?poll=1&since=1h`;

  const resp = await fetch(pollUrl);
  if (!resp.ok) {
    throw new Error(`Nepodařilo se kontaktovat přenosový server (${resp.status}).`);
  }
  const text = await resp.text();
  let attachmentUrl = "";
  for (const line of text.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    try {
      const evt = JSON.parse(trimmed);
      if (evt.event === "message" && evt.attachment && evt.attachment.url) {
        attachmentUrl = evt.attachment.url;
      }
    } catch {
      // ignore malformed line
    }
  }

  if (!attachmentUrl) {
    throw new Error(
      "Kód nebyl nalezen nebo už vypršel (platnost je 1 hodina). Zkontrolujte prosím správnost všech 6 číslic."
    );
  }

  const binResp = await fetch(attachmentUrl);
  if (!binResp.ok) {
    throw new Error(`Nepodařilo se stáhnout data zálohy (${binResp.status}).`);
  }
  const buf = await binResp.arrayBuffer();
  return decryptSyncPayload(new Uint8Array(buf), code);
}

window.ZpevnikSync = {
  normalizeSyncCode,
  generateSyncCode,
  formatSyncCode,
  deriveSyncTopic,
  encryptSyncPayload,
  decryptSyncPayload,
  uploadSongbookByCode,
  downloadSongbookByCode,
};
