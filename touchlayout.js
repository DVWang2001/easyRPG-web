// 觸控佈局純邏輯：驗證/夾限 localStorage 佈局（不可信輸入）＋編輯盤面定義。
// 供 touchpad.js 與 node --test 共用。
// spec: docs/superpowers/specs/2026-07-10-player-touch-editor-design.md

// 內建鍵 id（dpad＝整組方向鍵；其餘為 apad 圓鈕）
export const BUILTIN_IDS = ['dpad', 'apad-escape', 'apad-enter', 'apad-ff3', 'apad-ff10'];

// 編輯盤面可加入的自訂鍵（決定/取消/»/»» 由內建鍵 chips 提供，不在此重複）
export const PALETTE = [
  { key: 'ShiftLeft', label: 'Shift' },
  ...Array.from({ length: 10 }, (_, n) => ({ key: 'Digit' + n, label: String(n) })),
  // 運算子（RPG2003「按鍵輸入處理」可讀 + - * / .）
  { key: 'NumpadAdd', label: '+' },
  { key: 'NumpadSubtract', label: '-' },
  { key: 'NumpadMultiply', label: '×' },
  { key: 'NumpadDivide', label: '÷' },
  { key: 'NumpadDecimal', label: '.' },
];

const LABELS = new Map(PALETTE.map((p) => [p.key, p.label]));
const clamp = (n) => Math.min(95, Math.max(0, n));

// raw（JSON.parse 後任意值）→ {v:1,buttons:[…]} 或 null（壞資料＝當作沒紀錄）。
// 合法項：{id∈BUILTIN_IDS,x,y} 或 {key∈盤面,x,y}（label 一律以盤面為準）；
// x/y 夾限 0–95；重複 id/key 取第一個。
// 建置時掃出的「遊戲特殊鍵」（window.__WT.keys，code 清單）→ 預設位置的自訂鍵。
// 未知 code 略過、重複只取一次。Shift 在右側圓鈕上方；數字一排在上緣；運算子一排在數字下方。
export function autoKeyButtons(codes) {
  if (!Array.isArray(codes)) return [];
  const seen = new Set();
  const out = [];
  let digit = 0;
  let op = 0;
  for (const code of codes) {
    if (typeof code !== 'string' || !LABELS.has(code) || seen.has(code)) continue;
    seen.add(code);
    let x;
    let y;
    if (code === 'ShiftLeft') { x = 82; y = 40; }
    else if (code.startsWith('Digit')) { x = 2 + digit++ * 9.5; y = 12; }
    else { x = 50 + op++ * 9.5; y = 26; }
    out.push({ key: code, label: LABELS.get(code), x, y });
  }
  return out;
}

// 特殊鍵提示文字：Shift、0–9、+ - × ÷ .
export function specialKeysHint(codes) {
  const btns = autoKeyButtons(codes);
  const parts = [];
  if (btns.some((b) => b.key === 'ShiftLeft')) parts.push('Shift');
  const digits = btns.filter((b) => b.key.startsWith('Digit'));
  if (digits.length === 10) parts.push('0–9');
  else if (digits.length) parts.push(digits.map((b) => b.label).join(' '));
  const ops = btns.filter((b) => b.key.startsWith('Numpad'));
  if (ops.length) parts.push(ops.map((b) => b.label).join(' '));
  return parts.join('、');
}

export function normalizeLayout(raw) {
  if (!raw || typeof raw !== 'object' || !Array.isArray(raw.buttons)) return null;
  const seen = new Set();
  const buttons = [];
  for (const b of raw.buttons) {
    if (!b || typeof b !== 'object') continue;
    const x = Number(b.x);
    const y = Number(b.y);
    if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
    if (typeof b.id === 'string' && BUILTIN_IDS.includes(b.id) && !seen.has(b.id)) {
      seen.add(b.id);
      buttons.push({ id: b.id, x: clamp(x), y: clamp(y) });
    } else if (typeof b.key === 'string' && LABELS.has(b.key) && !seen.has(b.key)) {
      seen.add(b.key);
      buttons.push({ key: b.key, label: LABELS.get(b.key), x: clamp(x), y: clamp(y) });
    }
  }
  return { v: 1, buttons };
}
