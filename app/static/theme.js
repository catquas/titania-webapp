// Light/dark theme. Loaded in <head> (not deferred) so the saved theme is
// applied before the page is drawn, with no flash of the wrong colors.
// The choice is saved in this browser only, so each device keeps its own.
(() => {
    const KEY = "theme";
    const systemDark = window.matchMedia("(prefers-color-scheme: dark)");
    const colors = { light: "#4f46e5", dark: "#0f1120" };

    const saved = () => {
        try {
            const v = localStorage.getItem(KEY);
            return v === "light" || v === "dark" ? v : null;
        } catch {
            return null; // storage blocked (e.g. some private modes)
        }
    };

    const apply = (theme) => {
        document.documentElement.dataset.theme = theme;
        const meta = document.querySelector('meta[name="theme-color"]');
        if (meta) meta.content = colors[theme];
        document.querySelectorAll(".theme-toggle").forEach((btn) => {
            const label = theme === "dark" ? "Switch to light mode" : "Switch to dark mode";
            btn.setAttribute("aria-label", label);
            btn.title = label;
        });
    };

    // No saved choice yet: follow the device's setting, including live changes
    apply(saved() || (systemDark.matches ? "dark" : "light"));
    systemDark.addEventListener("change", (e) => {
        if (!saved()) apply(e.matches ? "dark" : "light");
    });

    document.addEventListener("DOMContentLoaded", () => {
        apply(document.documentElement.dataset.theme);
        document.querySelectorAll(".theme-toggle").forEach((btn) =>
            btn.addEventListener("click", () => {
                const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
                try { localStorage.setItem(KEY, next); } catch {}
                apply(next);
            }));
    });
})();
