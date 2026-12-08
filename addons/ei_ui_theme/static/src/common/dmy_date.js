import { Component, proxy, t, useProps } from "@odoo/owl";

// A business date typed and shown as DD/MM/YYYY (client, 7 Dec 2026), stored as YYYY-MM-DD. 07/12/2026 is 7 December, never
// 12 July. Fast to type: 7/12 is this year, 7/12/26 is 2026, 07122026 and 7.12.2026 also work. A date that does not exist
// (31/02/2027) is refused in plain words and the old date stays. The calendar button opens the browser's own date picker.
const pad = (n) => String(n).padStart(2, "0");

export function isoToDmy(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
    return m ? `${m[3]}/${m[2]}/${m[1]}` : "";
}

// "" -> "" (empty), a valid day -> "YYYY-MM-DD", anything else -> null
export function parseDmy(text, today = new Date()) {
    const s = (text || "").trim();
    if (!s) { return ""; }
    let d, m, y;
    let k = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(s);                 // ISO pasted from elsewhere
    if (k) { [y, m, d] = [+k[1], +k[2], +k[3]]; } else {
        k = /^(\d{1,2})[/.\-\s](\d{1,2})(?:[/.\-\s](\d{2}|\d{4}))?$/.exec(s) || /^(\d{2})(\d{2})(\d{2}|\d{4})?$/.exec(s);
        if (!k) { return null; }
        d = +k[1]; m = +k[2];
        y = k[3] === undefined ? today.getFullYear() : k[3].length === 2 ? 2000 + +k[3] : +k[3];
    }
    if (y < 1900 || y > 2200 || m < 1 || m > 12 || d < 1) { return null; }
    const last = new Date(Date.UTC(y, m, 0)).getUTCDate();
    if (d > last) { return null; }
    return `${y}-${pad(m)}-${pad(d)}`;
}

export class EiDmyDate extends Component {
    static template = "ei_ui_theme.DmyDate";
    props = useProps({
        value: t.string().optional(),
        onChange: t.function(),
        inputClass: t.string().optional(),
        id: t.string().optional(),
        disabled: t.boolean().optional(),
        label: t.string().optional(),
    });

    setup() {
        this.state = proxy({ draft: null, error: "" });
    }
    get shown() { return this.state.draft !== null ? this.state.draft : isoToDmy(this.props.value); }
    onInput(ev) { this.state.draft = ev.target.value; this.state.error = ""; }
    commit() {
        if (this.state.draft === null) { return; }
        const iso = parseDmy(this.state.draft);
        if (iso === null) {
            this.state.error = `“${this.state.draft}” is not a date. Type it as DD/MM/YYYY, for example 07/12/2026.`;
            return;
        }
        this.state.draft = null; this.state.error = "";
        if (iso !== (this.props.value || "")) { this.props.onChange(iso); }
    }
    onKey(ev) { if (ev.key === "Enter") { this.commit(); } }        // the screen's own Enter (next box) still runs after this
    openPicker(ev) {
        // the browser's own calendar, on a date box made only for this moment (so no hidden box sits in the form for Tab and Enter)
        if (this.props.disabled) { return; }
        const wrap = ev.currentTarget.parentElement;
        wrap.querySelectorAll(".ei-dmy-native").forEach((x) => x.remove());
        const p = document.createElement("input");
        p.type = "date"; p.className = "ei-dmy-native"; p.tabIndex = -1; p.setAttribute("aria-hidden", "true");
        p.value = this.props.value || "";
        p.addEventListener("change", (e) => { this.onPicked(e); p.remove(); });
        p.addEventListener("blur", () => setTimeout(() => p.remove(), 300));
        wrap.appendChild(p);
        try { p.showPicker(); } catch { p.focus(); }
    }
    onPicked(ev) { this.state.draft = null; this.state.error = ""; if (ev.target.value) { this.props.onChange(ev.target.value); } }
}
