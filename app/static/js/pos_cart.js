// Tiny sessionStorage-backed "cart" so a counter person can look something
// up on the Inventory page mid-sale and have it land back on New Sale,
// without a server-side draft-invoice model. Scoped to one tab/session -
// that's the actual use case ("looked something up mid-sale"), not a
// shared multi-register cart.
window.PosCart = (function () {
    const KEY = 'pos_cart_lines';

    function readLines() {
        try {
            const raw = sessionStorage.getItem(KEY);
            return raw ? JSON.parse(raw) : [];
        } catch (e) {
            return [];
        }
    }

    function writeLines(lines) {
        try {
            sessionStorage.setItem(KEY, JSON.stringify(lines));
        } catch (e) { /* ignore - private mode / storage full */ }
    }

    function addLine(line) {
        const lines = readLines();
        lines.push(line);
        writeLines(lines);
    }

    function clear() {
        try { sessionStorage.removeItem(KEY); } catch (e) { /* ignore */ }
    }

    return { readLines: readLines, writeLines: writeLines, addLine: addLine, clear: clear };
})();
