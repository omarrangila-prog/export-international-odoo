import { registry } from "@web/core/registry";

// The full online / cash book form (client, 7 Dec 2026: "Enter should go to the next box"): Enter in a box moves to the next box on
// screen; in the last box it stops on "Save & Next Entry" (Enter there saves once and opens a new entry). A code list that is open
// keeps its own Enter (it picks the highlighted code). The short entry at the top only (More details is reached with Tab or the
// mouse). Only this form; every other Odoo screen keeps Odoo's keys.
const BOXES = ".o_form_sheet .ei-easy input:not([type=checkbox]):not([type=radio]):not([type=hidden]):not([readonly]):not([disabled])";

export const eiDaybookFormEnter = {
    start() {
        document.addEventListener("keydown", (ev) => {
            if (ev.key !== "Enter" || ev.defaultPrevented || ev.isComposing || ev.shiftKey || ev.ctrlKey || ev.altKey || ev.metaKey) { return; }
            const el = ev.target;
            const form = el && el.closest && el.closest(".o_form_view.ei-db-entryform");
            if (!form || !el.closest(".ei-easy") || el.tagName !== "INPUT" || el.type === "checkbox" || el.type === "radio") { return; }
            if (el.closest(".o-autocomplete") && document.querySelector(".o-autocomplete--dropdown-menu")) { return; }
            ev.preventDefault();
            const all = [...form.querySelectorAll(BOXES)].filter((x) => x.offsetParent !== null);
            const next = all[all.indexOf(el) + 1];
            if (next) { next.focus(); if (next.select) { next.select(); } return; }
            const btn = form.querySelector(".ei-db-formnext");
            if (btn) { btn.focus(); }
        });
    },
};
registry.category("services").add("ei_daybook_form_enter", eiDaybookFormEnter);
