// Every list of Export International fits its screen at every zoom and on every device (client, 1 Dec 2026: "flexible for any
// percentage zoom and for any device ... fully fit, cover the screen, no gaps"). For each menu entry that opens a list, at nine
// window sizes (large screen, the client's laptop at 100 / 125 / 150 / 175 / 200%, tablet, two phones):
//   * the list never scrolls sideways (every column and every row button is on the screen),
//   * no amount, number or date is cut short ("Rs. 1,129,9..."),
//   * the list fills the width of its card (no gap on the right).
// Read-only: opens each list, never saves.
const AUDIT = () => {
  const vw = document.documentElement.clientWidth, out = { overflow: 0, cut: [], gap: 0, btnOff: 0, mode: '' };
  const r = document.querySelector('.o_action_manager .o_list_renderer');
  if (!r) return null;
  const t = r.querySelector('table.o_list_table'); if (!t) return null;
  out.mode = r.classList.contains('ei-list-cards') ? 'cards' : r.classList.contains('ei-list-fit') ? 'fit' : 'odoo';
  out.overflow = Math.max(0, Math.round(Math.max(t.scrollWidth, t.getBoundingClientRect().width) - r.clientWidth));
  if (r.scrollWidth > r.clientWidth + 2) out.overflow = Math.max(out.overflow, r.scrollWidth - r.clientWidth);
  out.gap = Math.max(0, Math.round(r.clientWidth - t.getBoundingClientRect().width));
  const vis = (e) => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 && getComputedStyle(e).visibility !== 'hidden'; };
  for (const c of t.querySelectorAll('tbody .o_data_row td.o_data_cell, tfoot td')) {
    if (!vis(c)) continue;
    const numeric = c.classList.contains('o_list_number') || /monetary|float|integer|date/.test(c.className);
    if (numeric && c.scrollWidth > c.clientWidth + 1) out.cut.push(((c.getAttribute('name') || '') + ' "' + c.innerText.trim().slice(0, 18) + '"'));
  }
  for (const b of t.querySelectorAll('tbody .o_data_row td.o_list_button button, tbody .o_data_row td button.btn')) {
    if (!vis(b)) continue;
    const bb = b.getBoundingClientRect(), rb = r.getBoundingClientRect();
    if (bb.right > Math.min(vw, rb.right) + 1) out.btnOff++;
  }
  out.cut = [...new Set(out.cut)].slice(0, 3);
  return out;
};

module.exports = {
  name: '37 every list fits at every zoom and device: no sideways scroll, no amount cut short, no gap',
  async run(ctx, browser) {
    const { Session } = require('../lib');
    const admin = await new Session(ctx, browser, 'admin', 'admin').start();
    const acts = await admin.rpc('ir.actions.act_window', 'search_read', [[['view_mode', '=like', 'list%']], ['id']]);
    const listActs = new Set(acts.map((a) => a.id));
    const menus = (await admin.rpc('ir.ui.menu', 'search_read', [[['action', '=like', 'ir.actions.act_window,%']], ['complete_name', 'action']]))
      .filter((m) => /^Export International\//.test(m.complete_name) && listActs.has(Number(m.action.split(',')[1])))
      .map((m) => ({ name: m.complete_name.replace('Export International/', ''), id: Number(m.action.split(',')[1]) }));
    ctx.check(menus.length >= 30, `37 the lists to check: ${menus.length} menu entries that open a list`, String(menus.length));
    const only = process.env.EI_E2E_37_SIZES ? process.env.EI_E2E_37_SIZES.split(',') : null;
    const sizes = [['1920x1080 at 100%', 1920, 960], ['1360x610 at 100%', 1360, 610], ['1366x768 at 125%', 1093, 520], ['1366x768 at 150%', 911, 430],
      ['1366x768 at 175%', 781, 370], ['1366x768 at 200%', 683, 330], ['768x1024 tablet', 768, 1024], ['390x844 phone', 390, 844], ['360x740 phone', 360, 740]]
      .filter(([l]) => !only || only.some((o) => l.startsWith(o)));
    for (const [label, w, h] of sizes) {
      const s = await new Session(ctx, browser, 'admin', 'admin', [w, h], { timeout: 20000 }).start();
      const p = s.page, bad = []; let lists = 0; const modes = {};
      for (const m of menus) {
        try {
          await p.goto(`${ctx.base}/odoo/action-${m.id}`, { waitUntil: 'domcontentloaded' });
          await p.waitForSelector('.o_action_manager .o_list_renderer, .o_action_manager .o_kanban_renderer, .o_action_manager .o_form_view, .modal .modal-dialog', { timeout: 20000 });
          await p.waitForTimeout(1200);
          const a = await p.evaluate(AUDIT);
          if (!a) continue;                                   // a kanban or a form on this size: not a list
          lists++; modes[a.mode] = (modes[a.mode] || 0) + 1;
          const why = [];
          if (a.overflow > 2) why.push(`scrolls sideways ${a.overflow}px`);
          if (a.cut.length) why.push(`cut short: ${a.cut.join(', ')}`);
          if (a.btnOff) why.push(`${a.btnOff} row button(s) off the screen`);
          if (a.gap > 4) why.push(`gap ${a.gap}px on the right`);
          if (!why.length && /Due Payments|From → To trace|All requests \(list\)|Supplier ledger/.test(m.name)) await ctx.shot(p, `37_ok_${label.replace(/[^0-9a-z]+/gi, '_')}_${m.name.replace(/[^A-Za-z0-9]+/g, '_').slice(0, 40)}`);   // evidence
          if (why.length) { bad.push(`${m.name}: ${why.join('; ')}`); await ctx.shot(p, `37_${label.replace(/[^0-9a-z]+/gi, '_')}_${m.name.replace(/[^A-Za-z0-9]+/g, '_').slice(0, 40)}`); }
        } catch (e) { bad.push(`${m.name}: did not open (${String(e).split('\n')[0].slice(0, 80)})`); }
      }
      ctx.check(!bad.length, `37 ${label}: all ${lists} lists fit (${Object.entries(modes).map(([k, v]) => `${v} ${k}`).join(', ')}): no sideways scroll, nothing cut short, no gap`,
        `${bad.length} list(s): ` + bad.slice(0, 8).join(' || '));
      await s.close();
    }
    await admin.close();
  },
};
