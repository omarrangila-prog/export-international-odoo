// Dates read DD/MM/YYYY everywhere (client, 7 Dec 2026, D07-05). Odoo shows short dates such as "Dec 8" in lists
// and read-only fields; here every date and date-time field, and every list cell, uses the numeric format of the
// language (set to %d/%m/%Y by ei_day_first_dates).
import { patch } from "@web/core/utils/patch";
import { registry } from "@web/core/registry";
import { DateTimeField } from "@web/views/fields/datetime/datetime_field";
import { formatDate, formatDateTime } from "@web/views/fields/formatters";

patch(DateTimeField.prototype, {
    getFormattedValue(valueIndex) {
        return super.getFormattedValue(valueIndex, true);
    },
});

const numericDate = (value, options = {}) => formatDate(value, { ...options, numeric: true });
numericDate.extractOptions = formatDate.extractOptions;
const numericDateTime = (value, options = {}) => formatDateTime(value, { ...options, numeric: true });
numericDateTime.extractOptions = formatDateTime.extractOptions;
registry.category("formatters").add("date", numericDate, { force: true }).add("datetime", numericDateTime, { force: true });
