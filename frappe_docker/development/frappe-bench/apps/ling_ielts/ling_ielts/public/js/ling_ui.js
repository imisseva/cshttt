/* Ling-only visual layer. Native routes, controls, keyboard shortcuts and workflows stay native. */
window.lingUI = window.lingUI || {};
(() => {
    const icons = {
        arrow: '<path d="M7 17 17 7M7 7h10v10"/>',
        chevron: '<path d="m9 5 7 7-7 7"/>',
        calendar: '<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M16 3v4M8 3v4M3 11h18M8 15h2M14 15h2"/>',
        users: '<circle cx="9" cy="8" r="3"/><path d="M3 20v-2a6 6 0 0 1 12 0v2M16 5a3 3 0 0 1 0 6M21 20v-2a6 6 0 0 0-4-5"/>',
        book: '<path d="M12 6C8 3 4 4 3 5v15c3-2 6-1 9 1 3-2 6-3 9-1V5c-3-2-6-1-9 1ZM12 6v15"/>',
        clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
        check: '<path d="m8 12 3 3 6-7"/><circle cx="12" cy="12" r="9"/>',
        grid: '<rect x="3" y="3" width="8" height="10" rx="2"/><rect x="15" y="3" width="6" height="6" rx="2"/><rect x="3" y="17" width="8" height="4" rx="1"/><rect x="15" y="13" width="6" height="8" rx="2"/>',
        refresh: '<path d="M20 7v5h-5M4 17v-5h5M5 8a8 8 0 0 1 13-3l2 2M19 16a8 8 0 0 1-13 3l-2-2"/>',
        plus: '<path d="M12 5v14M5 12h14"/>',
        search: '<circle cx="10" cy="10" r="6"/><path d="m15 15 5 5"/>',
        sparkle: '<path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5Z"/>',
        bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M9 21h6"/>',
        wallet: '<rect x="3" y="5" width="18" height="15" rx="3"/><path d="M3 8h18M21 12h-6v4h6"/>',
        shield: '<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6ZM8 12l3 3 5-6"/>'
    };
    lingUI.icon = (name, className = "") => `<svg class="ling-icon ${className}" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name] || icons.grid}</svg>`;
    lingUI.escape = (value) => frappe.utils.escape_html(String(value ?? ""));
    lingUI.href = (doctype, name) => `/desk/ling-ielts/${frappe.router.slug(doctype)}${name ? "/" + encodeURIComponent(name) : ""}`;
    lingUI.reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    function applyScope() {
        const path = location.pathname;
        const route = frappe.get_route?.() || [];
        const active = /^\/(desk|app)\/ling-ielts(?:\/|$)/.test(path) || route[0] === "ling-overview";
        document.body.classList.toggle("ling-ui", active);
        document.body.classList.toggle("ling-dashboard-page", active && route[0] === "ling-overview");
    }
    $(document).on("app_ready.ling-ui", applyScope);
    frappe.router.on("change", applyScope);
    // Route parsing is asynchronous on first boot; app_ready and router change own later updates.
    applyScope();
})();
