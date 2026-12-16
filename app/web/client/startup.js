import { App } from './app.js';
export function startup() { void new App().start().catch(e => { const n = document.getElementById('error'); if (n)
    n.textContent = String(e); }); }
