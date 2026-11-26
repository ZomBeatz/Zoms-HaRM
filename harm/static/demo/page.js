// Fills in which page this stands in for (from ?what= and ?at=). No innerHTML: HaRM's security policy.
(() => {
  const q = new URLSearchParams(location.search);
  const what = q.get('what') || "A machine's web page";
  const at = q.get('at') || '';
  document.getElementById('what').textContent = what;
  document.getElementById('at').textContent = at;
  document.getElementById('at2').textContent = at || 'the page';
  document.title = `${what} · Zom's HaRM demo`;
})();
