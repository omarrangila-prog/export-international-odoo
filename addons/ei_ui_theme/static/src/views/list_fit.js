import { onMounted, onPatched, onWillUnmount } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { ListRenderer } from "@web/views/list/list_renderer";

// Every list fits its screen, at any zoom and on any device (client, 1 Dec 2026): no list scrolls sideways, no amount is cut
// short ("Rs. 1,129,9..."), no button sits past the right edge, and the list fills its card.
//
//  * "fit": the columns take the room their contents need. Amounts, numbers, dates, statuses and buttons stay on one line and are
//    never shortened; names and descriptions wrap onto a second line instead of running off the screen.
//  * "cards": when even that is wider than the screen (a phone, a high zoom, a list with many columns), each row becomes a card
//    that shows every value under its column title, as many side by side as the width allows. Totals become a card of their own.
//
// Lists inside a record (its lines) keep their own layout: they are edited in place, and on a phone they already are cards.
const NOWRAP_TYPES = new Set(["date", "datetime", "monetary", "float", "integer", "boolean"]);
const NOWRAP_WIDGETS = new Set(["badge", "monetary", "float_time", "percentage", "boolean_toggle", "priority", "state_selection"]);

function labelOf(th) {
    const el = th.querySelector("[data-tooltip]") || th;
    return (el.getAttribute("data-tooltip") || th.innerText || "").trim();
}

/** The column title in front of each value (cards), and which cells keep one line (fit). */
function markCells(table, nowrapNames) {
    const heads = [...table.querySelectorAll(":scope > thead > tr > th")];
    const labels = {};
    for (const th of heads) {
        const name = th.dataset.name;
        if (name) {
            labels[name] = labelOf(th);
            th.classList.toggle("ei-nw", nowrapNames.has(name));
        }
    }
    for (const td of table.querySelectorAll(":scope > tbody > tr.o_data_row > td[name]")) {
        const name = td.getAttribute("name");
        if (labels[name] && td.dataset.label !== labels[name]) {
            td.dataset.label = labels[name];
        }
        td.classList.toggle("ei-nw", nowrapNames.has(name));
        if (td.innerText.trim() || td.querySelector("input[type=checkbox], .badge")) {
            delete td.dataset.empty;
        } else {
            td.dataset.empty = "1";
        }
    }
    // totals: by column position (a totals cell may span several columns)
    let col = 0;
    for (const td of table.querySelectorAll(":scope > tfoot > tr > td")) {
        const th = heads[col];
        const label = th ? labelOf(th) : "";
        td.dataset.label = label ? `Total: ${label}` : "Total";
        if (td.innerText.trim()) {
            delete td.dataset.empty;
        } else {
            td.dataset.empty = "1";
        }
        col += td.colSpan || 1;
    }
}

/** Fit the list, or make cards of it when the fitted list is still wider than its card. */
export function fitList(root, nowrapNames) {
    const table = root && root.querySelector(":scope > table.o_list_table");
    if (!table) {
        return;
    }
    markCells(table, nowrapNames);
    root.classList.add("ei-list-fit");
    root.classList.remove("ei-list-cards");
    const editing = !!table.querySelector(":scope > tbody > tr.o_selected_row");
    if (!editing && table.getBoundingClientRect().width > root.clientWidth + 1) {
        root.classList.add("ei-list-cards");
    }
}

patch(ListRenderer.prototype, {
    setup() {
        super.setup(...arguments);
        let topLevel = false;
        try {
            topLevel = !this.isX2Many;
        } catch {
            topLevel = false;
        }
        if (!topLevel) {
            return;
        }
        let timer = null;
        const run = () => {
            const root = typeof this.rootRef === "function" ? this.rootRef() : this.rootRef && this.rootRef.el;
            if (root) {
                fitList(root, this.eiNowrapNames());
            }
        };
        const later = () => {
            clearTimeout(timer);
            timer = setTimeout(run, 150);
        };
        onMounted(() => {
            run();
            window.addEventListener("resize", later);
        });
        onPatched(run);
        onWillUnmount(() => {
            clearTimeout(timer);
            window.removeEventListener("resize", later);
        });
    },
    /** Columns whose values are figures, dates, statuses or switches: they keep one line and their full width. */
    eiNowrapNames() {
        const names = new Set();
        const fields = (this.props.list && this.props.list.fields) || {};
        for (const column of this.columns || []) {
            if (column.type !== "field") {
                continue;
            }
            const field = fields[column.name];
            if ((field && NOWRAP_TYPES.has(field.type)) || NOWRAP_WIDGETS.has(column.widget)) {
                names.add(column.name);
            }
        }
        return names;
    },
});
