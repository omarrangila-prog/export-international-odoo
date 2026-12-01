// Every Export International screen (each menu entry, and one record of each list) at the client's laptop window, at 150% zoom and on a phone: the page
// always shows a scrollbar (client, 25 Nov 2026), nothing runs off the right edge or sits cut off behind a box that cannot scroll,
// and no control of the control panel (New, title, search, pager, view buttons) is covered by another part of the page.
// Read-only: opens each screen, turns the mouse wheel, never saves.
const AUDIT = () => {
  const vw = document.documentElement.clientWidth, vh = innerHeight, issues = [];
  const se = document.scrollingElement;
  if (se.scrollWidth > vw + 2) issues.push(`page scrolls sideways by ${se.scrollWidth - vw}px`);
  const root = document.querySelector('.modal.show .modal-dialog, .modal .modal-dialog') || document.querySelector('.o_action_manager') || document.body;
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const name = (e) => (e.id ? '#' + e.id : '') + '.' + [...e.classList].slice(0, 3).join('.') + ' "' + (e.innerText || e.value || e.getAttribute('aria-label') || '').trim().slice(0, 30) + '"';
  const scrollsY = (e) => { const s = getComputedStyle(e).overflowY; return (s === 'auto' || s === 'scroll') && e.scrollHeight > e.clientHeight + 2; };
  const scrollsX = (e) => { const s = getComputedStyle(e).overflowX; return (s === 'auto' || s === 'scroll'); };
  const CTRL = 'button, input:not([type=hidden]), select, textarea, a[href], .o_data_row, [role=button], [tabindex="0"], h1, h2, h3, p, label';
  const ctrls = [...root.querySelectorAll(CTRL)].filter(vis).filter((e) => !e.closest('.o-dropdown--menu, .dropdown-menu, .o_popover, .modal:not(.show), .o_notification') && !(e.closest('details:not([open])') && !e.closest('summary')));
  for (const c of ctrls) {
    const r = c.getBoundingClientRect();
    // cut off: a control below or right of a clipping box (overflow hidden/clip) that cannot be scrolled to
    let a = c.parentElement, cut = null;
    while (a && a !== document.body) {
      const s = getComputedStyle(a), b = a.getBoundingClientRect();
      if (scrollsY(a) || scrollsX(a)) break;                       // a scroll area: the wheel / swipe reaches it
      const clipY = /hidden|clip/.test(s.overflowY), clipX = /hidden|clip/.test(s.overflowX);
      if (clipY && r.top >= b.bottom - 1 && b.height > 40) { cut = `below ${name(a)} (overflow ${s.overflowY})`; break; }
      if (clipX && r.left >= b.right - 1 && b.width > 40) { cut = `right of ${name(a)} (overflow ${s.overflowX})`; break; }
      a = a.parentElement;
    }
    if (cut) issues.push(`cut off: ${name(c)} ${cut}`);
    else if (r.right > vw + 2) {
      let x = c.parentElement, inX = false; while (x && x !== document.body) { if (scrollsX(x) && x.scrollWidth > x.clientWidth + 2) { inX = true; break; } x = x.parentElement; }
      if (!inX) issues.push(`off the right edge: ${name(c)} at x ${Math.round(r.left)}-${Math.round(r.right)} of ${vw}`);
    }
  }
  // covered: a control outside every scroll area (control panel, Save rows, footers) must be the thing under its own centre
  for (const c of ctrls) {
    let a = c.parentElement, inScroll = false; while (a && a !== document.body) { if (scrollsY(a) || (scrollsX(a) && a.scrollWidth > a.clientWidth + 2)) { inScroll = true; break; } a = a.parentElement; }
    if (inScroll) continue;
    const r = c.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + Math.min(r.height / 2, 12);
    if (cx < 0 || cy < 0 || cx > vw || cy > vh || r.width < 4 || r.height < 4) continue;
    const hit = document.elementFromPoint(cx, cy);
    if (hit && !c.contains(hit) && !hit.contains(c) && !hit.closest('.ei-density-toggle, .o_notification, .o-tooltip, .vc-cursor') && !(c.tagName === 'LABEL' && c.control && (c.control === hit || c.control.contains(hit))))
      issues.push(`covered: ${name(c)} is under ${name(hit)}`);
  }
  // the page scrollbar: one area of the screen has an always-drawn vertical bar
  if (!document.querySelector('.modal .modal-dialog')) {
    const bar = [...document.querySelectorAll('.o_action_manager, .o_action_manager *')].some((e) => { const cs = getComputedStyle(e); return cs.overflowY === 'scroll' && cs.scrollbarWidth !== 'none' && e.getBoundingClientRect().height > vh * 0.3; });
    if (!bar) issues.push('no page scrollbar');
  }
  return [...new Set(issues)].slice(0, 12);
};

module.exports = {
  name: '34 every screen at laptop, 150% zoom and phone sizes: always a scrollbar, nothing cut off, off the edge or covered',
  async run(ctx, browser) {
    const { Session } = require('../lib');
    const admin = await new Session(ctx, browser, 'admin', 'admin').start();
    const menus = (await admin.rpc('ir.ui.menu', 'search_read', [[['action', '!=', false]], ['complete_name', 'action']]))
      .filter((m) => /^Export International\//.test(m.complete_name) && !/^ir\.actions\.server,/.test(m.action))
      .map((m) => ({ name: m.complete_name.replace('Export International/', ''), id: Number(m.action.split(',')[1]) }));
    ctx.check(menus.length >= 60, `34 the screens to check: ${menus.length} menu entries`, String(menus.length));
    // [label, CSS width, CSS height] (a zoom is the window divided by the zoom, as the browser lays it out)
    const only = process.env.EI_E2E_34_SIZES ? process.env.EI_E2E_34_SIZES.split(',') : null;
    const sizes = [['1360x610 at 100%', 1360, 610], ['1366x768 at 150%', 911, 512], ['768x1024 tablet', 768, 1024], ['390x844 phone', 390, 844]]
      .filter(([l]) => !only || only.some((o) => l.startsWith(o)));
    for (const [label, w, h] of sizes) {
      const s = await new Session(ctx, browser, 'admin', 'admin', [w, h], { timeout: 20000 }).start();
      const p = s.page, bad = []; let forms = 0;
      for (const m of menus) {
        try {
          await p.goto(`${ctx.base}/odoo/action-${m.id}`, { waitUntil: 'domcontentloaded' });
          await p.waitForSelector('.o_action_manager > .o_action, .o_action_manager .o_view_controller, .modal .modal-dialog', { timeout: 20000 });
          await p.waitForTimeout(1500);
          await p.mouse.move(w / 2, h * 0.6); for (let i = 0; i < 12; i++) await p.mouse.wheel(0, 400); await p.waitForTimeout(250);
          const issues = await p.evaluate(AUDIT);
          if (issues.length) { bad.push(`${m.name}: ${issues.slice(0, 2).join('; ')}`); await ctx.shot(p, `34_${label.replace(/[^0-9a-z]+/gi, '_')}_${m.name.replace(/[^A-Za-z0-9]+/g, '_').slice(0, 40)}`); }
          // and one record of it (a form): the same rules
          const rec = p.locator('.o_list_view .o_data_row .o_data_cell, .o_kanban_view .o_kanban_record:not(.o_kanban_ghost)').first();
          if (!(await p.locator('.modal .modal-dialog').count()) && await rec.count() && await rec.isVisible()) {
            await rec.click(); const opened = await p.waitForSelector('.o_form_view', { timeout: 15000 }).then(() => true, () => false);
            if (opened) {
              forms++; await p.waitForTimeout(1200); await p.mouse.move(w / 2, h * 0.6); for (let i = 0; i < 12; i++) await p.mouse.wheel(0, 400); await p.waitForTimeout(250);
              const fi = await p.evaluate(AUDIT);
              if (fi.length) { bad.push(`${m.name} (a record): ${fi.slice(0, 2).join('; ')}`); await ctx.shot(p, `34_${label.replace(/[^0-9a-z]+/gi, '_')}_${m.name.replace(/[^A-Za-z0-9]+/g, '_').slice(0, 34)}_rec`); }
            }
          }
        } catch (e) { bad.push(`${m.name}: did not open (${String(e).split('\n')[0].slice(0, 80)})`); }
      }
      ctx.check(!bad.length, `34 ${label}: all ${menus.length} screens and ${forms} records show a page scrollbar; nothing off the right edge, cut off or covered`, bad.slice(0, 6).join(' || '));
      await s.close();
    }
    await admin.close();
  },
};
