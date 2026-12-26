// Gemeinsame Helfer für Player, Editor und Fernbedienung
(function (g) {
  // Tastenname aus einem KeyboardEvent, z. B. "f", "Shift+F", "ArrowRight", "Ctrl+Alt+7", "Space"
  g.keyName = function (e) {
    let k = e.key;
    if (['Shift', 'Control', 'Alt', 'Meta', 'CapsLock', 'AltGraph', 'Dead', 'Unidentified'].includes(k)) return null;
    if (k === ' ') k = 'Space';
    const printable = k.length === 1;
    const letter = printable && k.toLowerCase() !== k.toUpperCase();
    if (printable) k = k.toLowerCase();
    const altgr = printable && e.ctrlKey && e.altKey; // AltGr auf Windows
    const m = [];
    if (e.ctrlKey && !altgr) m.push('Ctrl');
    if (e.altKey && !altgr) m.push('Alt');
    if (e.shiftKey && (!printable || letter)) m.push('Shift');
    if (e.metaKey) m.push('Meta');
    return [...m, k].join('+');
  };
  const NAMES = { ArrowRight: '→', ArrowLeft: '←', ArrowUp: '↑', ArrowDown: '↓', Space: 'Leertaste', Escape: 'Esc',
    PageDown: 'Bild ↓', PageUp: 'Bild ↑', Backspace: '⌫', Delete: 'Entf' };
  g.prettyKey = function (name) {
    return String(name).split('+').map(p => NAMES[p] || (p.length === 1 ? p.toUpperCase() : p)).join(' + ');
  };
  g.esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
})(window);
