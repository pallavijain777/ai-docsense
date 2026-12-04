export const THEME_KEY = "docsense-theme";

/** Runs before first paint (inlined in <head>) so the page never flashes the wrong theme.
 *  Uses the saved choice if there is one, otherwise follows the operating system setting. */
export const THEME_BOOT_SCRIPT = `(function(){try{var t=localStorage.getItem('${THEME_KEY}');var d=t?t==='dark':window.matchMedia('(prefers-color-scheme: dark)').matches;document.documentElement.classList.toggle('dark',d);}catch(e){}})();`;
