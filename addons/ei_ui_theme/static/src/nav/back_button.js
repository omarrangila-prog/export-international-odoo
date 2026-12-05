import { patch } from "@web/core/utils/patch";
import { ControlPanel } from "@web/search/control_panel/control_panel";

// A clear "Back" button on every screen that has somewhere to go back to (client, 2 Dec 2026: "There is no Back option").
// Odoo's own way back is the small grey title above the record's name (the breadcrumb); this button says it in words.
//  * a record opened from a list (or any screen opened from another): back to that screen, as the breadcrumb does;
//  * a record opened on its own (a link, a notification, a bookmark): back to the list of the same kind of records.
// Going back keeps what was typed: Odoo saves a valid record as it leaves it (the form's own rule); nothing is posted or approved.
patch(ControlPanel.prototype, {
    get eiBack() {
        const crumbs = this.breadcrumbs || [];
        const prev = crumbs.length > 1 ? crumbs[crumbs.length - 2] : null;
        if (prev && prev.onSelected) {
            return { label: prev.name || "", go: () => prev.onSelected() };
        }
        const cfg = this.env.config || {};
        const views = (cfg.views || []).map((v) => v[1]);
        if (cfg.viewType === "form" && views.includes("list")) {
            return { label: "", go: () => this.actionService.switchView("list") };
        }
        return null;
    },
    eiGoBack() {
        const b = this.eiBack;
        if (b) {
            b.go();
        }
    },
});
