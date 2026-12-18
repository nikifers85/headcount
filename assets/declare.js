// Headcount declaration builder. Runs only in the browser: nothing is sent to any server.
// The core (canonical JSON and the declaration object) is also exported for Node, for the byte-for-byte test.
(function (root) {
  'use strict';

  // Same serialization as the engine's proof: keys sorted, no spaces, non-ASCII kept as UTF-8.
  function canonical(v) {
    if (v === null || typeof v !== 'object') return JSON.stringify(v);
    if (Array.isArray(v)) return '[' + v.map(canonical).join(',') + ']';
    return '{' + Object.keys(v).sort().map(function (k) {
      return JSON.stringify(k) + ':' + canonical(v[k]);
    }).join(',') + '}';
  }

  var ADDR = /^0x[0-9a-f]{40}$/;

  function buildDeclaration(f) {
    var errors = [];
    var product = (f.product || '').trim();
    if (!product || product.length > 80) errors.push('Product: 1 to 80 characters.');
    var seen = {};
    var contracts = (f.contracts || '').split(/[\s,;]+/).filter(Boolean).map(function (c) { return c.toLowerCase(); });
    contracts.forEach(function (c) { if (!ADDR.test(c)) errors.push('Not an address: ' + c); });
    contracts = contracts.filter(function (c) { if (seen[c]) return false; seen[c] = true; return true; }).sort();
    if (!contracts.length) errors.push('Contracts: at least one address.');
    var payout = (f.payout || '').trim().toLowerCase();
    if (!ADDR.test(payout)) errors.push('Payout: a 0x address.');
    var links = {};
    ['site', 'x', 'repo'].forEach(function (k) {
      var v = (f[k] || '').trim();
      if (v && v.indexOf('https://') !== 0) errors.push('Links must start with https:// (' + k + ').');
      links[k] = v;
    });
    var date = (f.date || '').trim();
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) errors.push('Date: YYYY-MM-DD.');
    var d = {headcount_declaration: 1, chain_id: 4663, product: product, contracts: contracts, payout: payout,
             links: links, date: date};
    return {declaration: d, text: canonical(d), errors: errors};
  }

  function toHex(text) {
    var b = new TextEncoder().encode(text), h = '0x';
    for (var i = 0; i < b.length; i++) h += ('0' + b[i].toString(16)).slice(-2);
    return h;
  }

  var api = {canonical: canonical, buildDeclaration: buildDeclaration, toHex: toHex};
  if (typeof module !== 'undefined' && module.exports) { module.exports = api; return; }

  // ---------------------------------------------------------------- page
  var doc = root.document;
  var form = doc.getElementById('decl-form');
  if (!form) return;
  doc.getElementById('decl-js').hidden = false;
  var $ = function (id) { return doc.getElementById(id); };
  var today = new Date().toISOString().slice(0, 10);
  if (!$('f-date').value) $('f-date').value = today;
  var current = null;

  function fields() {
    var f = {};
    ['product', 'contracts', 'payout', 'site', 'x', 'repo', 'date'].forEach(function (k) { f[k] = $('f-' + k).value; });
    return f;
  }

  function show(id, text) { var el = $(id); el.textContent = text; el.closest('section').hidden = false; }

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var r = buildDeclaration(fields());
    $('decl-errors').textContent = r.errors.join(' ');
    if (r.errors.length) { current = null; return; }
    current = r;
    show('decl-text', r.text);
    $('sign-status').textContent = '';
  });

  function result(signer, signature) {
    var sub = {via: 'signature', declaration: current.declaration, signer: signer.toLowerCase(), signature: signature};
    var text = JSON.stringify(sub, null, 1);
    show('result-text', text);
    var repo = form.getAttribute('data-repo-url');
    if (repo) {
      var a = $('issue-link');
      a.href = repo.replace(/\/$/, '') + '/issues/new?title=' + encodeURIComponent('Declaration: ' + current.declaration.product) +
        '&body=' + encodeURIComponent('```json\n' + text + '\n```');
      a.hidden = false;
    }
  }

  $('sign-btn').addEventListener('click', function () {
    if (!current) { $('sign-status').textContent = 'Build the declaration first.'; return; }
    if (!root.ethereum) { $('sign-status').textContent = 'No wallet found in this browser. See “Without a wallet” below.'; return; }
    $('sign-status').textContent = 'Waiting for the wallet…';
    root.ethereum.request({method: 'eth_requestAccounts'}).then(function (accounts) {
      var who = accounts[0];
      return root.ethereum.request({method: 'personal_sign', params: [toHex(current.text), who]}).then(function (sig) {
        $('sign-status').textContent = 'Signed by ' + who + '.';
        result(who, sig);
      });
    }).catch(function (err) {
      $('sign-status').textContent = 'The wallet did not sign: ' + (err && err.message ? err.message : err);
    });
  });

  $('manual-btn').addEventListener('click', function () {
    if (!current) { $('sign-status').textContent = 'Build the declaration first.'; return; }
    var who = $('m-signer').value.trim(), sig = $('m-signature').value.trim();
    if (!ADDR.test(who.toLowerCase()) || !/^0x[0-9a-fA-F]{130}$/.test(sig)) {
      $('sign-status').textContent = 'Signer: a 0x address. Signature: 0x followed by 130 hex characters.';
      return;
    }
    $('sign-status').textContent = '';
    result(who, sig);
  });

  Array.prototype.forEach.call(doc.querySelectorAll('button[data-copy]'), function (b) {
    b.addEventListener('click', function () {
      var t = $(b.getAttribute('data-copy')).textContent;
      if (root.navigator.clipboard) root.navigator.clipboard.writeText(t).then(function () { b.textContent = 'Copied'; });
    });
  });
})(typeof window !== 'undefined' ? window : this);
