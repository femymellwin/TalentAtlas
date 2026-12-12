"use strict";
(() => {
const prefix = document.currentScript.dataset.prefix || "";
window.atlasPath = p => typeof p === "string" && p.startsWith("/") && !p.startsWith("//") && !(prefix && (p === prefix || p.startsWith(prefix + "/"))) ? prefix + p : p;
window.atlasNavigate = p => location.assign(window.atlasPath(p));
const originalFetch = window.fetch.bind(window);
window.fetch = (input, options) => originalFetch(typeof input === "string" ? window.atlasPath(input) : input, options);
function links(root) { for (const a of root.querySelectorAll("a[href]")) { const p=a.getAttribute("href"); if(p.startsWith("/") && !p.startsWith("//")) a.setAttribute("href",window.atlasPath(p)); } }
document.addEventListener("DOMContentLoaded",()=>{links(document);new MutationObserver(records=>{for(const r of records) for(const n of r.addedNodes) if(n.nodeType===1){if(n.matches("a[href]")) n.setAttribute("href",window.atlasPath(n.getAttribute("href")));links(n);}}).observe(document.body,{childList:true,subtree:true});});
})();
