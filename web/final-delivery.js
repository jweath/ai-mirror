'use strict';
// The server alone authorizes the data. This script contains no catalog or URLs.
let finalDeliveryGeneration = 0;
function clearFinalDelivery() {
  finalDeliveryGeneration++;
  const target = document.getElementById('project-final-delivery');
  if (target) { target.replaceChildren(); target.hidden = true; }
}
async function renderFinalDelivery(projectId, instructor, readApi) {
  clearFinalDelivery();
  const target = document.getElementById('project-final-delivery');
  if (!instructor || !target) return;
  const request = finalDeliveryGeneration;
  const heading = document.createElement('h2');
  heading.id = 'final-delivery-title'; heading.textContent = 'Final project submission';
  const note = document.createElement('p'); note.className = 'fine';
  note.textContent = 'Instructor only · Loading verified links…';
  const list = document.createElement('dl'); list.className = 'final-delivery-links';
  const labels = [['final_commit', 'Final commit'], ['presentation', 'Presentation / README'],
    ['promo_video', 'Promo video'], ['reflection', 'Reflection']];
  target.append(heading, note, list); target.hidden = false;
  let data;
  try { data = await readApi('instructor/projects/' + encodeURIComponent(projectId) + '/final-delivery'); }
  catch { data = {status: 'not_connected', links: {}}; }
  if (request !== finalDeliveryGeneration) return;
  note.textContent = data.status === 'not_connected'
    ? 'Instructor only · Final-package links are not connected here. Use your approved course collection.'
    : 'Instructor only · Links from saved handoffs, private instructor pins and verified receipts. An empty field is not a missing-work finding.';
  for (const [key, label] of labels) {
    const row = document.createElement('div'), dt = document.createElement('dt'), dd = document.createElement('dd');
    dt.textContent = label;
    const raw = data.links?.[key], values = Array.isArray(raw) ? raw : raw ? [raw] : [];
    for (const [index, value] of values.entries()) {
      let url;
      try { url = new URL(value); if (url.protocol !== 'https:' || url.username || url.password) url = null; }
      catch { url = null; }
      if (!url) continue;
      const a = document.createElement('a'); a.href = url.href;
      a.textContent = 'Open ' + label.toLowerCase() + (values.length > 1 ? ' ' + (index + 1) : '');
      a.target = '_blank'; a.rel = 'noopener noreferrer'; a.referrerPolicy = 'no-referrer'; dd.append(a);
    }
    if (!dd.children.length) dd.textContent = data.status === 'not_connected' ? 'Not connected' : 'No verified link recorded';
    row.append(dt, dd); list.append(row);
  }
  if (data.sources?.length) {
    const sources = document.createElement('details'), summary = document.createElement('summary');
    sources.className = 'final-delivery-sources';
    summary.textContent = 'Original handoff sources'; sources.append(summary);
    for (const [index, value] of data.sources.entries()) {
      let url;
      try { url = new URL(value); if (url.protocol !== 'https:' || url.username || url.password) url = null; }
      catch { url = null; }
      if (!url) continue;
      const a = document.createElement('a'); a.href = url.href; a.textContent = 'Open source ' + (index + 1);
      a.target = '_blank'; a.rel = 'noopener noreferrer'; a.referrerPolicy = 'no-referrer'; sources.append(a);
    }
    target.append(sources);
  }
}
