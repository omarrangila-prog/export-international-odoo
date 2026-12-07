import { patch } from "@web/core/utils/patch";
import { registry } from "@web/core/registry";
import { ListController } from "@web/views/list/list_controller";

// PDF, Excel and Print on every Export International list (client, 7 Dec 2026). They take the rows on screen (the search and the
// filters, or only the ticked rows) and the columns shown; the server reads them as the person who asks (ei.list.print).
patch(ListController.prototype, {
    get eiPrintable() {
        return !this.env.inDialog && !this.editedRecord && (this.props.resModel || "").startsWith("ei.");
    },
    async eiPrint(kind) {
        const root = this.model.root;
        const ids = root.isDomainSelected ? [] : root.selection.map((r) => r.resId);
        const title = (this.env.config && this.env.config.getDisplayName && this.env.config.getDisplayName()) || "";
        const payload = { model: this.props.resModel, domain: root.domain, ids, fields: this.getExportableFields().map((f) => f.name),
            order: root.orderBy || [], title };
        const act = await this.orm.call("ei.list.print", kind, [payload]);
        await this.actionService.doAction(act);
    },
});

// "Print": the page opens in the browser's own print window (a printer, or "Save as PDF"), without leaving the screen.
function eiPrintDirect(env, action) {
    const url = action.params && action.params.url;
    if (!url) { return; }
    document.querySelectorAll("iframe.ei-print-frame").forEach((f) => f.remove());
    const frame = document.createElement("iframe");
    frame.className = "ei-print-frame";
    frame.setAttribute("aria-hidden", "true");
    frame.style.cssText = "position:fixed;right:0;bottom:0;width:1px;height:1px;border:0;opacity:0;";
    frame.onload = () => {
        window.eiLastPrint = url;                     // for the tests: what was sent to the print window
        try { frame.contentWindow.focus(); frame.contentWindow.print(); } catch { window.open(url, "_blank"); }
    };
    frame.src = url;
    document.body.appendChild(frame);
}
registry.category("actions").add("ei_print_direct", eiPrintDirect);
