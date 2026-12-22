// static/js/report_print.js — export PDF des rapports
//
// Rapport archivé  → PDF produit par le serveur (WeasyPrint) : /rapport/<id>.pdf?download=1 — texte sélectionnable, numéros de
//                    page, signets. Si le serveur ne sait pas le produire, il renvoie vers la page du rapport en mode
//                    impression (/rapport/<id>?print=1) : le navigateur prend le relais.
// Rapport non archivé (génération à la demande) → impression locale du HTML reçu, depuis une fenêtre du navigateur.
(function () {
  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  window.GeopolReportPrint = {
    /** PDF d'un rapport archivé (repli serveur : impression du navigateur). */
    openArchived: function (id) {
      return window.open('/rapport/' + encodeURIComponent(id) + '.pdf?download=1', '_blank');
    },

    /** Imprime un rapport (HTML complet du document) depuis une fenêtre locale. Retourne false si le navigateur bloque la fenêtre. */
    printHtml: function (html, title, lang) {
      var w = window.open('', '_blank');
      if (!w) {
        alert("Veuillez autoriser les fenêtres contextuelles pour ce site afin d'exporter en PDF.");
        return false;
      }
      w.document.write('<!DOCTYPE html><html lang="' + esc(lang || 'fr') + '"><head><meta charset="utf-8"><title>' + esc(title || 'GEOPOL — Rapport') +
        '</title><style>html,body{margin:0;background:#fff}</style></head><body>' + html +
        '<script>window.addEventListener("load",function(){setTimeout(function(){window.print()},400)})<\/script></body></html>');
      w.document.close();
      return true;
    },

    /** Archivé si l'identifiant est connu, sinon impression locale. */
    print: function (opts) {
      opts = opts || {};
      if (opts.archiveId) return this.openArchived(opts.archiveId);
      return this.printHtml(opts.html || '', opts.title, opts.lang);
    }
  };
})();
