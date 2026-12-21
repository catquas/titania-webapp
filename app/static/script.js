// Ask before any delete
document.addEventListener("submit", (e) => {
    const msg = e.target.dataset.confirm;
    if (msg && !confirm(msg)) e.preventDefault();
});

// Checkboxes submit their form when toggled
document.addEventListener("change", (e) => {
    if (e.target.classList.contains("auto-submit")) e.target.form.submit();
});

// Drop the ?msg=... from the address bar so a refresh doesn't repeat it
if (location.search.includes("msg=")) {
    history.replaceState(null, "", location.pathname + location.hash);
}

// File upload: size check, drag and drop, progress bar
(() => {
    const form = document.getElementById("upload-form");
    if (!form) return;
    const input = document.getElementById("file-input");
    const label = document.getElementById("file-label");
    const zone = document.getElementById("dropzone");
    const progress = document.getElementById("upload-progress");
    const bar = progress.querySelector(".bar");
    const error = document.getElementById("upload-error");
    const button = form.querySelector("button[type=submit]");
    const maxBytes = Number(form.dataset.maxBytes);
    const defaultLabel = label.textContent;

    const fmt = (n) => (n / 1024 / 1024).toFixed(1) + " MB";
    const showError = (text) => {
        error.textContent = text;
        error.hidden = !text;
    };

    const update = () => {
        const files = [...input.files];
        const total = files.reduce((sum, f) => sum + f.size, 0);
        label.textContent = files.length
            ? (files.length === 1 ? files[0].name : `${files.length} files`) + ` (${fmt(total)})`
            : defaultLabel;
        showError(total > maxBytes ? `That's ${fmt(total)}. The maximum upload is 100 MB.` : "");
        return total <= maxBytes;
    };

    input.addEventListener("change", update);

    ["dragenter", "dragover"].forEach((t) =>
        zone.addEventListener(t, (e) => { e.preventDefault(); zone.classList.add("drag"); }));
    ["dragleave", "drop"].forEach((t) =>
        zone.addEventListener(t, () => zone.classList.remove("drag")));
    zone.addEventListener("drop", (e) => {
        e.preventDefault();
        if (e.dataTransfer.files.length) {
            input.files = e.dataTransfer.files;
            update();
        }
    });

    form.addEventListener("submit", (e) => {
        e.preventDefault();
        if (!input.files.length || !update()) return;

        const xhr = new XMLHttpRequest();
        xhr.open("POST", form.action);
        xhr.upload.addEventListener("progress", (ev) => {
            if (ev.lengthComputable) bar.style.width = (ev.loaded / ev.total) * 100 + "%";
        });
        xhr.addEventListener("load", () => {
            // The server redirects back to the page (with ?msg=... on errors)
            const dest = new URL(xhr.responseURL || "/", location.href);
            const target = dest.pathname + dest.search;
            if (target === location.pathname + location.search) {
                location.hash = "files";
                location.reload();
            } else {
                location.href = target + "#files";
            }
        });
        xhr.addEventListener("error", () => {
            showError("Upload failed. Check your connection and try again.");
            progress.hidden = true;
            button.disabled = false;
        });

        progress.hidden = false;
        bar.style.width = "0%";
        button.disabled = true;
        showError("");
        xhr.send(new FormData(form));
    });
})();
