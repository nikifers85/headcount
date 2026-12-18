// Search and column sorting for the ranking. The page works without this script.
(function () {
  var table = document.getElementById('rank-table');
  if (!table) return;
  var tools = document.querySelector('.tools');
  var q = document.getElementById('q');
  var tbody = table.tBodies[0];
  tools.hidden = false;
  q.addEventListener('input', function () {
    var v = q.value.trim().toLowerCase();
    Array.prototype.forEach.call(tbody.rows, function (r) {
      r.hidden = v !== '' && r.getAttribute('data-name').indexOf(v) === -1;
    });
  });
  var heads = table.tHead.rows[0].cells;
  Array.prototype.forEach.call(heads, function (th, i) {
    th.tabIndex = 0;
    function sort() {
      var num = th.getAttribute('data-type') === 'num';
      var cur = th.getAttribute('aria-sort');
      var dir = cur === 'descending' ? 'ascending' : 'descending';
      if (!cur && !num) dir = 'ascending';
      Array.prototype.forEach.call(heads, function (h) { h.removeAttribute('aria-sort'); });
      th.setAttribute('aria-sort', dir);
      var rows = Array.prototype.slice.call(tbody.rows);
      rows.sort(function (a, b) {
        var x = a.cells[i].getAttribute('data-v'), y = b.cells[i].getAttribute('data-v');
        var c = num ? parseFloat(x) - parseFloat(y) : x.localeCompare(y);
        return dir === 'ascending' ? c : -c;
      });
      rows.forEach(function (r) { tbody.appendChild(r); });
    }
    th.addEventListener('click', sort);
    th.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); sort(); } });
  });
})();
