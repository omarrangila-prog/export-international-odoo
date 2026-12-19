import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { EiDmyDate } from "@ei_ui_theme/common/dmy_date";

// Online Feeding and Cash Book, the short way (client, 29 Nov 2026): the FoxPro form field for field. Enter moves to the next box;
// a code is typed (or its name) and its name appears. Save keeps a draft; Save & Submit sends it to a different person.
const MODEL = "ei.daybook.desk";
const localDay = () => { const n = new Date(), z = (x) => String(x).padStart(2, "0"); return `${n.getFullYear()}-${z(n.getMonth() + 1)}-${z(n.getDate())}`; };
const blank = () => ({ id: false, date: localDay(), amount: "", credit: null, credit_narration: "", debit: null, debit_narration: "",
    chq_no: "", slip_no: "", particular_date: "", proof_ref: "" });
const fmt = (v) => { const n = parseFloat(String(v === undefined || v === null ? "" : v).replace(/,/g, "")); return Number.isNaN(n) ? "" : n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); };

export class EiDaybookDesk extends Component {
    static template = "ei_daybook.Desk";
    static components = { EiDmyDate };
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        const ctx = (this.props.action && this.props.action.context) || {};
        this.kind = ctx.ei_kind === "cash" ? "cash" : "online";
        this.state = proxy({ e: blank(), list: null, look: { side: null, term: "", rows: [] }, error: "", busy: false, more: false });
        this.seq = 0;
        onWillStart(async () => { await this.load(); this.focus("#ei-db-date"); });
    }
    get title() { return this.kind === "cash" ? "Cash Book" : "Online Feeding"; }
    get isOnline() { return this.kind === "online"; }
    // single-entry cash book (client, 19 Dec 2026): one party code; the side left empty is the SAFE
    get safeCode() { return (this.state.list && this.state.list.safe) || null; }
    fmt(v) { return fmt(v); }
    dmy(day) { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(day || ""); return m ? `${m[3]}/${m[2]}/${m[1]}` : ""; }
    async call(method, args) {
        this.state.error = "";
        try { return await this.orm.call(MODEL, method, args); }
        catch (e) { this.state.error = (e && e.data && e.data.message) || (e && e.message) || "Something went wrong."; throw e; }
    }
    async load() { try { this.state.list = await this.call("desk_list", [this.kind]); } catch { this.state.list = { rows: [] }; } }
    focus(sel) { setTimeout(() => { const el = document.querySelector(sel); if (el) { el.focus(); if (el.select) { el.select(); } } }, 40); }
    set(k, ev) { this.state.e[k] = ev.target.value; }
    setDate(k, iso) { this.state.e[k] = iso; }
    // cheque, slip and particular date are rarely used in the cash book: folded under "More details" (client, 7 Dec 2026)
    get moreShown() { return this.isOnline || this.state.more || !!(this.state.e.chq_no || this.state.e.slip_no || this.state.e.particular_date); }
    toggleMore() { this.state.more = !this.moreShown; if (this.state.more) { this.focus(".ei-db-chq"); } }
    // the day's book on screen, as PDF or Excel, or printed, one click from here (client, 7 Dec 2026)
    async today(mode) {
        try { const act = await this.orm.call("ei.daybook.print", "ei_today", [this.kind, mode || "view", this.state.e.date || false]); await this.action.doAction(act); }
        catch (e) { this.state.error = (e && e.data && e.data.message) || "The day book could not be opened."; }
    }

    // Enter: the next box (FoxPro); on a code box it takes the exact code or the only match first
    async onKey(ev) {
        if (ev.key !== "Enter" || ev.shiftKey || ev.ctrlKey || ev.altKey || ev.isComposing) { return; }
        const el = ev.target;
        if (!el || el.tagName === "BUTTON" || el.tagName === "TEXTAREA") { return; }
        ev.preventDefault();
        if (el.dataset.side) { await this.lookEnter(el.dataset.side, el.value); return; }
        // the last box: Enter stops on "Save & Next Entry" (client, 7 Dec 2026); Enter there saves once and opens a fresh entry
        if (el.classList.contains("ei-db-last")) { const b = document.querySelector(".ei-db-savenext"); if (b) { b.focus(); b.scrollIntoView({ block: "nearest" }); } return; }
        this.next(el);
    }
    next(from) {
        const all = [...document.querySelectorAll(".ei-db-form input, .ei-db-form .ei-db-savenext")].filter((x) => x.offsetParent !== null && !x.disabled && !x.classList.contains("ei-dmy-native"));
        const i = all.indexOf(from);
        if (i >= 0 && all[i + 1]) { all[i + 1].focus(); if (all[i + 1].select) { all[i + 1].select(); } }
    }
    // ------------------------------------------------------------------ the two codes
    lookInput(side, ev) {
        const term = ev.target.value;
        this.state.look = { side, term, rows: this.state.look.side === side ? this.state.look.rows : [] };
        clearTimeout(this.timer);
        this.timer = setTimeout(() => this.runLook(side, term), 180);
    }
    async runLook(side, term) {
        const seq = ++this.seq;
        const rows = term.trim() ? await this.orm.call(MODEL, "desk_codes", [term, side, this.kind]) : [];
        if (seq === this.seq && this.state.look.side === side) { this.state.look.rows = rows; }
        return rows;
    }
    async lookEnter(side, term) {
        clearTimeout(this.timer);
        const t = (term || "").trim();
        if (!t) { this.next(document.querySelector(`[data-side="${side}"]`)); return; }
        const rows = await this.runLook(side, t);
        const low = t.toLowerCase();
        const hit = rows.find((r) => r.code.toLowerCase() === low || r.name.trim().toLowerCase() === low) || (rows.length === 1 ? rows[0] : null);
        if (hit) { this.pick(side, hit); return; }
        this.state.error = rows.length ? `${rows.length} codes match “${t}”: pick the right one from the list (arrow keys, then Enter).`
            : `No code matches “${t}”. Nothing is guessed: type the code as in the code list.`;
        const o = document.querySelector(".ei-db-rows button"); if (o) { o.focus(); }
    }
    pick(side, row) {
        this.state.e[side] = row; this.state.look = { side: null, term: "", rows: [] }; this.state.error = "";
        this.focus(side === "credit" ? "#ei-db-crnarr" : "#ei-db-drnarr");
    }
    change(side) { this.state.e[side] = null; this.state.look = { side, term: "", rows: [] }; this.focus(`[data-side="${side}"]`); }
    rowsKey(ev) {
        if (ev.key !== "ArrowDown" && ev.key !== "ArrowUp") { return; }
        const li = ev.target.closest("li"), to = ev.key === "ArrowDown" ? li && li.nextElementSibling : li && li.previousElementSibling;
        const b = to && to.querySelector("button"); if (b) { ev.preventDefault(); b.focus(); }
    }
    lookDown(ev) { if (ev.key === "ArrowDown") { const o = document.querySelector(".ei-db-rows button"); if (o) { ev.preventDefault(); o.focus(); } } }
    // ------------------------------------------------------------------ save, submit, edit, delete
    payload() {
        const e = this.state.e;
        return { date: e.date, amount: e.amount, credit_code_id: e.credit && e.credit.id, credit_narration: e.credit_narration,
            debit_code_id: e.debit && e.debit.id, debit_narration: e.debit_narration, chq_no: e.chq_no, slip_no: e.slip_no,
            particular_date: e.particular_date, proof_ref: e.proof_ref, duplicate_ok_reason: e.duplicate_ok_reason || "" };
    }
    async save(submit = false, next = false) {
        if (this.state.busy) { return; }
        this.state.busy = true;
        try {
            let r;
            try { r = await this.call("desk_save", [this.kind, this.state.e.id || false, this.payload(), submit]); }
            catch (err) {
                // the same date, amount and codes as another entry: two real payments are kept when the person says why (the old
                // ledger has such days: two deposits of 150,000 from the same bank)
                if (!/already has the same date, amount and codes/.test(this.state.error)) { throw err; }
                const why = window.prompt(`${this.state.error}\n\nIf both payments are real, write why (for example: two separate deposits, slips 1 and 2):`);
                if (!why || !why.trim()) { throw err; }
                this.state.e.duplicate_ok_reason = why.trim();
                r = await this.call("desk_save", [this.kind, this.state.e.id || false, this.payload(), submit]);
            }
            this.state.list = r.list;
            const x = r.entry;
            this.notification.add(submit ? `${x.name}: ${x.state_label}.` : `${x.name} saved as a draft.`, { type: "success" });
            if (next || submit) { this.newEntry(x.date); } else { this.edit(x); }
        } catch { /* shown */ } finally { this.state.busy = false; }
    }
    newEntry(day) { const e = blank(); if (day) { e.date = day; } this.state.e = e; this.state.more = false; this.state.look = { side: null, term: "", rows: [] }; this.focus("#ei-db-amount"); }
    edit(row) {
        this.state.e = { id: row.id, name: row.name, state: row.state, date: row.date, amount: String(row.amount), credit: row.credit,
            credit_narration: row.credit_narration, debit: row.debit, debit_narration: row.debit_narration, chq_no: row.chq_no, slip_no: row.slip_no,
            particular_date: row.particular_date, proof_ref: row.proof_ref, missing_code: row.missing_code, corrects: row.corrects };
        this.focus("#ei-db-amount");
    }
    async submit(row) {
        try { const r = await this.call("desk_submit", [this.kind, row.id]); this.state.list = r.list; this.notification.add(`${r.entry.name}: ${r.entry.state_label}.`, { type: "success" }); }
        catch { /* shown */ }
    }
    async withdraw(row) {
        if (!window.confirm(`Take ${row.name} back from approval? It becomes a draft again, so you can correct it and submit it again.`)) { return; }
        try { const r = await this.call("desk_withdraw", [this.kind, row.id]); this.state.list = r.list; this.edit(r.entry); this.notification.add(`${row.name} is a draft again: correct it, then submit it.`, { type: "success" }); }
        catch { /* shown */ }
    }
    async correct(row) {
        const why = window.prompt(`What is wrong with ${row.name}? (for example: wrong date, wrong amount, wrong party code)\n\nIt is reversed (both ledgers show the reversal) and a new draft with the same details opens for you to correct.`);
        if (!why || !why.trim()) { return; }
        try { const r = await this.call("desk_correct", [this.kind, row.id, why.trim()]); this.state.list = r.list; this.edit(r.entry);
            this.notification.add(`${row.name} reversed. Correct the new draft ${r.entry.name}, then submit it.`, { type: "success" }); }
        catch { /* shown */ }
    }
    // Back: to the screen before (or Home). Typed work that is not saved is never dropped without asking.
    get unsaved() { const e = this.state.e; return !e.id && !!(e.amount || e.credit || e.debit || e.credit_narration || e.debit_narration); }
    back() {
        if (this.unsaved && !window.confirm("You have typed an entry that is not saved. Leave without saving it? (Cancel = stay and save it.)")) { return; }
        this.env.config.historyBack();
    }
    async remove(row) {
        if (!window.confirm(`Delete draft ${row.name}? It was never approved; the deletion is recorded.`)) { return; }
        try { this.state.list = await this.call("desk_delete", [this.kind, row.id]); if (this.state.e.id === row.id) { this.newEntry(); } } catch { /* shown */ }
    }
    openFull(row) {
        this.action.doAction({ type: "ir.actions.act_window", res_model: "ei.daybook.entry", res_id: row.id, views: [[false, "form"]], target: "current" });
    }
    openList() { this.action.doAction(this.kind === "cash" ? "ei_daybook.ei_daybook_cash_action" : "ei_daybook.ei_daybook_online_action"); }
    get editable() { const e = this.state.e; return !e.id || e.state === "draft"; }
}

registry.category("actions").add("ei_daybook_desk", EiDaybookDesk);
